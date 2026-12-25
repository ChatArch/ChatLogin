# Python Interface Tree

## Core Layer

```text
chatlogin
├── __version__
├── Principal / Role
│   ├── Principal.guest()
│   └── principal.authenticated
├── require_user(principal)
├── require_role(principal, *roles)
└── require_owner(principal, owner_id)

chatlogin
├── PasswordHash
├── hash_password(password)
├── verify_pbkdf2(password, salt, digest, iterations=310000)
├── CredentialBackend                 # Protocol: authenticate(username, password)
├── AsyncCredentialBackend            # Protocol: async authenticate(username, password)
├── PasswordBackend(accounts)         # fixed single account or multiple accounts
├── CallbackBackend(authenticate)     # host user database / existing hash verification
└── AsyncCallbackBackend(authenticate) # async host database / upstream verification

chatlogin
├── SessionStore                      # Protocol
├── MemorySessionStore(max_sessions)  # demo/test only
├── PrivateSQLite(database, timeout=5)
│   └── connect(immediate=False)
├── SQLiteSessionStore(database)
├── SQLiteSessionStore.for_instance(instance, home=None)
├── Session / IssuedSession
└── SessionManager(store, instance, ttl)
    ├── issue(principal, previous_token=None)
    ├── resolve(token)
    ├── purge_expired()
    ├── revoke(token)
    └── digest(token)

chatlogin
├── require_csrf(session, submitted)
├── safe_next(value, default="/")
└── LoginRateLimiter(limit, window, max_keys)
```

## Managed Users (0.2.0)

```text
chatlogin.managed
├── UserRecord                         # safe view: no password, hash, CSRF, or session token
└── ManagedUsers
    ├── for_instance(instance, home=None, ...)
    ├── in_memory(instance, ttl=300, max_users=..., max_sessions=...)
    ├── bootstrap_owner(username, password, display_name="") -> UserRecord
    ├── authenticate(username, password) -> ManagedPrincipal | None
    ├── create_user(actor, username, password, role=Role.USER, display_name="")
    ├── update_user(...) / reset_password(...) / change_password(...)
    ├── delete_user(...) / transfer_owner(...)
    └── store / sessions

chatlogin.managed_web
└── create_managed_auth(instance, origin, users=None, prefix="/auth", ...)
    └── ManagedAuth.router / .users / .current_user / .csrf_user / .admin_user / .cookie
```

This is an explicit application-account preset; it does not migrate fixed-account, callback, or ChatVoice user stores. `in_memory` is demo/test-only and must close at shutdown; roles do not change the host meaning of `require_owner`. See [Managed Users](managed-users.md) for routes and details.

## Embeddable Managed-user Plugin

0.2.1: `FastAPIAuth` and `ManagedAuth` expose `api_discovery(request)`, `navigation_from_request(request)`, and `render_account_menu(request, ui=None)`; optional `chatlogin.account_ui.AccountMenuUI(mode="gear" | "links", template_dirs=None, template_name=..., renderer=None)` renders the fragment. Discover HTTP operations through `GET {prefix}/api`; see [New Service Onboarding](service-onboarding.en.md).

