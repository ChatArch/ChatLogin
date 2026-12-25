"""Config-file-driven, hot-reloadable, CSP-safe login page themes.

This module intentionally uses only the Python standard library (with optional
``tomli`` support on Python 3.10 when reading ``.toml`` files) so importing
``chatlogin`` never pulls in optional web or template dependencies.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import threading
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from .paths import theme_paths, themes_root, validate_theme_name

if TYPE_CHECKING:  # pragma: no cover
    from .ui import LoginUI

_LOG = logging.getLogger(__name__)

THEME_SCHEMA_VERSION = 1
MAX_CONFIG_BYTES = 256 * 1024
MAX_CSS_BYTES = 256 * 1024
MAX_ASSET_BYTES = 10 * 1024 * 1024

_VALID_PALETTES = frozenset({"indigo", "forest", "amber"})
_VALID_LAYOUTS = frozenset({"card", "split"})
_VALID_APPEARANCES = frozenset({"system", "light", "dark"})
_VALID_STYLES = frozenset(
    {"classic", "town", "feed", "mascot", "poster", "night", "notebook", "minimal", "terminal"}
)
_VALID_CARD_ALIGNS = frozenset({"center", "right", "left"})
_VALID_PRESETS = frozenset({"scenic", "minimal", "classic"})

_ASSET_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_FORBIDDEN_CSS_SUBSTRINGS = (
    "{",
    "}",
    ";",
    "\\",
    "/*",
    "*/",
    "</",
    "@import",
    "@charset",
    "url(",
    "expression(",
    "javascript:",
    "behavior:",
)

THEME_ASSET_MEDIA_TYPES: Mapping[str, str] = MappingProxyType(
    {
        ".webp": "image/webp",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".svg": "image/svg+xml",
        ".avif": "image/avif",
        ".gif": "image/gif",
        ".ico": "image/x-icon",
        ".woff2": "font/woff2",
        ".css": "text/css; charset=utf-8",
    }
)

_IMAGE_EXTENSIONS = frozenset({".webp", ".png", ".jpg", ".jpeg", ".svg", ".avif", ".gif", ".ico"})

_TOKEN_KEYS = frozenset(
    {
        "bg",
        "accent",
        "accent_bright",
        "ring",
        "card",
        "text",
        "muted",
        "input",
        "input_focus",
        "border",
        "shadow",
        "error",
        "button_bg",
        "button_text",
        "button_shadow",
        "radius",
        "font",
    }
)

_TOKEN_CSS_VAR = {
    "bg": "--cl-bg",
    "accent": "--cl-accent",
    "accent_bright": "--cl-accent-bright",
    "ring": "--cl-ring",
    "card": "--cl-card",
    "text": "--cl-text",
    "muted": "--cl-muted",
    "input": "--cl-input",
    "input_focus": "--cl-input-focus",
    "border": "--cl-border",
    "shadow": "--cl-shadow",
    "error": "--cl-error",
    "button_bg": "--cl-button-bg",
    "button_text": "--cl-button-text",
    "button_shadow": "--cl-button-shadow",
    "radius": "--cl-radius",
    "font": "--cl-font",
}

_TOP_LEVEL_KEYS = frozenset(
    {
        "schema_version",
        "name",
        "style",
        "appearance",
        "palette",
        "layout",
        "copy",
        "logo",
        "background",
        "card",
        "tokens",
        "custom_css",
        "assets",
    }
)
_COPY_KEYS = frozenset(
    {
        "title",
        "subtitle",
        "eyebrow",
        "username_label",
        "password_label",
        "submit_label",
        "guest_url",
        "guest_label",
        "highlights",
    }
)
_LOGO_KEYS = frozenset({"file", "height", "radius", "shadow"})
_BACKGROUND_KEYS = frozenset(
    {
        "light",
        "dark",
        "color_light",
        "color_dark",
        "overlay_light",
        "overlay_dark",
        "position",
        "mobile_position",
        "size",
    }
)
_CARD_KEYS = frozenset(
    {"align", "width", "margin_inline", "padding", "radius", "blur", "accent_bar", "hide_initial"}
)


def _check_keys(mapping: Mapping[str, Any], allowed: frozenset[str], section: str) -> None:
    if not isinstance(mapping, Mapping):
        raise ValueError(f"{section} must be a mapping")
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        raise ValueError(f"Unknown keys in {section}: {', '.join(unknown)}")


def _safe_css_value(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    text = value.strip()
    if not text or len(text) > 512:
        raise ValueError(f"{name} must be 1..512 characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ValueError(f"{name} must not contain control characters")
    lower = text.lower()
    for bad in _FORBIDDEN_CSS_SUBSTRINGS:
        if bad in lower:
            raise ValueError(f"{name} contains forbidden CSS sequence {bad!r}")
    return text


def _optional_css_value(mapping: Mapping[str, Any], key: str, section: str) -> str | None:
    value = mapping.get(key)
    if value is None or value == "":
        return None
    return _safe_css_value(value, f"{section}.{key}")


def _safe_asset_name(value: object, name: str, *, allowed_extensions: frozenset[str] | None = None) -> str:
    if not isinstance(value, str) or not _ASSET_NAME_RE.fullmatch(value) or value in {".", ".."}:
        raise ValueError(f"{name} must be a safe single-segment filename")
    if value.lower() in {"theme.css", "theme.json", "theme.toml"}:
        raise ValueError(f"{name} cannot use reserved theme filename {value!r}")
    ext = Path(value).suffix.lower()
    permitted = allowed_extensions if allowed_extensions is not None else frozenset(THEME_ASSET_MEDIA_TYPES)
    if ext not in permitted:
        raise ValueError(f"{name} has unsupported extension {ext!r}")
    return value


def _optional_text(mapping: Mapping[str, Any], key: str, section: str) -> str | None:
    if key not in mapping or mapping[key] is None:
        return None
    value = mapping[key]
    if not isinstance(value, str):
        raise ValueError(f"{section}.{key} must be a string")
    return value


def _optional_bool(mapping: Mapping[str, Any], key: str, section: str) -> bool | None:
    if key not in mapping or mapping[key] is None:
        return None
    value = mapping[key]
    if type(value) is not bool:
        raise ValueError(f"{section}.{key} must be a boolean")
    return value


def _read_bounded_file(path: Path, *, max_bytes: int, label: str) -> bytes:
    if path.is_symlink():
        raise ValueError(f"{label} must not be a symbolic link")
    if not path.is_file():
        raise FileNotFoundError(f"{label} not found: {path}")
    size = path.stat().st_size
    if size > max_bytes:
        raise ValueError(f"{label} exceeds maximum size of {max_bytes} bytes")
    return path.read_bytes()


def _resolve_contained_asset(root: Path, filename: str, *, max_bytes: int) -> tuple[Path, bytes, str]:
    safe = _safe_asset_name(filename, "asset")
    root_real = Path(os.path.realpath(root))
    candidate = root_real / safe
    if candidate.is_symlink():
        raise ValueError(f"Theme asset must not be a symlink: {safe}")
    resolved = Path(os.path.realpath(candidate))
    if resolved.parent != root_real or not resolved.is_file():
        raise FileNotFoundError(f"Theme asset not found: {safe}")
    data = _read_bounded_file(resolved, max_bytes=max_bytes, label=f"theme asset {safe}")
    media_type = THEME_ASSET_MEDIA_TYPES[resolved.suffix.lower()]
    return resolved, data, media_type


def _load_toml_bytes(raw: bytes) -> dict[str, Any]:
    try:
        import tomllib  # type: ignore[import-not-found]
    except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
        try:
            import tomli as tomllib  # type: ignore[import-not-found]
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                "Reading .toml theme configs on Python 3.10 requires 'tomli'; use theme.json or install tomli."
            ) from exc
    data = tomllib.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Theme TOML must decode to a table")
    return data


def _load_config_mapping(path: Path) -> dict[str, Any]:
    raw = _read_bounded_file(path, max_bytes=MAX_CONFIG_BYTES, label=f"theme config {path.name}")
    suffix = path.suffix.lower()
    if suffix == ".json":
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValueError(f"Invalid theme JSON in {path.name}: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("Theme JSON must be an object")
        return data
    if suffix == ".toml":
        try:
            return _load_toml_bytes(raw)
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValueError(f"Invalid theme TOML in {path.name}: {exc}") from exc
    raise ValueError(f"Unsupported theme config format {suffix!r}; expected .json or .toml")


def _resolve_config_file(path: Path) -> Path:
    expanded = Path(os.path.expandvars(os.fspath(path))).expanduser()
    if expanded.is_dir():
        json_file = expanded / "theme.json"
        toml_file = expanded / "theme.toml"
        has_json = json_file.exists()
        has_toml = toml_file.exists()
        if has_json and has_toml:
            raise ValueError(f"Ambiguous theme directory {expanded}: both theme.json and theme.toml exist")
        if has_json:
            return json_file
        if has_toml:
            return toml_file
        raise FileNotFoundError(f"No theme.json or theme.toml found in {expanded}")
    if not expanded.is_file():
        raise FileNotFoundError(f"Theme config not found: {expanded}")
    return expanded


@dataclass(frozen=True)
class ThemeCopy:
    title: str | None = None
    subtitle: str | None = None
    eyebrow: str | None = None
    username_label: str | None = None
    password_label: str | None = None
    submit_label: str | None = None
    guest_url: str | None = None
    guest_label: str | None = None
    highlights: tuple[str, ...] | None = None


@dataclass(frozen=True)
class ThemeLogo:
    file: str | None = None
    height: str | None = None
    radius: str | None = None
    shadow: str | None = None


@dataclass(frozen=True)
class ThemeBackground:
    light: str | None = None
    dark: str | None = None
    color_light: str | None = None
    color_dark: str | None = None
    overlay_light: str | None = None
    overlay_dark: str | None = None
    position: str | None = None
    mobile_position: str | None = None
    size: str | None = None

    @property
    def has_visuals(self) -> bool:
        return any(
            getattr(self, key) is not None
            for key in ("light", "dark", "color_light", "color_dark", "overlay_light", "overlay_dark")
        )


@dataclass(frozen=True)
class ThemeCard:
    align: str | None = None
    width: str | None = None
    margin_inline: str | None = None
    padding: str | None = None
    radius: str | None = None
    blur: str | None = None
    accent_bar: str | None = None
    hide_initial: bool | None = None

    @property
    def has_visuals(self) -> bool:
        return any(
            getattr(self, key) is not None
            for key in ("align", "width", "margin_inline", "padding", "radius", "blur", "accent_bar")
        )


@dataclass(frozen=True)
class LoginTheme:
    """Validated declarative login theme loaded from config or constructed in Python."""

    schema_version: int = THEME_SCHEMA_VERSION
    name: str = "custom"
    style: str | None = None
    appearance: str | None = None
    palette: str | None = None
    layout: str | None = None
    copy: ThemeCopy = field(default_factory=ThemeCopy)
    logo: ThemeLogo = field(default_factory=ThemeLogo)
    background: ThemeBackground = field(default_factory=ThemeBackground)
    card: ThemeCard = field(default_factory=ThemeCard)
    tokens_light: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    tokens_dark: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    custom_css: str | None = None
    assets: tuple[str, ...] = field(default_factory=tuple)
    source_dir: Path | None = None
    source_file: Path | None = None

    def __post_init__(self) -> None:
        if self.schema_version != THEME_SCHEMA_VERSION:
            raise ValueError(f"Unsupported theme schema_version: {self.schema_version}")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Theme name must be a non-empty string")
        if self.style is not None and self.style not in _VALID_STYLES:
            raise ValueError(f"Unknown theme style: {self.style}")
        if self.appearance is not None and self.appearance not in _VALID_APPEARANCES:
            raise ValueError(f"Unknown theme appearance: {self.appearance}")
        if self.palette is not None and self.palette not in _VALID_PALETTES:
            raise ValueError(f"Unknown theme palette: {self.palette}")
        if self.layout is not None and self.layout not in _VALID_LAYOUTS:
            raise ValueError(f"Unknown theme layout: {self.layout}")
        if self.card.align is not None and self.card.align not in _VALID_CARD_ALIGNS:
            raise ValueError(f"Unknown card.align: {self.card.align}")
        object.__setattr__(self, "tokens_light", MappingProxyType(dict(self.tokens_light)))
        object.__setattr__(self, "tokens_dark", MappingProxyType(dict(self.tokens_dark)))
        object.__setattr__(self, "assets", tuple(self.assets))

    @property
    def declared_assets(self) -> frozenset[str]:
        names: set[str] = set(self.assets)
        if self.logo.file:
            names.add(self.logo.file)
        if self.background.light:
            names.add(self.background.light)
        if self.background.dark:
            names.add(self.background.dark)
        if self.custom_css:
            names.add(self.custom_css)
        return frozenset(names)

    @property
    def has_stylesheet(self) -> bool:
        return bool(
            self.background.has_visuals
            or self.card.has_visuals
            or self.card.hide_initial
            or self.logo.height
            or self.logo.radius
            or self.logo.shadow
            or self.tokens_light
            or self.tokens_dark
            or self.custom_css
        )

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        *,
        source_dir: Path | None = None,
        source_file: Path | None = None,
        validate_files: bool = True,
    ) -> LoginTheme:
        _check_keys(data, _TOP_LEVEL_KEYS, "theme")
        schema_version = data.get("schema_version", THEME_SCHEMA_VERSION)
        if type(schema_version) is not int or schema_version != THEME_SCHEMA_VERSION:
            raise ValueError(f"Unsupported theme schema_version: {schema_version!r}")

        name = data.get("name")
        if name is None:
            name = source_dir.name if source_dir is not None else "custom"
        if not isinstance(name, str) or not name.strip():
            raise ValueError("theme.name must be a non-empty string")

        style = _optional_text(data, "style", "theme")
        appearance = _optional_text(data, "appearance", "theme")
        palette = _optional_text(data, "palette", "theme")
        layout = _optional_text(data, "layout", "theme")

        # Copy overrides
        copy_raw = data.get("copy") or {}
        _check_keys(copy_raw, _COPY_KEYS, "copy")
        highlights_raw = copy_raw.get("highlights")
        highlights: tuple[str, ...] | None = None
        if highlights_raw is not None:
            if (
                isinstance(highlights_raw, str)
                or not isinstance(highlights_raw, Sequence)
                or any(not isinstance(item, str) for item in highlights_raw)
            ):
                raise ValueError("copy.highlights must be a list of strings")
            highlights = tuple(highlights_raw)
        copy = ThemeCopy(
            title=_optional_text(copy_raw, "title", "copy"),
            subtitle=_optional_text(copy_raw, "subtitle", "copy"),
            eyebrow=_optional_text(copy_raw, "eyebrow", "copy"),
            username_label=_optional_text(copy_raw, "username_label", "copy"),
            password_label=_optional_text(copy_raw, "password_label", "copy"),
            submit_label=_optional_text(copy_raw, "submit_label", "copy"),
            guest_url=_optional_text(copy_raw, "guest_url", "copy"),
            guest_label=_optional_text(copy_raw, "guest_label", "copy"),
            highlights=highlights,
        )

        # Logo config (string filename or mapping)
        logo_raw = data.get("logo")
        if logo_raw is None:
            logo = ThemeLogo()
        elif isinstance(logo_raw, str):
            logo = ThemeLogo(file=_safe_asset_name(logo_raw, "logo", allowed_extensions=_IMAGE_EXTENSIONS))
        else:
            _check_keys(logo_raw, _LOGO_KEYS, "logo")
            logo_file = logo_raw.get("file")
            logo = ThemeLogo(
                file=(
                    _safe_asset_name(logo_file, "logo.file", allowed_extensions=_IMAGE_EXTENSIONS)
                    if logo_file not in (None, "")
                    else None
                ),
                height=_optional_css_value(logo_raw, "height", "logo"),
                radius=_optional_css_value(logo_raw, "radius", "logo"),
                shadow=_optional_css_value(logo_raw, "shadow", "logo"),
            )

        # Background config
        bg_raw = data.get("background") or {}
        _check_keys(bg_raw, _BACKGROUND_KEYS, "background")
        bg_light = bg_raw.get("light")
        bg_dark = bg_raw.get("dark")
        background = ThemeBackground(
            light=(
                _safe_asset_name(bg_light, "background.light", allowed_extensions=_IMAGE_EXTENSIONS)
                if bg_light not in (None, "")
                else None
            ),
            dark=(
                _safe_asset_name(bg_dark, "background.dark", allowed_extensions=_IMAGE_EXTENSIONS)
                if bg_dark not in (None, "")
                else None
            ),
            color_light=_optional_css_value(bg_raw, "color_light", "background"),
            color_dark=_optional_css_value(bg_raw, "color_dark", "background"),
            overlay_light=_optional_css_value(bg_raw, "overlay_light", "background"),
            overlay_dark=_optional_css_value(bg_raw, "overlay_dark", "background"),
            position=_optional_css_value(bg_raw, "position", "background"),
            mobile_position=_optional_css_value(bg_raw, "mobile_position", "background"),
            size=_optional_css_value(bg_raw, "size", "background"),
        )

        # Card config
        card_raw = data.get("card") or {}
        _check_keys(card_raw, _CARD_KEYS, "card")
        card = ThemeCard(
            align=_optional_text(card_raw, "align", "card"),
            width=_optional_css_value(card_raw, "width", "card"),
            margin_inline=_optional_css_value(card_raw, "margin_inline", "card"),
            padding=_optional_css_value(card_raw, "padding", "card"),
            radius=_optional_css_value(card_raw, "radius", "card"),
            blur=_optional_css_value(card_raw, "blur", "card"),
            accent_bar=_optional_css_value(card_raw, "accent_bar", "card"),
            hide_initial=_optional_bool(card_raw, "hide_initial", "card"),
        )

        # Light / dark design tokens
        tokens_raw = data.get("tokens") or {}
        _check_keys(tokens_raw, frozenset({"light", "dark"}), "tokens")
        tokens_light = _parse_tokens(tokens_raw.get("light") or {}, "tokens.light")
        tokens_dark = _parse_tokens(tokens_raw.get("dark") or {}, "tokens.dark")

        # Custom CSS + extra local assets
        custom_css_raw = data.get("custom_css")
        custom_css = (
            _safe_asset_name(custom_css_raw, "custom_css", allowed_extensions=frozenset({".css"}))
            if custom_css_raw not in (None, "")
            else None
        )
        assets_raw = data.get("assets") or []
        if isinstance(assets_raw, str) or not isinstance(assets_raw, Sequence):
            raise ValueError("assets must be a list of filenames")
        assets = tuple(_safe_asset_name(item, "assets[]") for item in assets_raw)

        theme = cls(
            schema_version=schema_version,
            name=name.strip(),
            style=style,
            appearance=appearance,
            palette=palette,
            layout=layout,
            copy=copy,
            logo=logo,
            background=background,
            card=card,
            tokens_light=tokens_light,
            tokens_dark=tokens_dark,
            custom_css=custom_css,
            assets=assets,
            source_dir=source_dir,
            source_file=source_file,
        )
        if validate_files and source_dir is not None:
            for asset_name in sorted(theme.declared_assets):
                limit = MAX_CSS_BYTES if asset_name.endswith(".css") else MAX_ASSET_BYTES
                _resolve_contained_asset(source_dir, asset_name, max_bytes=limit)
        return theme

    @classmethod
    def from_file(cls, path: str | Path) -> LoginTheme:
        config_file = _resolve_config_file(Path(path))
        data = _load_config_mapping(config_file)
        return cls.from_dict(data, source_dir=config_file.parent, source_file=config_file, validate_files=True)

    @classmethod
    def from_directory(cls, directory: str | Path) -> LoginTheme:
        return cls.from_file(Path(directory))

    @classmethod
    def from_name(cls, name: str, *, home: str | Path | None = None) -> LoginTheme:
        paths = theme_paths(name, home=home)
        return cls.from_directory(paths.directory)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"schema_version": self.schema_version, "name": self.name}
        for key in ("style", "appearance", "palette", "layout"):
            val = getattr(self, key)
            if val is not None:
                out[key] = val
        copy_dict = {
            k: (list(v) if k == "highlights" and v is not None else v)
            for k in (
                "title",
                "subtitle",
                "eyebrow",
                "username_label",
                "password_label",
                "submit_label",
                "guest_url",
                "guest_label",
                "highlights",
            )
            if (v := getattr(self.copy, k)) is not None
        }
        if copy_dict:
            out["copy"] = copy_dict
        logo_dict = {k: v for k in ("file", "height", "radius", "shadow") if (v := getattr(self.logo, k)) is not None}
        if logo_dict:
            out["logo"] = logo_dict
        bg_dict = {
            k: v
            for k in (
                "light",
                "dark",
                "color_light",
                "color_dark",
                "overlay_light",
                "overlay_dark",
                "position",
                "mobile_position",
                "size",
            )
            if (v := getattr(self.background, k)) is not None
        }
        if bg_dict:
            out["background"] = bg_dict
        card_dict = {
            k: v
            for k in ("align", "width", "margin_inline", "padding", "radius", "blur", "accent_bar", "hide_initial")
            if (v := getattr(self.card, k)) is not None
        }
        if card_dict:
            out["card"] = card_dict
        if self.tokens_light or self.tokens_dark:
            tokens_dict: dict[str, dict[str, str]] = {}
            if self.tokens_light:
                tokens_dict["light"] = dict(self.tokens_light)
            if self.tokens_dark:
                tokens_dict["dark"] = dict(self.tokens_dark)
            out["tokens"] = tokens_dict
        if self.custom_css:
            out["custom_css"] = self.custom_css
        if self.assets:
            out["assets"] = list(self.assets)
        return out

    def render_css(
        self,
        *,
        asset_versions: Mapping[str, str] | None = None,
        custom_css_text: str | None = None,
    ) -> str:
        """Compile declarative theme properties and optional custom CSS into a CSP-safe stylesheet."""
        versions = asset_versions or {}

        def _asset_url(filename: str) -> str:
            ver = versions.get(filename)
            return f'url("./{filename}?v={ver}")' if ver else f'url("./{filename}")'

        lines: list[str] = [f"/* ChatLogin Theme: {self.name} (generated, CSP-safe) */"]

        # 1. Root light tokens + page layout + background
        base_decls: list[str] = []
        for key, value in self.tokens_light.items():
            base_decls.append(f"  {_TOKEN_CSS_VAR[key]}: {value};")
        if self.card.radius and "radius" not in self.tokens_light:
            base_decls.append(f"  --cl-radius: {self.card.radius};")
        if self.card.align is not None or self.background.has_visuals:
            align_map = {"right": "end", "left": "start", "center": "center"}
            justify = align_map.get(self.card.align or "center", "center")
            base_decls.extend(
                [
                    "  position: relative;",
                    "  display: grid;",
                    f"  justify-items: {justify};",
                    "  align-items: center;",
                    "  padding: clamp(1.25rem, 3.8vw, 3.5rem);",
                ]
            )
        if "text" in self.tokens_light:
            base_decls.append("  color: var(--cl-text);")
        if self.background.color_light:
            base_decls.append(f"  background-color: {self.background.color_light};")
        light_layers: list[str] = []
        if self.background.overlay_light:
            light_layers.append(self.background.overlay_light)
        if self.background.light:
            light_layers.append(_asset_url(self.background.light))
        if light_layers:
            base_decls.append(f"  background-image: {', '.join(light_layers)};")
            base_decls.append(f"  background-size: {self.background.size or 'cover'};")
            base_decls.append(f"  background-position: {self.background.position or 'center center'};")
            base_decls.append("  background-repeat: no-repeat;")
        if base_decls:
            lines.append(".chatlogin,\n.chatlogin.page {")
            lines.extend(base_decls)
            lines.append("}")

        # 2. Dark mode tokens + background
        dark_decls: list[str] = []
        for key, value in self.tokens_dark.items():
            dark_decls.append(f"  {_TOKEN_CSS_VAR[key]}: {value};")
        if self.background.color_dark:
            dark_decls.append(f"  background-color: {self.background.color_dark};")
        dark_layers: list[str] = []
        if self.background.overlay_dark:
            dark_layers.append(self.background.overlay_dark)
        elif self.background.overlay_light and self.background.dark:
            dark_layers.append(self.background.overlay_light)
        dark_img = self.background.dark or self.background.light
        if dark_img and (self.background.dark or self.background.overlay_dark):
            dark_layers.append(_asset_url(dark_img))
        if dark_layers:
            dark_decls.append(f"  background-image: {', '.join(dark_layers)};")
        if dark_decls:
            lines.append('.chatlogin[data-appearance="dark"],\n.chatlogin.page[data-appearance="dark"] {')
            lines.extend(dark_decls)
            lines.append("}")
            lines.append("@media (prefers-color-scheme: dark) {")
            lines.append('  .chatlogin[data-appearance="system"],\n  .chatlogin.page[data-appearance="system"] {')
            lines.extend(f"  {decl}" for decl in dark_decls)
            lines.append("  }")
            lines.append("}")

        # 3. Minimal decorative initial toggle
        if self.card.hide_initial:
            lines.append(".chatlogin.page .initial { display: none; }")

        # 4. Card / panel styling
        has_styled_surface = (
            self.card.has_visuals
            or self.background.has_visuals
            or "card" in self.tokens_light
            or "card" in self.tokens_dark
        )
        if has_styled_surface:
            card_decls: list[str] = [
                f"  width: min(100%, {self.card.width or '26rem'});",
                f"  padding: {self.card.padding or '2.15rem 2.05rem'};",
                f"  border-radius: var(--cl-radius, {self.card.radius or '1.4rem'});",
                "  position: relative;",
                "  overflow: hidden;",
            ]
            if self.card.align == "right" and self.card.margin_inline:
                card_decls.append(f"  margin-right: {self.card.margin_inline};")
            elif self.card.align == "left" and self.card.margin_inline:
                card_decls.append(f"  margin-left: {self.card.margin_inline};")
            if "card" in self.tokens_light or "card" in self.tokens_dark:
                card_decls.append("  background: var(--cl-card);")
            if self.card.blur:
                card_decls.append(f"  backdrop-filter: blur({self.card.blur}) saturate(150%);")
                card_decls.append(f"  -webkit-backdrop-filter: blur({self.card.blur}) saturate(150%);")
            if "border" in self.tokens_light or "border" in self.tokens_dark:
                card_decls.append("  border: 1px solid var(--cl-border);")
            if "shadow" in self.tokens_light or "shadow" in self.tokens_dark:
                card_decls.append("  box-shadow: var(--cl-shadow);")
            if "text" in self.tokens_light or "text" in self.tokens_dark:
                card_decls.append("  color: var(--cl-text);")
            lines.append(".chatlogin__panel,\n.chatlogin.page > section {")
            lines.extend(card_decls)
            lines.append("}")

        if self.card.accent_bar:
            lines.extend(
                [
                    ".chatlogin__panel::before,\n.chatlogin.page > section::before {",
                    '  content: "";',
                    "  position: absolute;",
                    "  inset: 0 0 auto 0;",
                    "  height: 3px;",
                    f"  background: {self.card.accent_bar};",
                    "  opacity: 0.94;",
                    "}",
                ]
            )

        # 5. Logo styling
        logo_decls: list[str] = []
        if self.logo.height:
            logo_decls.append(f"  height: {self.logo.height};")
            logo_decls.append("  width: auto;")
            logo_decls.append("  margin: 0 0 0.85rem;")
        if self.logo.radius:
            logo_decls.append(f"  border-radius: {self.logo.radius};")
        if self.logo.shadow:
            logo_decls.append(f"  filter: drop-shadow({self.logo.shadow});")
        if logo_decls:
            lines.append(".chatlogin .logo,\n.chatlogin.page .logo {")
            lines.extend(logo_decls)
            lines.append("}")

        # 6. Typography & interactive controls when tokens or scenic layout are configured
        all_tokens = set(self.tokens_light) | set(self.tokens_dark)
        if has_styled_surface or all_tokens:
            if has_styled_surface:
                lines.extend(
                    [
                        ".chatlogin.page h1 {",
                        "  font-size: clamp(1.9rem, 3.4vw, 2.45rem);",
                        "  font-weight: 700;",
                        "  letter-spacing: -0.025em;",
                        "  line-height: 1.15;",
                        "  color: var(--cl-text, inherit);",
                        "}",
                    ]
                )
            if "accent_bright" in all_tokens or "accent" in all_tokens:
                lines.extend(
                    [
                        ".chatlogin.page h1 i {",
                        "  width: 0.22em;",
                        "  height: 0.22em;",
                        "  margin-left: 0.14em;",
                        "  background: var(--cl-accent-bright, var(--cl-accent));",
                        "}",
                    ]
                )
            if "muted" in all_tokens or has_styled_surface:
                lines.extend(
                    [
                        ".chatlogin.page .lead,\n.chatlogin__subtitle {",
                        "  margin-top: 0.5rem;",
                        "  font-size: 0.94rem;",
                        "  color: var(--cl-muted, inherit);",
                        "}",
                    ]
                )
            if has_styled_surface:
                lines.extend(
                    [
                        ".chatlogin.page .form {",
                        "  margin-top: 1.55rem;",
                        "  gap: 0.9rem;",
                        "}",
                        ".chatlogin.page .form span {",
                        "  left: 0.95rem;",
                        "  top: 0.52rem;",
                        "  font-size: 0.76rem;",
                        "  font-weight: 600;",
                        "  color: var(--cl-muted, inherit);",
                        "}",
                    ]
                )
            input_decls: list[str] = []
            if has_styled_surface:
                input_decls.extend(
                    [
                        "  padding: 1.72rem 0.95rem 0.62rem;",
                        "  border-radius: 0.85rem;",
                        "  transition: border-color 0.16s ease, box-shadow 0.16s ease, background-color 0.16s ease;",
                    ]
                )
            if "border" in all_tokens:
                input_decls.append("  border: 1px solid var(--cl-border);")
            if "input" in all_tokens:
                input_decls.append("  background: var(--cl-input);")
            if "text" in all_tokens:
                input_decls.append("  color: var(--cl-text);")
            if input_decls:
                lines.append(".chatlogin.page .form input {")
                lines.extend(input_decls)
                lines.append("}")
            focus_decls: list[str] = []
            if "accent" in all_tokens:
                focus_decls.append("  border-color: var(--cl-accent);")
            if "input_focus" in all_tokens:
                focus_decls.append("  background: var(--cl-input-focus);")
            if "ring" in all_tokens:
                focus_decls.append("  box-shadow: 0 0 0 3px color-mix(in srgb, var(--cl-ring) 32%, transparent);")
            if focus_decls:
                lines.append(".chatlogin.page .form input:focus {")
                lines.extend(focus_decls)
                lines.append("}")

            btn_decls: list[str] = []
            if has_styled_surface:
                btn_decls.extend(
                    [
                        "  margin-top: 0.35rem;",
                        "  padding: 0.92rem 1rem;",
                        "  border: 0;",
                        "  border-radius: 0.85rem;",
                        "  font-weight: 700;",
                        "  letter-spacing: 0.04em;",
                        "  transition: transform 0.14s ease, filter 0.16s ease, box-shadow 0.16s ease;",
                    ]
                )
            if "button_bg" in all_tokens:
                btn_decls.append("  background: var(--cl-button-bg);")
            elif "accent" in all_tokens:
                btn_decls.append("  background: var(--cl-accent);")
            if "button_text" in all_tokens:
                btn_decls.append("  color: var(--cl-button-text);")
            if "button_shadow" in all_tokens:
                btn_decls.append("  box-shadow: var(--cl-button-shadow);")
            if btn_decls:
                lines.append('.chatlogin.page .form button,\n.chatlogin button[type="submit"] {')
                lines.extend(btn_decls)
                lines.append("}")
                lines.extend(
                    [
                        '.chatlogin.page .form button:hover,\n.chatlogin button[type="submit"]:hover {',
                        "  transform: translateY(-1px);",
                        "  filter: brightness(1.05);",
                        "}",
                    ]
                )
            if "ring" in all_tokens:
                lines.extend(
                    [
                        '.chatlogin.page .form button:focus-visible,\n.chatlogin button[type="submit"]:focus-visible {',
                        "  outline: 2px solid var(--cl-ring);",
                        "  outline-offset: 3px;",
                        "}",
                    ]
                )
            if "error" in all_tokens:
                lines.append(".chatlogin.page .status,\n.chatlogin__status { color: var(--cl-error); }")

        # 7. Mobile responsive layout for scenic / asymmetric cards
        if self.card.align in {"left", "right"} or self.background.mobile_position:
            lines.append("@media (max-width: 820px) {")
            lines.append("  .chatlogin,\n  .chatlogin.page {")
            lines.append("    justify-items: center;")
            if self.background.mobile_position:
                lines.append(f"    background-position: {self.background.mobile_position};")
            lines.append("    padding: 1.25rem;")
            lines.append("  }")
            lines.append("  .chatlogin__panel,\n  .chatlogin.page > section {")
            lines.append("    margin-left: 0;")
            lines.append("    margin-right: 0;")
            lines.append("    padding: 1.65rem 1.45rem;")
            lines.append("  }")
            lines.append("}")

        if custom_css_text:
            lines.append(f"\n/* custom_css: {self.custom_css} */")
            lines.append(custom_css_text.rstrip())

        return "\n".join(lines) + "\n"

    def apply_to_ui(
        self,
        base: "LoginUI",
        *,
        theme_url_prefix: str | None = None,
        version: str | None = None,
        asset_versions: Mapping[str, str] | None = None,
    ) -> "LoginUI":
        """Return a new LoginUI with this theme's copy, style, logo and stylesheet applied."""
        updates: dict[str, Any] = {}
        if self.style is not None:
            updates["style"] = self.style
        if self.appearance is not None:
            updates["appearance"] = self.appearance
        if self.palette is not None:
            updates["palette"] = self.palette
        if self.layout is not None:
            updates["layout"] = self.layout

        for field_name in (
            "title",
            "subtitle",
            "eyebrow",
            "username_label",
            "password_label",
            "submit_label",
            "guest_url",
            "guest_label",
            "highlights",
        ):
            val = getattr(self.copy, field_name)
            if val is not None:
                updates[field_name] = val

        versions = asset_versions or {}
        if theme_url_prefix is not None:
            clean_prefix = theme_url_prefix.rstrip("/")
            if self.logo.file:
                logo_ver = versions.get(self.logo.file) or version
                updates["logo_url"] = (
                    f"{clean_prefix}/{self.logo.file}?v={logo_ver}"
                    if logo_ver
                    else f"{clean_prefix}/{self.logo.file}"
                )
            if self.has_stylesheet:
                css_url = f"{clean_prefix}/theme.css?v={version}" if version else f"{clean_prefix}/theme.css"
                existing = tuple(base.extra_stylesheet_urls)
                if css_url not in existing:
                    updates["extra_stylesheet_urls"] = existing + (css_url,)
        updates["theme"] = None
        return replace(base, **updates)


