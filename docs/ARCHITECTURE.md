# 架构设计（ARCHITECTURE）· 单进程一体化

本项目的核心原则：**一套代码、一个进程、一个监听端口、一套 Web 界面**。
不是用 supervisor 管两个服务，也不是网关和门户分容器部署。

## 1. 运行时拓扑

```
唯一进程：python run.py（容器 PID 1）
  │
  ├─ EmbeddedGatewayRuntime（backend/wb_embedded.py）
  │    在进程内调用 wb_proxy._apply_cli_overrides + _bootstrap_runtime：
  │    初始化账号池、调度器、价格刷新、凭证刷新、设置、uTLS/Python TLS 配置、账本索引等。
  │    ★ 不绑定任何 HTTP socket、不起任何子服务进程。
  │
  ├─ 内嵌网关处理类：wb_proxy.Handler（网关原生面板 + 管理 API + 原生路由）
  │
  ├─ 门户对象（wbportal.service.Portal + Store + Mailer + GatewayClient）
  │    门户监听前先调 portal.bootstrap() 之前把 HTTP 服务拉起来，bootstrap 一次就连通内嵌网关。
  │
  └─ UnifiedHTTPServer（ThreadingHTTPServer，唯一监听 socket，默认 0.0.0.0:8090）
       └─ UnifiedHandler（同时继承门户 Handler 并实现网关分发）
            按请求路径与认证头分发给门户或网关的原生 Handler 方法
```

进程内通过 `backend/wb_*.py` 与 `portal/wbportal/` 共存的包名空间工作（`wb_*` 与 `wbportal` 无前缀冲突），
`portal/` 与 `backend/` 都加入 `sys.path` 供请求线程延迟 import。

## 2. 单端口路由分发规则（`suite/app.py`）

一个端口上哪些请求归门户、哪些归网关，规则固定且可审计：

| 请求特征 | 交给谁 | 说明 |
|---|---|---|
| `/`、`/index.html`、`/app.js`、`/app.css`、`/gateway-admin.js`、`/favicon.svg`、`/assets/*` | 门户 | 门户 SPA 与静态资源 |
| `/api/*`（不含 `/api/external`） | 门户 | 门户所有 JSON API（含 `/api/health`） |
| `/v1/*` 且请求头**不带** `X-Panel-Token` 且**不带**有效内部跳转头 | 门户自计量代理 | 外部用户用 `sk-wb-` Key 调模型，统一走门户限流与记账 |
| `/api/external*`、`/dashboard`、`/panel/*`、`/settings*`、`/accounts*`、`/usage/*`、`/health`、`/realm`、`/web/*` 等其它一切路径 | 网关 `wb_proxy.Handler` | 网关原生面板与管理路由 |
| `/v1/*` 带有效内部跳转头（`X-Suite-Internal-Hop`） | 网关 `wb_proxy.Handler` | 门户自计量代理的回源请求，防止同端口递归 |
| `/v1/*` 带 `X-Panel-Token`（且不带内部跳转头） | 网关 `wb_proxy.Handler` | 网关原生面板（`/dashboard`）自己拉模型目录用面板令牌鉴权 |

### 为什么不会被伪造跳转头绕过门户计量

- `X-Suite-Internal-Hop` 的值是 `prepare_runtime` 每次启动随机生成的 `secrets.token_urlsafe(32)`，
  **只写入本进程环境变量 `WB_SUITE_HOP_TOKEN`，绝不写入磁盘上的 `portal.config.json`**。
- `proxy.py` 的 `_forward_request_headers` 用白名单复制客户端请求头（不含 `X-Suite-Internal-Hop`），
  外部客户端自带的伪造跳转头在回源前就被丢掉；内部回源时再注入真实令牌。
- 因此外部用户直接打 `8090/v1/chat/completions` 只能走门户代理；只有门户自己发起的回源才直达网关。

## 3. Handler 浅实例复用（同 socket 安全调用两套 Handler）

网关 `Handler` 是完整的 `BaseHTTPRequestHandler` 子类，它依赖：
- `self.rfile` / `self.wfile` / `self.headers` / `self.command` / `self.path` / `self.client_address`（本请求已有的连接状态）
- `self.server.server_address`（标准 HTTP 服务器属性）
- `self.__dict__` 中的连接级状态

`UnifiedHandler._dispatch_to_gateway` 不执行 `BaseHTTPRequestHandler.__init__`（避免二次读请求行/循环 `handle`），而是：

1. `inst = wb_proxy.Handler.__new__(wb_proxy.Handler)`，把外层 `self.__dict__` 复制给 `inst`（共享同一条 socket 的 `rfile`/`wfile`）。
2. 按上游 `handle_one_request` 的约定显式重置网关每请求字段：
   `key_entry=None`、`_hybrid_verified=False`、`_json_etag=None`、`_json_extra_headers=None`、`_body_consumed=False`。
   保证 HTTP/1.1 keep-alive 复用连接时，上一请求的登录身份绝不会串到下一请求。
3. 调用 `inst.do_<method>()`（`HEAD` 请求用内存缓冲捕获响应并只回写响应头）。
4. 结束后把 `inst.close_connection` 写回外层 `self.close_connection` 并 flush `wfile`，让外层标准 `http.server` 循环正确决定是否保持连接。

## 4. 内嵌网关与门户的无环回环依赖

门户的 `gateway.base_url` 在自动生成的 `portal.config.json` 里写为 `http://127.0.0.1:<本进程端口>`：
- 门户 `GatewayClient` 调 `/panel/login`、`/settings`、`/accounts` → 走 127.0.0.1 本机 TCP → 被 `UnifiedHandler` 交给网关 `Handler`。
- 门户 `GatewayClient.models()` 调 `/v1/models` 时同时带 `X-Suite-Internal-Hop` → 直达网关 Handler，不会落入门户自计量代理。
- 外部用户的 `/v1` 请求进门户代理后，`proxy.py` 用 `http.client.HTTPConnection` 连 `127.0.0.1:<本进程端口>` 并注入跳转头 → 网关 `Handler` 执行推理。因为 `UnifiedHTTPServer` 是多线程服务器（`daemon_threads=True`），调用线程与处理线程不同，不会自死锁。

## 5. 启动顺序与优雅停机

启动顺序：
1. `prepare_runtime`：建目录、持久化面板口令/TOTP 密钥、校验管理员密码强度、生成 `portal.config.json`（不含秘密）。
2. `EmbeddedGatewayRuntime.start()`：在进程内初始化网关运行时（后台调度线程启动，不开端口）。
3. 构建 `Portal` / `Api` / `UnifiedHTTPServer`，后台线程执行 `httpd.serve_forever()`，此时唯一端口开始接受连接。
4. 门户 `portal.bootstrap()` 连接 `http://127.0.0.1:<port>` 的内嵌网关（自动创建设备服务 Key、同步配额与模型）。
5. 设置 `httpd.bootstrap_done = True`（此前 `/api/*` 返回 503 `bootstrapping` 防止半初始化访问），启动门户后台同步。

停机（SIGTERM / SIGINT / Windows SIGBREAK）：
1. `portal.stop_background()` 停门户同步线程；
2. `httpd.shutdown()` + `server_close()` 关唯一监听 socket；
3. `store.close()` 关门户 SQLite；
4. `EmbeddedGatewayRuntime.stop()` 依次停设备令牌供给、上游调度/刷新任务（`_stop_wizard_writers`）、工作线程池（`wb_workers.stop`）与网关存储。
主线程退出码为 0，进程内没有任何残留非守护线程阻止退出（已在端到端测试中验证）。
