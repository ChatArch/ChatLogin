"""Resolve owned runtime paths without creating files."""
from dataclasses import dataclass
from pathlib import Path
import os
import re

_SLUG_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_THEME_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")


def validate_instance(instance: str) -> str:
    if not isinstance(instance, str) or not _SLUG_RE.fullmatch(instance):
        raise ValueError("Instance must contain 1..64 ASCII letters, digits, underscores or hyphens")
    return instance


def validate_theme_name(name: str) -> str:
    if not isinstance(name, str) or not _THEME_NAME_RE.fullmatch(name):
        raise ValueError(
            "Theme name must start with an ASCII letter or digit and contain 1..64 ASCII letters, digits, underscores or hyphens"
        )
    return name


def _resolve_home(home: str | Path | None = None) -> Path:
    from chatenv import get_paths
    selected = home if home is not None else get_paths().home_dir
    expanded = os.path.expandvars(os.fspath(selected))
    if "$" in expanded or "\x00" in expanded or not expanded:
        raise ValueError("Home must be nonempty and contain no unresolved variables or NUL")
    try:
        return Path(expanded).expanduser()
    except RuntimeError as exc:
        raise ValueError("Cannot expand home user") from exc


@dataclass(frozen=True)
class StatePaths:
    directory: Path
    database: Path

    @property
    def users_database(self) -> Path:
        """Read-only location for managed users; legacy session storage is unchanged."""
        return self.directory / "users.sqlite3"


@dataclass(frozen=True)
class ThemePaths:
    directory: Path
    json_file: Path
    toml_file: Path


def state_paths(instance: str, *, home: str | Path | None = None) -> StatePaths:
    validate_instance(instance)
    root = _resolve_home(home)
    directory = root / "chatlogin" / "instances" / instance
    return StatePaths(directory, directory / "sessions.sqlite3")


def themes_root(*, home: str | Path | None = None) -> Path:
    """Return the root directory where named ChatLogin theme configs live."""
    return _resolve_home(home) / "chatlogin" / "themes"


def theme_paths(name: str, *, home: str | Path | None = None) -> ThemePaths:
    """Resolve one named theme directory and candidate config files without creating files."""
    validate_theme_name(name)
    directory = themes_root(home=home) / name
    return ThemePaths(
        directory=directory,
        json_file=directory / "theme.json",
        toml_file=directory / "theme.toml",
    )