@dataclass(frozen=True)
class LoadedTheme:
    """Snapshot of a compiled theme ready for rendering and asset serving."""

    theme: LoginTheme
    css: str
    version: str
    asset_versions: Mapping[str, str]

    def apply_to_ui(self, base: "LoginUI", *, theme_url_prefix: str | None = None) -> "LoginUI":
        return self.theme.apply_to_ui(
            base,
            theme_url_prefix=theme_url_prefix,
            version=self.version,
            asset_versions=self.asset_versions,
        )


class LoginThemeLoader:
    """Hot-reloadable theme loader backed by a config file or static LoginTheme."""

    def __init__(
        self,
        source: str | Path,
        *,
        reload: bool = True,
        on_reload_error: str = "keep_last",
    ) -> None:
        if type(reload) is not bool:
            raise ValueError("reload must be a boolean")
        if on_reload_error not in {"keep_last", "raise"}:
            raise ValueError("on_reload_error must be 'keep_last' or 'raise'")
        self._source_path: Path | None = Path(os.path.expandvars(os.fspath(source))).expanduser()
        self.reload_enabled = reload
        self.on_reload_error = on_reload_error
        self._lock = threading.RLock()
        self._signature: tuple[Any, ...] | None = None
        self._loaded: LoadedTheme | None = None
        self._static_theme: LoginTheme | None = None
        # Validate eagerly at startup so broken paths or configs fail fast.
        self._load_fresh()

    @classmethod
    def from_name(
        cls,
        name: str,
        *,
        home: str | Path | None = None,
        reload: bool = True,
        on_reload_error: str = "keep_last",
    ) -> LoginThemeLoader:
        paths = theme_paths(name, home=home)
        return cls(paths.directory, reload=reload, on_reload_error=on_reload_error)

    @classmethod
    def from_theme(cls, theme: LoginTheme, *, reload: bool = True, on_reload_error: str = "keep_last") -> LoginThemeLoader:
        if not isinstance(theme, LoginTheme):
            raise TypeError("theme must be a LoginTheme")
        if theme.source_file is not None:
            return cls(theme.source_file, reload=reload, on_reload_error=on_reload_error)
        loader = cls.__new__(cls)
        loader._source_path = None
        loader.reload_enabled = False
        loader.on_reload_error = on_reload_error
        loader._lock = threading.RLock()
        loader._signature = None
        loader._static_theme = theme
        loader._loaded = _compile_loaded_theme(theme)
        return loader

    @property
    def source_path(self) -> Path | None:
        return self._source_path

    def validate(self) -> LoginTheme:
        """Reload strictly from disk and return the validated theme."""
        with self._lock:
            if self._static_theme is not None:
                return self._static_theme
            return self._load_fresh().theme

    def current(self) -> LoadedTheme:
        """Return the active theme snapshot, hot-reloading automatically when files change."""
        with self._lock:
            assert self._loaded is not None
            if not self.reload_enabled or self._source_path is None:
                return self._loaded
            try:
                sig = self._compute_signature(self._loaded.theme)
                if sig == self._signature:
                    return self._loaded
                return self._load_fresh()
            except Exception as exc:
                if self.on_reload_error == "raise":
                    raise
                _LOG.warning("Failed to hot-reload ChatLogin theme from %s; keeping last good version: %s", self._source_path, exc)
                return self._loaded

    def resolve_asset(self, name: str) -> tuple[bytes, str, str]:
        """Return ``(bytes, content_type, version_etag)`` for ``theme.css`` or a declared local asset."""
        loaded = self.current()
        if name == "theme.css":
            if not loaded.theme.has_stylesheet:
                raise FileNotFoundError("Theme defines no stylesheet")
            return loaded.css.encode("utf-8"), "text/css; charset=utf-8", loaded.version
        if name not in loaded.theme.declared_assets:
            raise FileNotFoundError(f"Asset not declared in theme: {name}")
        if loaded.theme.source_dir is None:
            raise FileNotFoundError("In-memory theme has no asset directory")
        limit = MAX_CSS_BYTES if name.endswith(".css") else MAX_ASSET_BYTES
        _, data, media_type = _resolve_contained_asset(loaded.theme.source_dir, name, max_bytes=limit)
        version = loaded.asset_versions.get(name) or hashlib.sha256(data).hexdigest()[:12]
        return data, media_type, version

    def _compute_signature(self, current_theme: LoginTheme) -> tuple[Any, ...]:
        assert self._source_path is not None
        config_file = _resolve_config_file(self._source_path)
        st = config_file.stat()
        entries: list[tuple[str, int, int]] = [(str(config_file), st.st_mtime_ns, st.st_size)]
        if current_theme.source_dir is not None:
            for asset_name in sorted(current_theme.declared_assets):
                asset_path = current_theme.source_dir / asset_name
                astat = asset_path.stat()
                entries.append((asset_name, astat.st_mtime_ns, astat.st_size))
        return tuple(entries)

    def _load_fresh(self) -> LoadedTheme:
        assert self._source_path is not None
        config_file = _resolve_config_file(self._source_path)
        theme = LoginTheme.from_file(config_file)
        loaded = _compile_loaded_theme(theme)
        self._signature = self._compute_signature(theme)
        self._loaded = loaded
        return loaded


