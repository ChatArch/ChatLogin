"""Packaged login UI with host-overridable templates."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping, Sequence
from urllib.parse import urlsplit

from jinja2 import ChoiceLoader, Environment, FileSystemLoader, PackageLoader, select_autoescape

from .themes import LoginTheme, LoginThemeLoader, coerce_theme_loader

PALETTES = {"indigo", "forest", "amber"}
LAYOUTS = {"card", "split"}
APPEARANCES = {"system", "light", "dark"}
# "classic" is the card/split page. Every other name is a separately designed page
# with its own template and stylesheet.
STYLES = ("classic", "town", "feed", "mascot", "poster", "night", "notebook", "minimal", "terminal")
_CLASSIC_TEMPLATE = "chatlogin/login.html"


def _local_url(value: str, name: str) -> None:
    # Require canonical, unencoded local URLs: no decoding/normalization surprises.
    if (not isinstance(value, str) or not value.startswith("/")
            or value.startswith("//") or any(c in value for c in ("\\", "%"))
            or any(ord(c) < 33 or ord(c) == 127 for c in value)
            or any(part in {".", ".."} for part in urlsplit(value).path.split("/"))):
        raise ValueError(f"{name} must be a canonical local absolute path")


@dataclass(frozen=True)
class LoginUI:
    """Default renderer with optional trusted host templates/HTML renderer.

    Host renderers return trusted HTML without escaping: the host owns escaping,
    scripts, CSP compatibility and safe endpoint wiring. Template directories are
    trusted code too, not a sandbox. Public CSS variables (``--cl-*``) can be set
    on a host ancestor or the component. Guest links only navigate to a host-owned
    path; the host must implement and authorize guest access independently.
    """

    title: str = "ChatLogin"
    subtitle: str = "登录后继续。"
    palette: str = "indigo"
    layout: str = "card"
    template_dirs: Sequence[str | Path] = field(default_factory=tuple)
    template_name: str = _CLASSIC_TEMPLATE
    stylesheet_url: str | None = None
    renderer: Callable[[Mapping[str, object]], str] | None = None
    appearance: str = "system"
    guest_url: str | None = None
    guest_label: str = "以访客身份继续"
    script_url: str | None = None
    style: str = "classic"
    highlights: Sequence[str] = field(default_factory=tuple)
    logo_url: str | None = None
    eyebrow: str | None = None
    username_label: str | None = None
    password_label: str | None = None
    submit_label: str | None = None
    extra_stylesheet_urls: Sequence[str] = field(default_factory=tuple)
    theme: LoginTheme | LoginThemeLoader | None = None

    def __post_init__(self) -> None:
        if self.palette not in PALETTES:
            raise ValueError(f"Unknown palette: {self.palette}")
        if self.layout not in LAYOUTS:
            raise ValueError(f"Unknown layout: {self.layout}")
        if self.appearance not in APPEARANCES:
            raise ValueError(f"Unknown appearance: {self.appearance}")
        if self.style not in STYLES:
            raise ValueError(f"Unknown style: {self.style}")
        if (isinstance(self.highlights, str) or not isinstance(self.highlights, Sequence)
                or any(not isinstance(item, str) for item in self.highlights)):
            raise TypeError("highlights must be a sequence of strings")
        object.__setattr__(self, "highlights", tuple(self.highlights))
        name = self.template_name
        if (not isinstance(name, str) or not name or "\\" in name or ":" in name
                or any(ord(c) < 32 or ord(c) == 127 for c in name)
                or any(part in {"", ".", ".."} for part in name.split("/"))):
            raise ValueError("template_name must be a safe relative template path")
        if isinstance(self.template_dirs, (str, Path)) or not isinstance(self.template_dirs, Sequence):
            raise TypeError("template_dirs must be a sequence of directory paths")
        for directory in self.template_dirs:
            if not isinstance(directory, (str, Path)) or not Path(directory).is_dir():
                raise ValueError("template_dirs must contain existing directories")
        object.__setattr__(self, "template_dirs", tuple(self.template_dirs))
        if self.renderer is not None and not callable(self.renderer):
            raise TypeError("renderer must be callable")
        for name in ("stylesheet_url", "script_url", "guest_url", "logo_url"):
            value = getattr(self, name)
            if value is not None:
                _local_url(value, name)
        if isinstance(self.extra_stylesheet_urls, str) or not isinstance(self.extra_stylesheet_urls, Sequence):
            raise TypeError("extra_stylesheet_urls must be a sequence of local URLs")
        for css_url in self.extra_stylesheet_urls:
            _local_url(css_url, "extra_stylesheet_urls")
        object.__setattr__(self, "extra_stylesheet_urls", tuple(self.extra_stylesheet_urls))
        for name in ("title", "subtitle", "guest_label"):
            if not isinstance(getattr(self, name), str):
                raise TypeError(f"{name} must be a string")
        for name in ("eyebrow", "username_label", "password_label", "submit_label"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be a string or None")
        if self.theme is not None and not isinstance(self.theme, (LoginTheme, LoginThemeLoader)):
            raise TypeError("theme must be a LoginTheme or LoginThemeLoader")

    @classmethod
    def from_theme(
        cls,
        source: LoginTheme | LoginThemeLoader | str | Path,
        *,
        home: str | Path | None = None,
        reload: bool = True,
        **defaults: object,
    ) -> LoginUI:
        """Create a LoginUI attached to a config-driven theme loader."""
        loader = coerce_theme_loader(source, home=home, reload=reload)
        return cls(theme=loader, **defaults)

    def render(self, context: Mapping[str, object]) -> str:
        if self.theme is not None:
            loaded = self.theme.current() if isinstance(self.theme, LoginThemeLoader) else None
            resolved = (
                loaded.apply_to_ui(self)
                if loaded is not None
                else self.theme.apply_to_ui(self)
            )
            return resolved.render(context)
        data = dict(context)
        data.update({
            "title": self.title,
            "subtitle": self.subtitle,
            "palette": self.palette,
            "layout": self.layout,
            "appearance": self.appearance,
            "stylesheet_url": self.stylesheet_url,
            "extra_stylesheet_urls": self.extra_stylesheet_urls,
            "script_url": self.script_url,
            "guest_url": self.guest_url,
            "guest_label": self.guest_label,
            "style": self.style,
            "highlights": self.highlights,
            "logo_url": self.logo_url,
            "eyebrow": self.eyebrow,
            "username_label": self.username_label,
            "password_label": self.password_label,
            "submit_label": self.submit_label,
        })
        if self.renderer is not None:
            html = self.renderer(data)
            if not isinstance(html, str):
                raise TypeError("renderer must return trusted HTML as a string")
            return html
        loaders = []
        if self.template_dirs:
            loaders.append(FileSystemLoader([str(Path(path)) for path in self.template_dirs]))
        loaders.append(PackageLoader("chatlogin.web", "templates"))
        env = Environment(loader=ChoiceLoader(loaders), autoescape=select_autoescape(("html", "xml"), default=True))
        name = self.template_name
        if self.style != "classic" and name == _CLASSIC_TEMPLATE:  # an explicit host template wins
            name = f"chatlogin/styles/{self.style}.html"
        return env.get_template(name).render(**data)
