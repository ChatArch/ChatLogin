# 更新日志

## 0.4.0 — 2026-12-25

- 新增外部配置文件驱动、支持热重载且严格遵循 CSP 的登录主题体系（`chatlogin.themes`：`LoginTheme`、`LoginThemeLoader`、`scaffold_theme`、`list_themes`，以及只读路径解析 `theme_paths` / `themes_root`）：支持 `theme.json` 与 `theme.toml`，可在不重启服务、不重新发版的前提下动态调整文案、布局对齐、毛玻璃卡片、浅/深色背景图、品牌徽标、设计 token 与可选 `custom.css`。
- `LoginUI` 新增 `eyebrow`、`username_label`、`password_label`、`submit_label`、`extra_stylesheet_urls`、`theme` 与 `LoginUI.from_theme(...)`；空 `subtitle` 或空 `eyebrow` 自动隐藏对应段落。
- `FastAPIAuth` 与 `ManagedAuth` / `create_managed_auth` 新增可选 `theme=...` 参数：启用时自动挂载 `GET {prefix}/theme/{name}`，仅提供生成的 `theme.css` 与配置显式声明且位于主题目录内的静态资源（带内容哈希缓存破坏、防目录穿越与防符号链接逃逸）；不传 `theme` 时保持原有路由与契约完全不变。
- 新增薄 CLI 命令组 `chatlogin theme {path,list,init,validate}`，不引入可选 Web/模板依赖。

## 0.3.0 — 2026-12-22

- `LoginUI(style=...)` 新增八套整页登录设计：`town`、`feed`、`mascot`、`poster`、`night`、`notebook`、`minimal`、`terminal`；默认仍是 `classic`，页面不变。新增 `highlights` 与同源 `logo_url`。
- 演示站 `/templates` 可切换全部风格。

## 0.2.2 — 2026-11-17

- 新增源码 npm 包 `@chatarch/chatlogin`（0.1.0）：无运行时依赖的同源 TypeScript 客户端，覆盖 schema v1 发现、会话、登录、退出和 fresh-CSRF 请求；可选 React 18/19 子入口提供登录与账号菜单。
- Python 默认登录页复用同一 TypeScript 客户端生成的浏览器模块；CSS 保持 Python 资源单源，同步到 npm 包，并增加漂移检查、真实 ASGI fixtures、干净 tarball 消费者及独立前端 CI。
- 默认 `login.js` 改为 ES module；FastAPI 与包内整页示例已同步。自定义 HTTP/标准库宿主采用新模板时须同源提供 `client.js`、`ui.js` 并使用 module script；此模板迁移要求独立于 npm 对已发布 Python 0.2.1 JSON/schema v1 的兼容。
- 登录/退出在同一客户端实例串行，避免在途登录晚于退出恢复 Cookie；固定账号、托管角色和 headless 能力分别呈现。Python 的密码、会话、权限边界与 CLI 保持不变，不引入跨站 SSO、共享 Cookie 或 Node 认证后端。
- 增加中英文前端接入文档与无框架/React 示例；npm 采用独立的 `npm-v0.1.0` 标签与 Trusted Publishing 工作流；Python 通过 `v0.2.2` 标签沿用 PyPI OIDC 发布。

## 0.2.1 — 2026-10-14

- 新增 Host 校验、no-store 的 `GET {prefix}/api`，按真实路由和可信 ASGI mount 发现操作、页面和能力；headless 不声明页面。
- 新增可组合 `AccountMenuUI` 齿轮/链接片段、scoped CSS 和角色感知导航；默认用户管理、本人资料和 managed demo 宿主页复用。
- 新增无默认生产账号的新服务 factory 示例与中英文接入说明；保持既有请求、CSRF、Origin、角色和 URL 契约。

## 0.2.0 — 2026-10-11