def _compile_loaded_theme(theme: LoginTheme) -> LoadedTheme:
    asset_versions: dict[str, str] = {}
    custom_css_text: str | None = None
    if theme.source_dir is not None:
        for asset_name in sorted(theme.declared_assets):
            limit = MAX_CSS_BYTES if asset_name.endswith(".css") else MAX_ASSET_BYTES
            _, data, _ = _resolve_contained_asset(theme.source_dir, asset_name, max_bytes=limit)
            asset_versions[asset_name] = hashlib.sha256(data).hexdigest()[:12]
            if asset_name == theme.custom_css:
                try:
                    custom_css_text = data.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ValueError(f"custom_css {asset_name!r} must be valid UTF-8") from exc
    css = theme.render_css(asset_versions=asset_versions, custom_css_text=custom_css_text) if theme.has_stylesheet else ""
    digest = hashlib.sha256()
    digest.update(json.dumps(theme.to_dict(), sort_keys=True, ensure_ascii=False).encode("utf-8"))
    digest.update(css.encode("utf-8"))
    for k, v in sorted(asset_versions.items()):
        digest.update(f"{k}={v};".encode("utf-8"))
    version = digest.hexdigest()[:12]
    return LoadedTheme(
        theme=theme,
        css=css,
        version=version,
        asset_versions=MappingProxyType(asset_versions),
    )


