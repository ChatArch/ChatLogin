# Python 接口树

## 核心层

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
├── PasswordBackend(accounts)         # 固定单账号或多账号
├── CallbackBackend(authenticate)     # 宿主用户库/已有哈希验证
└── AsyncCallbackBackend(authenticate) # 异步宿主用户库/上游验证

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

## 托管用户（0.2.0）

```text
chatlogin.managed
├── UserRecord                         # 安全视图：不含密码、hash、CSRF 或 session token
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

这是显式采用的应用账户预设，不迁移固定账号、回调或 ChatVoice 用户库。`in_memory` 仅用于演示/测试且必须在 shutdown 关闭；角色不改变宿主 `require_owner` 的业务语义。完整接口与路由见[托管用户](managed-users.md)。

## 可内嵌托管用户插件

0.2.1：`FastAPIAuth` 与 `ManagedAuth` 增加 `api_discovery(request)`、`navigation_from_request(request)`、`render_account_menu(request, ui=None)`；可选 UI 类 `chatlogin.account_ui.AccountMenuUI(mode="gear" | "links", template_dirs=None, template_name=..., renderer=None)`。HTTP 操作见 `GET {prefix}/api` 和[新服务接入](service-onboarding.md)。

`create_managed_auth(..., pages=True)` 挂载默认页面与接口；`pages=False` 只挂载接口，保留宿主前端。详见[插件集成](managed-users.md#plugin)。

## 内建可选 ChatVoice 后端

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

核心包即可导入，两类也从 `chatlogin.backends` 导出。固定 ChatVoice schema / `chatvoice` 命名空间，只产生 USER 身份；不建表、不迁移、不负责账号创建、HTTP 或 owner 权限。接入与三种 UI 模式见 [接入文档](integration.md)。

## ChatVoice 托管 facade（0.2.0）

```text
chatlogin.backends
├── ChatVoiceManagedStore(connect, lock, clock, *, max_users=10000, max_sessions=10000)
│   └── initialize()
├── initialize_chatvoice_managed_schema(connection) -> None
└── adopt_owner(store, exact_existing_account_or_id) -> UserRecord
```

该 facade 面向受信任同进程 ChatVoice 宿主，复用原 `accounts` 与 `auth_sessions`。schema 初始化是显式、幂等、additive 的；owner 采用只接受精确既有账号或 ID，已有 owner 时失败。启用管理元数据后，legacy 登录使用 metadata-aware 账号键匹配大小写变体并保留原账号文本、ID、盐和哈希；未启用管理元数据的旧库继续精确账号匹配。完整边界见 [ChatVoice legacy schema 集成](chatvoice-managed.md)。

## FastAPI 适配层

安装 `ChatLogin[web]` 后可用。`FastAPIAuth` 可接收同步 `CredentialBackend` 或异步 `AsyncCredentialBackend`；同步调用会在线程池执行，异步调用会被 await。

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

传入 `LoginUI` 时额外注册：

```text
GET {prefix}/                  # 默认或宿主覆盖的登录页
GET {prefix}/assets/login.css
GET {prefix}/assets/login.js
GET {prefix}/assets/client.js   # 默认页共用的 TypeScript 编译模块
GET {prefix}/assets/ui.js       # 默认页与 React 共用文案/视觉选项
GET {prefix}/assets/account-menu.css
```

当同时向 `FastAPIAuth` / `ManagedAuth` / `create_managed_auth`（或 `LoginUI(theme=...)`）传入外部配置主题时，额外注册：

```text
GET {prefix}/theme/{name}       # 生成的 CSP 安全 theme.css 与配置显式声明的本地图片/字体资源
```

不传 `LoginUI` 时没有页面和静态资源，适合宿主保留原前端的 headless 接入。

## UI 层

仅渲染 UI 时安装 `ChatLogin[ui]` 即可；它只引入 Jinja2，不要求 FastAPI。`ChatLogin[web]` 包含 UI 与 FastAPI/Starlette 适配层。

```text
chatlogin.ui
└── LoginUI(
      title,
      subtitle,
      palette="indigo" | "forest" | "amber",
      layout="card" | "split",
      appearance="system" | "light" | "dark",
      guest_url=None,
      guest_label="以访客身份继续",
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

外部主题（0.4.0）通过 `theme.json` 或 `theme.toml` 定义风格、文案（空 `subtitle` 或空 `eyebrow` 自动隐藏）、卡片对齐与毛玻璃效果、浅/深色背景图、品牌徽标、设计 token 以及可选 `custom.css`。`LoginThemeLoader` 监听文件修改并热重载，热重载失败默认回退至上一个有效版本；所有静态资源必须位于主题目录内且非符号链接，未在配置中声明的文件（包括 `theme.json` 本身）绝不通过 HTTP 暴露。

`style` 选择整页设计，每套都有自己的构图、插画、表单样式和文案：

| `style` | 页面 |
| --- | --- |
| `classic` | 默认的卡片/分栏页，配合 `palette` 与 `layout` |
| `town` | 插画小镇，表单在街道上方 |
| `feed` | 缓慢滚动的图文卡片墙，`highlights` 可换成站点自己的标题 |
| `mascot` | 小熊和小猫看着输入框，填密码时捂眼睛 |
| `poster` | 站名占满版面的撞色海报 |
| `night` | 月夜营地，表单在右侧 |
| `notebook` | 摊开的手账，`highlights` 是左页的清单 |
| `minimal` | 大字、留白和一个圆点 |
| `terminal` | 终端窗口 |

`appearance` 对 `town`、`feed`、`mascot`、`minimal` 有效，其余几套只有一种明暗。`palette`和 `layout` 不影响这些页面。`logo_url` 是同源图片。插画都是页面内的 SVG，动画会遵循系统的“减少动态效果”。指定了自有 `template_name` 或 `renderer` 时以宿主的为准。自定义 HTTP 宿主还须在 `assets_path` 下提供 `style-base.css` 和 `style-<name>.css`；React `LoginForm` 目前只有经典样式。

宿主模板放在 `template_dirs` 中并优先于包内模板。可以 `{% extends "chatlogin/login.html" %}` 覆盖单个 block，也可以提供整页模板，或传入直接返回 HTML 的 renderer。

## 最小后端接入

```python
from chatlogin import CallbackBackend, Principal, Role, verify_pbkdf2

def authenticate(username: str, password: str) -> Principal | None:
    row = my_user_database.find(username)
    if row and verify_pbkdf2(password, row.salt, row.digest, iterations=row.iterations):
        return Principal(row.id, row.display_name, Role(row.role))
    return None

backend = CallbackBackend(authenticate)
```

异步上游使用 `AsyncCallbackBackend`：

```python
from chatlogin import AsyncCallbackBackend, Principal

async def authenticate(username: str, password: str) -> Principal | None:
    row = await upstream.verify(username, password)
    return Principal(row.id, row.display_name) if row else None

backend = AsyncCallbackBackend(authenticate)
```

同步和异步 callback 都会先验证 username/password 的 UTF-8 字节上限。非法输入不会调用宿主回调；宿主必须返回已认证 `Principal` 或 `None`，guest/其他对象会失败关闭。

宿主仍拥有账户表、密码材料、业务资源 owner 和权限策略。ChatLogin 不创建默认生产账号，也不把 `admin` 角色解释成可访问所有业务数据。

## 运行态路径

```python
from chatlogin import PrivateSQLite, SQLiteSessionStore, state_paths

paths = state_paths("my-site")
store = SQLiteSessionStore.for_instance("my-site")
private = PrivateSQLite(paths.directory / "leaf-package.sqlite3")
```

默认 session 路径为 `<ChatArch home>/chatlogin/instances/<instance>/sessions.sqlite3`。导入包和仅计算路径不会创建对象；初始化 `PrivateSQLite` 或 store 时才安全创建缺失的私有目录与主库。叶子包可以用 `with private.connect() as connection:` 复用相同边界，并在上下文正常退出时提交、异常时回滚；`immediate=True` 会在交付连接前执行 `BEGIN IMMEDIATE`。

POSIX 实现逐级 no-follow 校验祖先 owner 与写权限，要求最终数据目录由服务 UID 拥有且恰为 `0700`。主库以真实 file URI 的 `mode=rw` 打开；已有主库和 sidecar 必须是服务 UID 拥有、单链接、恰为 `0600` 的普通文件，绝不 chmod 历史对象。SQLite 在可信父目录中新建的安全 sidecar 才可按需规范为 `0600`。这套边界不依赖 fd alias，也不排除同 UID 进程；同 UID 与 root 在信任边界内。

缺少所需 dir-fd/no-follow 原语的 POSIX 平台失败关闭。非 POSIX 保留隔离的旧路径行为，不把 mode bits 当作 Windows ACL 保证；宿主仍需用平台 ACL 保护目录。此 API 面向可信本地文件系统，不支持网络/共享文件系统。

宿主需要清理私有上下文索引时，调用 `SessionManager.purge_expired()`，由 manager 使用已验证 instance 与 clock 委托给 store；不要复制 TTL 计算或访问 store 私有成员。
## 包内演示应用

安装 `ChatLogin[demo]` 后，`chatlogin.demo.create_demo_app(origin=...)` 返回完整的隔离演示应用；`chatlogin serve` 是对应的薄 CLI。它展示真实后端和 UI，但不充当生产身份中心。见 [快速接入](quickstart.md) 与 [演示站](demo.md)。

## 演示宿主的隔离接口

这些接口只在开发预览的演示应用中挂载，不属于生产账号管理API。

| 请求 | 契约 |
| --- | --- |
| `GET /api/demo/accounts` | 仅返回写死的公开合成A/B凭据，不查宿主用户库 |
| `GET /api/demo/{mode}/records` | 登录后仅列出本人样例 |
| `GET /api/demo/{mode}/records/{id}` | 当前用户必须为owner |
| `POST /api/demo/{mode}/records/{id}/touch` | 同源、当前会话CSRF、owner；不接受请求body |

参见[多用户边界](demo.md#user-isolation)。