- 新增应用显式采用的 managed users 接入面：首个 owner 的环境变量 bootstrap、`ManagedUsers` / `create_managed_auth` 指引、owner/admin/user 角色矩阵，以及默认登录、用户管理和本人资料路由说明。
- 新增 ChatVoice legacy schema 托管用户 facade：`ChatVoiceManagedStore`、`initialize_chatvoice_managed_schema` 与一次性 `adopt_owner`，用于在保留原 `accounts` / `auth_sessions`、稳定用户 ID、密码材料、原始账号文本和业务 `owner_id` 的前提下接入用户管理。
- 修复 legacy adapter 的 managed schema 采用细节：启用管理元数据后使用 metadata-aware 账号键匹配大小写变体，拒绝规范化冲突，并保持未启用管理元数据的旧库继续精确账号匹配；管理写入不改写混合大小写账号或原 ID。
- `chatlogin serve --managed-demo` 提供独立 in-memory 三角色公开合成演示；默认 `serve` 保持原四后端演示。该功能不迁移旧用户库，也不声明 SSO、OAuth 或 MFA。
- 同步中英文 README、MkDocs、CLI 树、能力地图、接口树、快速接入与演示文档；新消费者应显式采用 `ChatLogin>=0.2.0,<0.3.0`，既有 ChatVoice `<0.2` 依赖不受影响。

## 0.1.6 — 2026-10-09

- 四种后端均提供A/B两个独立合成用户，登录表单可选择并填入。
- 新增宿主内存样例的本人读写及双向越权拒绝，真实调用`require_owner`，不接受客户端owner字段；用户身份与数据授权责任分开说明。
- 账号切换与退出继续复用现有CSRF契约；私有异步结果随认证generation失效，不重新填回已清空的页面。
- 同步中英文多用户能力、演示操作及逻辑隔离边界；不更改真实消费方账号或业务数据。

- 收紧首页与表单标题，优先展示可交互登录示例。
- 修复中间宽度卡片裁切；手机模板选项与效果同屏，代码按需展开。
- 外观切换直接更新现有预览，不刷新iframe或清空输入。
- 演示资源增加构建版本URL，避免旧CSS/JS缓存掩盖修复。

## 0.1.5 — 2026-09-24

- 新增已安装 wheel 可直接运行的 `chatlogin serve` 隔离产品演示；默认仅绑定 `127.0.0.1:8765`，反向代理使用显式固定 `--origin`，不信任 forwarded headers。
- 演示站包含中文优先响应式首页、真实的 `PasswordBackend` / `CallbackBackend` / `AsyncCallbackBackend` / `ChatVoiceAuth` 合成登录流程、独立短期有界会话、安全 principal 工作区与实际 `LoginUI` 模板游乐场。
- `ChatLogin[demo]` 现在自包含 FastAPI、Starlette、Jinja2 与 Uvicorn；站点 HTML/CSS/JS 使用 `importlib.resources` 从包内读取，并通过 package-data 同时进入 wheel 与 sdist。
- `LoginUI` 新增可选、仅同源本地路径的 `script_url`，与既有 `stylesheet_url` 一样供可信宿主扩展；默认行为不变。
- 有界 session store 满载时 FastAPI adapter 返回可重试、无敏感细节的 HTTP 503；`ChatVoiceAuth` 新增可选 `max_sessions` 构造参数并保留 10000 默认值。
- 同步更新中英文 README、MkDocs 首页、演示指南、CLI 树、能力地图、Python 接口树与接入/安全文档。演示站不是共享生产登录微服务，也不新增 OAuth、SSO、MFA、邮件、短信或扫码后端。

## 0.1.4 — 2026-09-23