def _parse_tokens(mapping: Mapping[str, Any], section: str) -> dict[str, str]:
    _check_keys(mapping, _TOKEN_KEYS, section)
    return {key: _safe_css_value(val, f"{section}.{key}") for key, val in mapping.items()}


def coerce_theme_loader(
    theme: LoginTheme | LoginThemeLoader | str | Path | None,
    *,
    home: str | Path | None = None,
    reload: bool = True,
) -> LoginThemeLoader | None:
    """Resolve a theme name, path, LoginTheme, or LoginThemeLoader into a loader."""
    if theme is None:
        return None
    if isinstance(theme, LoginThemeLoader):
        return theme
    if isinstance(theme, LoginTheme):
        return LoginThemeLoader.from_theme(theme, reload=reload)
    if isinstance(theme, Path):
        return LoginThemeLoader(theme, reload=reload)
    if isinstance(theme, str):
        text = theme.strip()
        if not text:
            raise ValueError("Theme reference must not be empty")
        looks_like_path = (
            "/" in text
            or "\\" in text
            or text.startswith((".", "~"))
            or text.endswith((".json", ".toml"))
        )
        if looks_like_path:
            return LoginThemeLoader(Path(text), reload=reload)
        validate_theme_name(text)
        return LoginThemeLoader.from_name(text, home=home, reload=reload)
    raise TypeError("theme must be a LoginTheme, LoginThemeLoader, theme name, or path")


