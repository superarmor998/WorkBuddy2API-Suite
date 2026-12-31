# 架构设计（ARCHITECTURE）· 基座 + 模块

本项目的核心关系：**上游 WorkBuddy2API-Hub 网关是基座；用户的门户功能作为扩展模块挂载到基座上。**
不是门户包裹网关，不是两个项目分开部署，也不是 iframe 拼两个界面当主流程。

## 1. 基座保留什么（100% 上游形态）

| 基座要素 | 来源 | 本仓库位置 |
|---|---|---|
| 启动链 | 上游原生：容器内 `docker-entrypoint.sh` → `wb_upgrade.py` → `wb_proxy.py`（默认 Python 引擎） | 根目录 `docker-entrypoint.sh`、`backend/wb_upgrade.py`、`backend/wb_proxy.py` 均未改启动方式 |
| 本地启动脚本 | 上游原生 `start-wb-proxy.bat` / `start-wb-proxy.sh` / 一键启动脚本 | 根目录原文件名原样可用（自动加载模块挂钩） |
| 监听端口 | 基座网关自己的端口，默认 **8788** | 唯一监听 HTTP 端口，没有第二个服务端口 |
| 原生首页 | 上游原生 `frontend/dashboard.html`（`WorkBuddy gateway console`） | 磁盘文件未改；HTTP 响应里只追加一个右下角链接按钮 |
| 数据面 `/v1/*` | 基座原生 `ChatRoutes` / `ResponsesRoutes` / `MessagesRoutes` 等处理 | 模块**完全不拦截 `/v1`**，流量直达基座原生数据面 |
| uTLS 指纹桥与代理槽 | 上游原生 `wb-tls-bridge`、账号池与调度器 | 上游 Dockerfile 原样编译打包 |
| 账号与用量持久化 | 基座原生 `./accounts` 与 `./usage` | 与上游原版目录完全一致 |

## 2. 模块往基座上加什么（只做增量）

新增代码集中在 `modules/`：
- `modules/wbportal/`：用户门户模块包（用户注册登录、邮箱 OTP、TOTP、自助 `sk-wb-` Key、模型广场、用量、套餐与充值、兑换码、邀请、公告、运营后台等 36 个模块 + 前端 `web/`）。
- `modules/bridge.py`：模块挂载桥，只有约 400 行纯标准库代码。

`backend/wb_proxy.py` 末尾只有一个可选挂钩 `_install_optional_modules()`：
- 查找同级或上级目录下的 `modules/bridge.py`，不存在（纯上游代码）时直接返回；
- 若设 `WB_SUITE_SKIP_MODULES=1`，或在 Go 托管 worker 内（`WB_GO_PARENT=1` / `WB_RESIDENT_WORKER=1`），跳过挂载；
- 否则调用 `modules.bridge.install_handler(Handler)` 替换模块全局 `Handler`。

## 3. 同端口路由分配（挂在上游 `Handler` 子类上）

`modules/bridge.py` 的 `ModuleGatewayHandler` 继承基座原生 `wb_proxy.Handler`：

| 请求路径 | 路由去向 | 说明 |
|---|---|---|
| `/`、`/dashboard`、`/ui`（GET） | 基座原生 `do_GET` + 注入入口按钮 | 强制 `Accept-Encoding: identity` 拿到未压缩 HTML，在 `</body>` 前插入 `<a href="/portal">用户门户 / 运营模块 →</a>`，重写 `Content-Length`，以 `Connection: close` 返回 |
| `/panel/*`、`/settings*`、`/accounts*`、`/usage/*`、`/health`、`/realm`、`/v1/*` 等其它一切路径 | **基座原生 Handler（`super()`）** | 原样走基座鉴权与业务逻辑 |
| `/portal`、`/portal/` | 模块页面 `web/index.html` | 返回前把 `/app.css`、`/app.js`、`/gateway-admin.js`、`/favicon.svg` 引用改写到 `/portal-assets/` 前缀下 |
| `/portal-assets/*` | 模块静态文件 | 只允许模块 `wbportal/web` 目录内真实文件（realpath 防目录穿越） |
| `/api/*`（**排除** `/api/external*`） | **模块 API（`wbportal.api.Handler`）** | 上游网关自身只使用 `/api/external/keys` 和 `/api/external/call-records` 两个 `/api` 路径，显式留给基座 |

