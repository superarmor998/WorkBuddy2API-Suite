# 架构设计（ARCHITECTURE）· 上游基座内原生集成

## 1. 一句话定位

以 `workbuddy2api-hub` 网关为基座，把门户功能模块**直接写进上游原生的 `dashboard.html` 页面结构和管理 API 里**，成为一个新项目——同一个进程、同一个 8788 端口、同一个紫色原生面板、同一次面板登录。

## 2. 组成关系

```
上游基座 workbuddy2api-hub（未改变启动链与进程模型）
  ├─ docker-entrypoint.sh → wb_upgrade.py → wb_proxy.py（默认 Python 引擎，监听 8788）
  ├─ GatewayServer((host, port), Handler)
  │     Handler = ModuleGatewayHandler（继承上游原生 Handler，只重写 7 个 do_* 方法）
  │       ├─ 路径 /module-assets/panel-ext.js 或 .css → 返回模块前端脚本与样式
  │       ├─ 路径 /api/admin/*                       → 模块后端分发（见第 4 节）
  │       └─ 其余所有路径（含 `/` 首页、`/v1/*`、`/settings`、`/accounts`、`/panel/*`、`/health`）
  │                                                   → super().do_*() 原封不动走基座原生逻辑
  │
  ├─ 模块后台初始化线程（模块进程内，后台 daemon 线程）
  │     等基座 /health 200 → 建模块独立 SQLite（portal-data/portal.db）→ 组装 Portal
  │     → 先创建 wbportal.api.Api（安装 BackupManager 门禁）→ bootstrap() + start_background()
  │     → 通过 GatewayClient 连基座回环（127.0.0.1:8788）同步用户 Key、模型目录、拉取用量
  │
  └─ 上游原版 frontend/dashboard.html（源码级加了 3 处引用，其余不动）
        ├─ 侧栏新增「用户与运营」分组（4 个原生 .next-nav-item 按钮）
        ├─ <link href="/module-assets/panel-ext.css">
        └─ <script src="/module-assets/panel-ext.js">
              在上游页面容器（.main-page 列表）内动态创建 4 个 section.main-page.mod-page
              包裹 nextGo / switchMainTab 接管 modUsers / modModels / modPlans / modOps 四个页签
```

## 3. 前端页签如何与上游 `dashboard.html` 原生协同

上游原生页签机制事实（从上游 `dashboard.html` 源码核实）：
- 原生导航按钮是 `.next-nav-item[data-next-tab]`，点击调用 `nextGo(tab)`；`nextGo` 内部调用 `switchMainTab(tab)` 与 `nextSyncChrome(tab)`。
- `switchMainTab` 只对一个**硬编码的 11 项 `tabs` 数组**切换 `.active`，并把 URL 参数设为 `?tab=<tab>`。
- 页头标题 `#nextPageTitle` / 描述 `#nextPageDesc` 由 `nextSyncChrome` 从内部 `NEXT_META` 对象读取。

因此 `panel-ext.js` 采用非侵入包裹（monkey-patch 全局函数，不改上游磁盘 JS）：
1. **包装 `window.nextGo` 和 `window.switchMainTab`**：命中 4 个模块 tab 时走 `modOpen(tab)`；命中任何上游原生 tab 时先隐藏 `.mod-page` 再调用原函数，上游行为零差异。
2. **`modOpen(tab)` 做四件事**：
   - 把所有 `.main-page` 移除 `active`，把目标 `section.mod-page` 设为 `active`（CSS 规则 `.main-page.active{display:block}` 直接生效）；
   - 按上游原生规则设置 `[data-next-tab]` 按钮的 `active` 与 `aria-current`；
   - 写 `#nextPageTitle` / `#nextPageDesc` 并同步 URL `?tab=mod...`（用 `history.replaceState`）；
   - 调用对应异步渲染函数填充容器 HTML，样式只用上游 `.card`、`.cards`、`table`、`.badge.ok/.off/.warn/.bad/.s`、`button` / `button.sec` / `button.mini` 类。
3. **守护轮询**：上游内部定时器偶尔调用 `nextSyncChrome('overview')` 把页头改回「总览」，`panel-ext.js` 每 1.5 秒只在模块页签处于激活态时校正一次页头与按钮高亮（只在文本/类不一致时写 DOM，不触发重排抖动）。
4. **书签直达**：支持打开 `/?tab=modUsers` 直接落到「用户管理」页签（面板解锁后自动切换一次）。

## 4. 后端桥接为何直接 Python 调用而不是 HTTP 转发

早期尝试过让模块起一个独立 `http.server` 或共享 socket 用浅实例 Handler，会出现长连接帧错位、`BackupManager` 门禁接管中途换连接等问题。当前设计直接从根上消除：

- 模块后端只暴露 `/api/admin/*` 前缀（基座不使用此前缀，天然无冲突）。
- 收到请求后：
  1. 调基座原生的 `self._panel_ok()` 校验 `X-Panel-Token`（基座自己维护的面板会话，不通过返回 401）；
  2. 一次性 `rfile.read(Content-Length)` 读完整请求体并 `json.loads`（socket 上不残留请求字节）；
  3. 在 `wbportal.api.ROUTES` 中匹配路径，**只放行 `auth == "admin"` 的路由**；
  4. 在进程内构造 `ctx`（`user` 为模块初始化创建的 admin 用户，`panel_authenticated=True` 内部标记），直接调用 `getattr(api_obj, handler_name)(ctx, **groups)`；
  5. 拿到 `(status, payload)` 后用 `_send_json` 通过 `self.wfile` 写一次标准 HTTP 响应。

没有任何二次 HTTP 转发参与模块接口，也没有共享 `wfile` 浅实例，响应字节由外层标准 `BaseHTTPRequestHandler` 一次写完，天然支持 keep-alive。

### 鉴权与权限口径

- 基座面板管理员已经通过了网关管理员密码登录（拿到 `X-Panel-Token`），在模块层被视为模块超级管理员（与上游原生面板「登录一次面板即可改网关配置」的安全模型一致）。
- 模块业务中原本要求邮箱二次验证码（`_step_up`）的管理员操作，在 `_step_up` 顶部检查 `ctx.get("panel_authenticated")`：该标记仅由 `bridge.py` 在 `_panel_ok()` 通过后设置，**HTTP 客户端无法通过请求头或 JSON body 注入**。

## 5. 业务数据闭环

## 5. 用户端页面集成与鉴权

- 用户端不独立部署、不跳外部页面：
  - 静态脚本 `/module-assets/user-ext.js` 随 `dashboard.html` 加载；
  - 未登录访问 `/` 时，在原生登录闸门 `#panelGate` 的卡片内追加「我是用户 · 邮箱登录 / 注册」按钮（保存原卡片子节点引用并隐藏，可一键无损还原）；
  - 用户在原卡片内完成邮箱注册（`register/start` → `register/verify`）或登录（`/api/auth/login` → `/api/auth/login/verify`，可信内网免 OTP 分支兼容处理）；
  - 拿到服务端签发的 `wb_portal_sid`（HttpOnly、SameSite=Lax）会话 Cookie 后，`user-ext.js` 隐藏 `#panelGate` 并在当前文档挂载 `position:fixed; z-index:590` 的紫皮用户工作台（使用上游 `--panel` / `--line` / `--accent` 变量和 `.card` / `.badge` 类），含总览、我的 Key、模型广场、用量明细、套餐与兑换、账户中心 6 个视图。书签 `/?user=1` 可直接进入。
- 桥接用户会话安全规则（与模块原生 `_dispatch_request` 对齐）：
  - 用户 `ctx["user"]` 只从 `wb_portal_sid` Cookie 调 `portal.session_user(token, ip)` 解析，绝不信任请求头里的用户 ID；
  - `auth=="user"` 路由要求已登录（401）；非 GET 且已登录的请求强制 `X-CSRF-Token` 与 `session["csrf"]` 做 `hmac.compare_digest` 比对（失败 403）；
  - 非 GET 强制 Origin 与 `security.public_origin` 一致（无 Origin 时回退校验 `Sec-Fetch-Site` 为同源/无跨站）；
  - 支付回调 `/api/payment/*/notify` 不对页面请求开放；登录/注册响应返回的 `Set-Cookie` 通过 `extra_headers` 原样写出给浏览器。

- **用户与 Key**：在「用户管理」页新建用户或重置密码，模块写入自己的 SQLite `portal.db`，同时调用基座 `/settings/save`（`deleted_api_key_ids` 始终为数组，upsert 不冲掉其它 Key）把用户的 `sk-wb-` Key 同步到基座 `api_keys`。用户直接用 `http://<基座地址>:8788/v1` + `sk-wb-` Key 调用基座原生推理。
- **模型目录**：模块「模型广场」从基座 `/v1/models`（服务 Key）与 `/agents/model-selection` 同步；管理员在集成页里改档位/上下架会写入门户模型表；「从基座重新同步」调用 `sync_models(force=True)` + `sync_quotas`。
- **用量归集**：模块 `usage.source="http"` 定期从基座 `/usage/recent` 拉取各 Key 调用记录累计积分；也可在「运营后台」页点「立即同步用量」触发即时拉取。