def list_themes(*, home: str | Path | None = None) -> list[dict[str, Any]]:
    """List configured themes under ``<home>/chatlogin/themes`` without creating directories."""
    root = themes_root(home=home)
    if not root.is_dir():
        return []
    entries: list[dict[str, Any]] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name):
        if not child.is_dir():
            continue
        json_file = child / "theme.json"
        toml_file = child / "theme.toml"
        config_file = json_file if json_file.is_file() else (toml_file if toml_file.is_file() else None)
        if config_file is None:
            continue
        item: dict[str, Any] = {"name": child.name, "directory": str(child), "config": str(config_file)}
        try:
            loaded = LoginTheme.from_file(config_file)
            item["valid"] = True
            item["style"] = loaded.style or "classic"
        except Exception as exc:
            item["valid"] = False
            item["error"] = str(exc)
        entries.append(item)
    return entries


def preset_theme_dict(name: str, *, preset: str = "scenic") -> dict[str, Any]:
    """Return a clean starter theme dictionary for ``scenic``, ``minimal``, or ``classic``."""
    if preset not in _VALID_PRESETS:
        raise ValueError(f"Unknown theme preset {preset!r}; choose from {', '.join(sorted(_VALID_PRESETS))}")
    if preset == "minimal":
        return {
            "schema_version": THEME_SCHEMA_VERSION,
            "name": name,
            "style": "minimal",
            "appearance": "system",
            "copy": {
                "title": "登录",
                "subtitle": "",
                "submit_label": "登录",
            },
            "card": {
                "align": "center",
                "width": "24rem",
                "padding": "2.15rem 2rem",
                "radius": "1.25rem",
                "hide_initial": True,
            },
            "tokens": {
                "light": {
                    "accent": "#0f766e",
                    "ring": "#2dd4bf",
                    "card": "#ffffff",
                    "text": "#0f172a",
                    "muted": "#64748b",
                    "input": "#f8fafc",
                    "input_focus": "#ffffff",
                    "border": "#e2e8f0",
                    "shadow": "0 20px 50px rgba(15, 23, 42, 0.08)",
                    "button_bg": "#0f766e",
                    "button_text": "#ffffff",
                },
                "dark": {
                    "accent": "#2dd4bf",
                    "ring": "#5eead4",
                    "card": "#111827",
                    "text": "#f8fafc",
                    "muted": "#94a3b8",
                    "input": "#0f172a",
                    "input_focus": "#1e293b",
                    "border": "#334155",
                    "shadow": "0 24px 60px rgba(0, 0, 0, 0.45)",
                    "button_bg": "#14b8a6",
                    "button_text": "#042f2e",
                },
            },
        }
    if preset == "classic":
        return {
            "schema_version": THEME_SCHEMA_VERSION,
            "name": name,
            "style": "classic",
            "palette": "forest",
            "layout": "card",
            "appearance": "system",
            "copy": {
                "title": "登录",
                "subtitle": "",
                "eyebrow": "",
                "submit_label": "登录",
            },
        }
    # Default: scenic frosted-glass right-card preset inspired by full-bleed artwork themes.
    return {
        "schema_version": THEME_SCHEMA_VERSION,
        "name": name,
        "style": "minimal",
        "appearance": "system",
        "copy": {
            "title": "登录",
            "subtitle": "",
            "submit_label": "登录",
        },
        "background": {
            "color_light": "#dceefa",
            "color_dark": "#0b1526",
            "overlay_light": "linear-gradient(105deg, rgba(12, 34, 62, 0.06) 0%, rgba(242, 249, 255, 0.16) 52%, rgba(246, 251, 255, 0.44) 100%)",
            "overlay_dark": "linear-gradient(105deg, rgba(6, 13, 25, 0.10) 0%, rgba(7, 16, 30, 0.28) 54%, rgba(7, 15, 28, 0.56) 100%)",
            "position": "left center",
            "mobile_position": "32% center",
            "size": "cover",
        },
        "card": {
            "align": "right",
            "width": "25.5rem",
            "margin_inline": "clamp(0rem, 4.5vw, 5.25rem)",
            "padding": "2.15rem 2.05rem",
            "radius": "1.4rem",
            "blur": "20px",
            "accent_bar": "linear-gradient(90deg, #00aeec 0%, #5ce1ff 55%, #f5b942 100%)",
            "hide_initial": True,
        },
        "tokens": {
            "light": {
                "accent": "#008fd6",
                "accent_bright": "#00c4ff",
                "ring": "#38c9ff",
                "card": "rgba(255, 255, 255, 0.80)",
                "text": "#0f1b2d",
                "muted": "#4b5c74",
                "input": "rgba(255, 255, 255, 0.90)",
                "input_focus": "#ffffff",
                "border": "rgba(0, 143, 214, 0.26)",
                "shadow": "0 24px 64px rgba(10, 38, 71, 0.22), 0 0 0 1px rgba(255, 255, 255, 0.65) inset",
                "button_bg": "linear-gradient(135deg, #0094dc 0%, #00b8f4 60%, #24cef9 100%)",
                "button_text": "#ffffff",
                "button_shadow": "0 10px 24px rgba(0, 152, 223, 0.30)",
            },
            "dark": {
                "accent": "#18b8f5",
                "accent_bright": "#66e0ff",
                "ring": "#66e0ff",
                "card": "rgba(11, 20, 36, 0.74)",
                "text": "#eef6ff",
                "muted": "#9eb4ce",
                "input": "rgba(9, 17, 31, 0.80)",
                "input_focus": "rgba(12, 24, 43, 0.94)",
                "border": "rgba(88, 203, 255, 0.30)",
                "shadow": "0 28px 72px rgba(2, 8, 20, 0.62), 0 0 0 1px rgba(102, 224, 255, 0.18) inset",
                "button_bg": "linear-gradient(135deg, #00a5e8 0%, #2fd0ff 65%, #7de9ff 100%)",
                "button_text": "#031524",
                "button_shadow": "0 10px 28px rgba(0, 195, 255, 0.28)",
            },
        },
    }


