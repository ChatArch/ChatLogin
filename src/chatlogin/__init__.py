"""ChatLogin reusable authentication. Web dependencies are imported only on demand."""
from .credentials import (
    AsyncCallbackBackend,
    AsyncCredentialBackend,
    CallbackBackend,
    CredentialBackend,
    PasswordBackend,
    PasswordHash,
    hash_password,
    verify_pbkdf2,
)
from .identity import AccessDenied, Principal, Role, require_admin, require_owner, require_role, require_user
from .managed import (
    ConflictError,
    ManagedConflictError,
    ManagedError,
    ManagedNotFoundError,
    ManagedPermissionError,
    ManagedPrincipal,
    ManagedSessionStore,
    ManagedUsers,
    ManagedValidationError,
    NotFoundError,
    PermissionDenied,
    SQLiteUserStore,
    UserRecord,
    ValidationError,
)
from .paths import StatePaths, ThemePaths, state_paths, theme_paths, themes_root
from .private_sqlite import PrivateSQLite
from .security import LoginRateLimiter, require_csrf, safe_next
from .sessions import IssuedSession, MemorySessionStore, Session, SessionManager, SessionStore, StoreFull
from .sqlite import SQLiteSessionStore
from .themes import (
    LoadedTheme,
    LoginTheme,
    LoginThemeLoader,
    ThemeBackground,
    ThemeCard,
    ThemeCopy,
    ThemeLogo,
    list_themes,
    scaffold_theme,
)

__version__ = "0.4.0"
__all__ = [
    "__version__", "AccessDenied", "Principal", "Role", "require_admin", "require_owner", "require_role", "require_user",
    "AsyncCallbackBackend", "AsyncCredentialBackend", "CallbackBackend", "CredentialBackend",
    "PasswordBackend", "PasswordHash", "hash_password", "verify_pbkdf2",
    "StatePaths", "ThemePaths", "state_paths", "theme_paths", "themes_root",
    "LoadedTheme", "LoginTheme", "LoginThemeLoader", "ThemeBackground", "ThemeCard", "ThemeCopy", "ThemeLogo",
    "list_themes", "scaffold_theme",
    "LoginRateLimiter", "require_csrf", "safe_next", "IssuedSession",
    "MemorySessionStore", "PrivateSQLite", "Session", "SessionManager", "SessionStore", "StoreFull",
    "SQLiteSessionStore",
    "ConflictError", "ManagedConflictError", "ManagedError", "ManagedNotFoundError",
    "ManagedPermissionError", "ManagedPrincipal", "ManagedSessionStore", "ManagedUsers",
    "ManagedValidationError", "NotFoundError", "PermissionDenied", "SQLiteUserStore", "UserRecord",
    "ValidationError",
]