- 新增稳定导出的 `PrivateSQLite` 复用原语，`SQLiteSessionStore` 改为委托它管理私有目录、真实路径 `mode=rw` 连接和事务；保留既有 store API、schema 与会话行为，供依赖 ChatLogin 的叶子包复用。
- POSIX 下逐级 no-follow 校验祖先：可改名后代的目录必须由 root（含用户命名空间映射）或服务 UID 拥有，且不得由不受信任的 group/other 写入；仅在 sticky 语义能保护可信 owner 条目时接受例外，最终数据目录必须由服务 UID 拥有且恰为 `0700`。
- 已有数据库与 `-journal`/`-wal`/`-shm` 必须是服务 UID 拥有、单链接、恰为 `0600` 的普通文件，绝不通过 chmod “修复”历史路径；只为新建私有目录/主库显式设 mode，并仅在可信 `0700` 目录内规范化本次连接新建且类型、owner、链接数安全的 sidecar。
- SQLite 以真实数据库路径打开，不再使用或宣称 `/proc/self/fd` / `/dev/fd` alias 能保护 sidecar。安全边界不排除同 UID 进程；非 POSIX 保留隔离的旧兼容路径，且不声称 POSIX no-follow/mode 等价于平台 ACL。

## 0.1.3 — 2026-09-11

- 新增 `AsyncCredentialBackend` 协议与 `AsyncCallbackBackend`，复用同步 `CallbackBackend` 的用户名/密码字节上限和受信任 `Principal` 校验；非法输入不会调用宿主回调，非法返回值失败关闭。
- `SessionManager.purge_expired()` 成为公开 API，通过当前 manager 的已验证 instance 与 clock 委托给 store，不改变 issue/resolve/revoke 语义。
- 新增 `ui` optional dependency group，仅包含有界 `Jinja2`；`web` extra 继续包含 FastAPI/Starlette/Jinja2 完整栈，核心导入保持轻量。
- 基于跨版本兼容性测试，将 `web`/`dev` 的 Starlette 窗口扩展为 `starlette>=0.40,<2.0`；测试覆盖 Starlette 0.x、`FastAPI==0.133.1` + `Starlette==1.3.1`、`FastAPI==0.141.1` + `Starlette==1.6.0`。
- `dev` extra 为 Python 3.10 测试加入有界条件依赖 `tomli>=2.0,<3.0; python_version<"3.11"`；运行时核心依赖不包含 tomli。
- 文档补充异步宿主验证、标准库 HTTP + `LoginUI`、会话清理和兼容性门禁边界。

## 0.1.2 — 2026-09-11

- 将自有 ChatVoice 认证桥接提升为内建可选 `ChatVoiceAuth` / `ChatVoiceSessionStore`，核心包可直接导入，无需 ChatVoice 或 web 依赖。
- 保持既有账户/会话 schema、310000 次 PBKDF2、ISO expiry、旧 CSRF、token 摘要、动态回调、原子轮换与容量边界，不建表或迁移。
- 补齐合成旧 schema、并发容量、回滚、角色/命名空间隔离与三种 UI 接入模式回归；通用 FastAPIAuth / LoginUI 安全行为不变。
- 中英文文档增加固定/多账号、宿主回调、现成 ChatVoice 后端选择矩阵和薄接入示例。

## 0.1.1 — 2026-09-09

- 新增可复用身份、认证、会话、CSRF、回跳与 FastAPI headless adapter。
- 新增默认登录页、主题/布局选项、宿主模板覆盖和静态资源打包。
- 记录 ChatVoice 保留原前端接入的边界，为后续验收 patch 准备。

## 0.1.0 — 2026-09-09

- 发布初始模板，提供版本、帮助、完整与简明 CLI 树。
- 提供 ChatEnv 配置扩展入口及中英文接口文档。
- 使用 Tag 与 PyPI Trusted Publisher 自动发布。
- 本版本不包含登录、用户管理或鉴权业务。

## 0.0.1 — 2026-09-09

- 建立 ChatArch 标准 Python 包与 PyPI 占位版本。
- 提供版本、帮助、完整 CLI 树和简明 CLI 树。
- 保留无业务字段的 ChatEnv 配置扩展入口。
- 登录、用户管理和鉴权功能尚未实现。