def _dump_toml(data: Mapping[str, Any]) -> str:
    def _fmt_scalar(val: Any) -> str:
        if isinstance(val, bool):
            return "true" if val else "false"
        if isinstance(val, int):
            return str(val)
        if isinstance(val, str):
            return json.dumps(val, ensure_ascii=False)
        if isinstance(val, (list, tuple)):
            return "[" + ", ".join(_fmt_scalar(item) for item in val) + "]"
        raise TypeError(f"Unsupported TOML value: {type(val).__name__}")

    lines: list[str] = []
    tables: list[tuple[str, Mapping[str, Any]]] = []
    for key, val in data.items():
        if isinstance(val, Mapping):
            tables.append((key, val))
        else:
            lines.append(f"{key} = {_fmt_scalar(val)}")
    for table_name, table in tables:
        subtables: list[tuple[str, Mapping[str, Any]]] = []
        scalars: list[tuple[str, Any]] = []
        for k, v in table.items():
            if isinstance(v, Mapping):
                subtables.append((f"{table_name}.{k}", v))
            else:
                scalars.append((k, v))
        if scalars:
            lines.append("")
            lines.append(f"[{table_name}]")
            for k, v in scalars:
                lines.append(f"{k} = {_fmt_scalar(v)}")
        for sub_name, sub_map in subtables:
            lines.append("")
            lines.append(f"[{sub_name}]")
            for k, v in sub_map.items():
                lines.append(f"{k} = {_fmt_scalar(v)}")
    return "\n".join(lines).lstrip() + "\n"