由此实现零路由冲突：
- 基座健康检查是 `/health`，模块健康检查是 `/api/health`；
- 基座用量接口是 `/usage/recent`，模块用量接口是 `/api/usage`；
- 基座推理入口是 `/v1/*`，模块页面和 JSON API 在 `/portal` 与 `/api/*`。

## 4. 模块如何复用基座 HTTP socket

- `ModuleGatewayHandler` 本身就是 `GatewayServer` 正常实例化的连接处理器（完整的 `__init__` 和 `handle_one_request`），所以网关分支调用 `super().do_*()` 与上游完全一致。
- 进入模块 API 分支时，创建一个 `wbportal.api.Handler` 子类的浅实例 `ph`（不重新执行 `BaseHTTPRequestHandler.__init__`），共享当前连接的 `rfile` / `wfile` / `headers` / `client_address` 等属性。
- **两条必须遵守的隔离规则**（都是实测踩坑后写死的）：
  1. `ph.__dict__.pop("_headers_buffer", None)`：绝不能把外层连接残留的响应头缓冲带给模块 `_send`，否则并发下会把两份响应头拼进同一帧。
  2. `POST/PUT/PATCH/DELETE` 响应后强制 `close_connection = True`：门户接口提前返回时若未消费完 body，关连接可杜绝残留字节污染下一轮 keep-alive 解析（GET 已验证 Content-Length 帧严格对齐）。

## 5. 模块初始化与 Key / 用量闭环

模块后台初始化线程（`name=wb-module-bootstrap`）：
1. 探测基座 `/health`（每请求记录的真实绑定端口 `_BOUND_PORT`），直到基座 200（最多等 90s）。
2. 生成模块 `portal.config.json`（落在模块数据目录 `portal-data/` 或容器 `/app/modules-data`，0600，**不含明文密码**），组装 `Store` / `Mailer` / `GatewayClient` / `Portal`。
3. **先创建 `wbportal.api.Api`**（其内部 `BackupManager` 会安装 `Store` 备份门禁），**再执行 `portal.bootstrap()` 和 `portal.start_background()`**。
   - 顺序反了会导致 `_loop` 已打开的 SQLite 连接在备份门禁生效时按代次失效被关闭，事务提交报 `Cannot operate on a closed database`（本地与 CI 冒烟均已加入防回归断言）。

运行期协作：
- **Key 下发**：模块为用户生成 `sk-wb-` Key，通过 `GatewayClient` 调基座回环 `http://127.0.0.1:<基座端口>/settings/save`（带 `deleted_api_key_ids: []` upsert）写进基座 `api_keys`。
- **模型调用**：用户拿这把 Key 直接请求 `http://<host>:<基座端口>/v1/*`——**基座原生数据面直接鉴权、限并发、执行推理**，不经过模块代理，没有额外一跳性能损耗。
- **用量回流**：模块配置 `usage.source="http"`，后台按 `usage.poll_seconds`（默认 60s）通过基座 `/usage/recent`（带服务 Key + 面板令牌双认证）拉取各用户 Key 的调用记录入账。因此门户「用量洞察 / 总览」按近一分钟批量更新，而基座原生「用量」页是实时的。
- **模型目录**：模块 `sync_models` 从基座 `/v1/models`（服务 Key）结合 `/agents/model-selection` 同步，可在模块「模型管理」中配置档位与上下架。

## 6. 面板口令说明

基座拥有网关面板口令（存于 `accounts/settings.json`）。模块 `GatewayClient` 需要面板口令登录基座 `/panel/login` 以调用 `/settings` 等接口：
- 基座默认面板口令是上游的 `admin`，模块默认使用 `admin` 连接，开箱即用；
- 若你在基座原生面板里修改了面板口令，同步在 `.env`（或本地启动环境）把 `WB_PANEL_PASSWORD` 设为相同值并重启容器即可。