`create_managed_auth(..., pages=True)` mounts default pages and APIs; `pages=False` mounts APIs only and preserves the host frontend. See [plugin integration](managed-users.md#plugin).

## Built-in Optional ChatVoice Backend

```text
chatlogin.backends.chatvoice
├── ChatVoiceAuth(connect, lock, clock, *, ttl, max_sessions=10000)
│   ├── login(account, password) -> IssuedSession | None
│   ├── resolve_row(token) -> dict | None
│   ├── check_csrf(auth, submitted)
│   ├── logout(token)
│   └── store / backend / manager
└── ChatVoiceSessionStore(connect, lock, clock, *, max_sessions=10000)
    ├── put(instance, digest, session, *, previous_digest=None)
    ├── get(instance, digest) / read_row(instance, digest)
    ├── session_from_row(row)
    ├── delete(instance, digest)
    └── purge_expired(instance, now)
```

Available in the core package, also exported from `chatlogin.backends`. Fixed ChatVoice schema / `chatvoice` namespace, USER identities only; no table creation, migration, account management, HTTP or owner policy. See [Integration](integration.en.md) for all three UI modes.

## ChatVoice Managed Facade (0.2.0)

```text
chatlogin.backends
├── ChatVoiceManagedStore(connect, lock, clock, *, max_users=10000, max_sessions=10000)
│   └── initialize()
├── initialize_chatvoice_managed_schema(connection) -> None
└── adopt_owner(store, exact_existing_account_or_id) -> UserRecord
```

This facade is for a trusted same-process ChatVoice host and reuses the original `accounts` and `auth_sessions` tables. Schema initialization is explicit, idempotent, and additive. Owner adoption accepts only an exact existing account or id and fails when an owner already exists. After management metadata is enabled, legacy login uses a metadata-aware account key for case variants while preserving the original account text, ID, salt, and hash; legacy databases without management metadata retain exact account matching. See [ChatVoice legacy schema integration](chatvoice-managed.en.md) for boundaries.

## FastAPI Adapter

Available with `ChatLogin[web]`. `FastAPIAuth` accepts a sync `CredentialBackend` or an async `AsyncCredentialBackend`; sync calls run in the threadpool and async calls are awaited.

```text
chatlogin.fastapi
├── FastAPIAuth
│   ├── router
│   ├── current_user(request) -> Principal
│   ├── csrf_user(request) -> Principal
│   ├── roles(*roles) -> FastAPI dependency
│   └── cookie / sessions / ui
├── CookieSettings(name, path, max_age, secure, same_site, http_only)
├── GET  {prefix}/session
├── POST {prefix}/login
└── POST {prefix}/logout
```

When `LoginUI` is provided, these routes are also registered:

```text
GET {prefix}/                  # packaged or host-overridden login page
GET {prefix}/assets/login.css
GET {prefix}/assets/login.js
GET {prefix}/assets/client.js   # compiled TypeScript client shared by the default page
GET {prefix}/assets/ui.js       # shared copy and visual options
GET {prefix}/assets/account-menu.css
```

When a config-driven theme is also provided to `FastAPIAuth` / `ManagedAuth` / `create_managed_auth` (or via `LoginUI(theme=...)`), one additional route is registered:

```text
GET {prefix}/theme/{name}       # generated CSP-safe theme.css plus declared local image/font assets
```

Without `LoginUI`, no page or asset route is registered. This is the headless mode for hosts that keep their own HTML and JavaScript.

## UI Layer

Install `ChatLogin[ui]` when only UI rendering is needed; it installs Jinja2 without FastAPI. `ChatLogin[web]` includes the UI dependency plus FastAPI/Starlette.

```text
chatlogin.ui
└── LoginUI(
      title,
      subtitle,
      palette="indigo" | "forest" | "amber",
      layout="card" | "split",
      appearance="system" | "light" | "dark",
      guest_url=None,
      guest_label="Continue as guest",  # explicit localization override
      template_dirs=(),
      template_name="chatlogin/login.html",
      stylesheet_url=None,
      renderer=None,
      script_url=None,
      style="classic",
      highlights=(),
      logo_url=None,
      eyebrow=None,
      username_label=None,
      password_label=None,
      submit_label=None,
      extra_stylesheet_urls=(),
      theme=None,
    )
    └── LoginUI.from_theme(source, *, home=None, reload=True, **defaults)

chatlogin.themes
├── LoginTheme.from_file(path) / .from_directory(dir) / .from_name(name, home=None) / .from_dict(data)
├── LoginThemeLoader(source, *, reload=True, on_reload_error="keep_last" | "raise")
├── scaffold_theme(target_dir, *, name="custom", preset="scenic" | "minimal" | "classic", fmt="json" | "toml")
├── list_themes(*, home=None)
└── theme_paths(name, *, home=None) / themes_root(*, home=None)
```

External themes (0.4.0) load `theme.json` or `theme.toml` to customize style, copy (empty `subtitle` or `eyebrow` hides those elements), card alignment and frosted glass, light/dark background images, emblem/logo, design tokens, and optional `custom.css`. `LoginThemeLoader` hot-reloads on file edits and keeps the last known good theme by default on reload errors; only explicitly declared non-symlink files inside the theme directory are served over HTTP (`theme.json`/`theme.toml` are never exposed).

`style` selects a whole page design. Each has its own composition, art, form and wording:

| `style` | Page |
| --- | --- |
| `classic` | The default card/split page, used with `palette` and `layout` |
| `town` | An illustrated town with the form above the street |
| `feed` | A slowly moving wall of picture cards; `highlights` replaces the captions |
| `mascot` | A bear and a cat watch the fields and cover their eyes for the password |
| `poster` | A colour-block poster filled by the site name |
| `night` | A moonlit camp with the form on the right |
| `notebook` | An open notebook; `highlights` is the checklist on the left page |
| `minimal` | Large type, white space and one dot |
| `terminal` | A terminal window |

`appearance` applies to `town`, `feed`, `mascot` and `minimal`; the others have a single look. `palette` and `layout` do not affect these pages. Their built-in wording is Chinese. `logo_url` is a same-origin image. All art is inline SVG, and animation follows the reduced-motion setting. A host `template_name` or `renderer` takes precedence. Custom HTTP hosts must also serve `style-base.css` and `style-<name>.css` under `assets_path`; the React `LoginForm` has the classic look only.

Host templates in `template_dirs` take precedence over packaged templates. A host template can extend `chatlogin/login.html` and override one block, replace the whole page, or a callable renderer can return HTML directly.

## Minimal Host Backend

```python
from chatlogin import CallbackBackend, Principal, Role, verify_pbkdf2

def authenticate(username: str, password: str) -> Principal | None:
    row = my_user_database.find(username)
    if row and verify_pbkdf2(password, row.salt, row.digest, iterations=row.iterations):
        return Principal(row.id, row.display_name, Role(row.role))
    return None

backend = CallbackBackend(authenticate)
```

Use `AsyncCallbackBackend` for async upstreams:

```python
from chatlogin import AsyncCallbackBackend, Principal

async def authenticate(username: str, password: str) -> Principal | None:
    row = await upstream.verify(username, password)
    return Principal(row.id, row.display_name) if row else None

backend = AsyncCallbackBackend(authenticate)
```

Both sync and async callbacks validate username/password UTF-8 byte limits before calling host code. Invalid input is not passed to the callback; host code must return an authenticated `Principal` or `None`, and guest/other objects fail closed.

The host continues to own its account table, password material, resource owners, and policies. ChatLogin creates no default production account and never treats `admin` as permission to read every resource.

## Runtime Paths

```python
from chatlogin import PrivateSQLite, SQLiteSessionStore, state_paths

paths = state_paths("my-site")
store = SQLiteSessionStore.for_instance("my-site")
private = PrivateSQLite(paths.directory / "leaf-package.sqlite3")
```

The default session path is `<ChatArch home>/chatlogin/instances/<instance>/sessions.sqlite3`. Importing the package or calculating paths creates nothing; initializing `PrivateSQLite` or the store securely creates missing private directories and the main database. Leaf packages can reuse the boundary with `with private.connect() as connection:`. A normal context exit commits, an exception rolls back, and `immediate=True` runs `BEGIN IMMEDIATE` before yielding the connection.

The POSIX implementation traverses every ancestor no-follow and validates ownership/write access; the final data directory must be service-UID-owned and exactly `0700`. It opens the main database at its real file URI with `mode=rw`. Existing main databases and sidecars must be service-UID-owned, single-link, regular files with exact mode `0600` and are never chmodded; only safe sidecars newly created by SQLite inside the trusted parent may be normalized to `0600`. The boundary does not rely on an fd alias and does not exclude same-UID processes; same-UID processes and root are trusted here.

POSIX systems without the required dir-fd/no-follow primitives fail closed. Non-POSIX systems retain the isolated legacy path without POSIX mode guarantees, so the host must protect the directory with platform ACLs. This API is for a trusted local filesystem, not a network/shared filesystem.

When a host needs to clean a private context index, call `SessionManager.purge_expired()`. The manager delegates to the store with its validated instance and clock; do not duplicate TTL calculations or access store internals.
## Packaged Demo Application

With `ChatLogin[demo]`, `chatlogin.demo.create_demo_app(origin=...)` returns the isolated demo application; `chatlogin serve` is its thin CLI. It exercises real backends/UI without becoming a production identity center. See [Quick Integration](quickstart.md) and [Demo](demo.md).

## Demo-Host Isolation Endpoints

These routes belong only to the development demo application, not a production account-management API.

| Request | Contract |
| --- | --- |
| `GET /api/demo/accounts` | Returns only explicit public synthetic A/B credentials; never reads a host user database |
| `GET /api/demo/{mode}/records` | Lists only the authenticated user's samples |
| `GET /api/demo/{mode}/records/{id}` | Requires the current user to be the owner |
| `POST /api/demo/{mode}/records/{id}/touch` | Same origin, current-session CSRF, owner; accepts no request body |

See the [multi-user boundary](demo.en.md#user-isolation).