def scaffold_theme(
    target_dir: str | Path,
    *,
    name: str = "custom",
    preset: str = "scenic",
    fmt: str = "json",
    force: bool = False,
) -> Path:
    """Create a starter theme config file inside ``target_dir``."""
    if fmt not in {"json", "toml"}:
        raise ValueError("fmt must be 'json' or 'toml'")
    directory = Path(os.path.expandvars(os.fspath(target_dir))).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    config_path = directory / f"theme.{fmt}"
    other_path = directory / ("theme.toml" if fmt == "json" else "theme.json")
    if not force and (config_path.exists() or other_path.exists()):
        existing = config_path if config_path.exists() else other_path
        raise FileExistsError(f"Theme config already exists: {existing}")
    if force and other_path.exists():
        other_path.unlink()
    data = preset_theme_dict(name, preset=preset)
    # Validate round-trip before writing.
    LoginTheme.from_dict(data, validate_files=False)
    content = (json.dumps(data, ensure_ascii=False, indent=2) + "\n") if fmt == "json" else _dump_toml(data)
    config_path.write_text(content, encoding="utf-8")
    return config_path


__all__ = [
    "LoadedTheme",
    "LoginTheme",
    "LoginThemeLoader",
    "THEME_ASSET_MEDIA_TYPES",
    "THEME_SCHEMA_VERSION",
    "ThemeBackground",
    "ThemeCard",
    "ThemeCopy",
    "ThemeLogo",
    "coerce_theme_loader",
    "list_themes",
    "preset_theme_dict",
    "scaffold_theme",
]
