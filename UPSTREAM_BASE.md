# 基线与本地集成改动清单（UPSTREAM_BASE）

本项目以 **上游 `workbuddy2api-hub` 为唯一基座**，把门户的功能模块**直接集成进上游原生的 `dashboard.html` 面板与后端路由里**，形成一个新的统一项目。

**不做的事情（已在代码中彻底移除）**：不再有 `/portal` 跳转页、不再有右下角浮动跳转按钮、不再有第二套绿色 SPA、不再有 iframe 或二次登录。

## 1. 基线与模块来源

| 部分 | 仓库 | 基线 commit / 状态 | 许可证 |
|---|---|---|---|
| 基座 | https://github.com/niyouqianma/workbuddy2api-hub | `680b7031442a3c7b1e5cca764486390d1fd4bf1a`（release v2.9.7；上游 README 注明为 `ardeyouxipianyi/workbuddy2api-hub` 原作者继续维护版本） | MIT（原文 `docs/upstream/LICENSE-gateway`） |
| 功能模块（业务逻辑来源） | https://github.com/superarmor998/Workbuddy2API-Hub-Portal | v0.1.0 业务模块（`wbportal` 包的业务层与存储/支付/权限模型） | MIT |

## 2. 集成后用户体验与接口形态

- 打开站点 `/`：进入上游原生紫色 `WorkBuddy gateway console` 登录并进入原生控制台。
- 在原生左侧导航「核心运行 / 能力与任务」之间，新增「**用户与运营**」原生分组（`id="modNavGroup"`），含 4 个与上游同风格的 `.next-nav-item` 页签：
  - `用户管理`（`modUsers`）— 门户用户列表、新建用户并自动签发 Key 写入基座、套餐切换、启用/停用、重置密码。
  - `模型广场`（`modModels`）— 基座同步模型列表、档位切换、开放/隐藏、从基座重新同步。
  - `套餐与兑换`（`modPlans`）— 套餐额度/并发配置、积分兑换码生成与启停。
  - `运营后台`（`modOps`）— 运营统计、基座网关连接状态、立即同步用量、公告发布与上下线、审计日志。
- 点击页签调用上游原生 `nextGo('modUsers')`，URL 仅变为 `/?tab=modUsers`（同一页面内切换 `.main-page` 容器），无跳转、无新窗口、无二次登录。
- 模块页数据请求携带基座原生的 `X-Panel-Token`，后端通过基座 `_panel_ok()` 校验后直接在本进程 Python 中调用 `wbportal.api.Api` 的路由方法返回 JSON。

## 3. 基座文件的本地改动明细（最小且明确）

### 3.1 `frontend/dashboard.html`（源文件直接集成）
1. `<head>` 末尾加入 `<link rel="stylesheet" href="/module-assets/panel-ext.css">`，侧栏底栏 `.next-sidebar-foot` 在「关闭网关」上方新增 `id="modPanelLogoutBtn"` 的「退出登录」按钮（调用 `modPanelLogout`）。
2. 左侧 `#nextNav` 导航树中插入 `<div class="next-nav-group" id="modNavGroup">`（4 个 `.next-nav-item` 按钮，`data-next-tab="modUsers|modModels|modPlans|modOps"`，`onclick="nextGo(...)"`，内联 SVG 与上游一致）。
3. `</body>` 前加入 `<script src="/module-assets/panel-ext.js"></script>`。
- 上游原始 `NEXT_META`、页面容器与逻辑未改；上游所有原有页签仍走原生代码。

### 3.2 `backend/wb_proxy.py`（一处可选挂钩）
- 在 `_GATEWAY_MODULE_READY = True` 之后、`if __name__ == "__main__":` 之前加入 `_install_optional_modules()` 及其调用：
  - 仅当找到 `modules/bridge.py` 且未设 `WB_SUITE_SKIP_MODULES=1`、非 Go 托管 worker（`WB_GO_PARENT`/`WB_RESIDENT_WORKER`）时，替换模块全局 `Handler = install_handler(Handler)`。

### 3.3 `backend/wb_management_settings.py` 与 `backend/wb_management_http.py`
- `wb_management_settings.py`：`account_pool` 映射到上游 `pool_separation_enabled`（供模块渠道接口读写）。
- `wb_management_http.py`：`_get_accounts` 支持纯面板令牌 `self._panel_ok() or self._authorized()`，响应补顶层 `realm` 与 `models`（供模块模型来源同步）。

### 3.4 `Dockerfile` 与 `docker-compose.yml`
- `Dockerfile`：上游原版（Go `wb-gateway` 与 `wb-tls-bridge` 构建阶段、`python:3.11-alpine`、`PyYAML`、上游 `docker-entrypoint.sh`）仅加 `COPY modules/ /app/modules/` 一行，及 Go 构建参数 `GOPROXY` / 旧版 builder 兼容处理。
- `docker-entrypoint.sh`：**未改动**。
- `docker-compose.yml`：上游原版单服务 `wb-proxy`（默认端口 8788），加 `build` 与模块独立数据卷 `./portal-data:/app/modules-data` 及 `WB_MODULE_*` 环境变量；根目录上游原版 `.bat/.sh` 启动脚本均原样可用。

## 4. 新增目录与文件（本项目所有集成层与模块）

- `modules/bridge.py`：
  - `install_handler(base_handler_cls)` 返回 `ModuleGatewayHandler`（继承基座 `Handler`），只接管 `/module-assets/*` 与 `/api/admin/*`，其余路径全部 `super().do_*()` 交给基座。
  - `_dispatch_admin_api` 先 `handler._panel_ok()` 校验基座面板令牌；通过后在 Python 内调用 `wbportal.api.ROUTES` 匹配的路由方法 `handler(ctx, **groups)`（只放行 `auth == "admin"` 的接口），直接序列化结果字典返回。请求体一次性读完，不使用浅实例 HTTP Handler。
  - 后台初始化：等待基座 `/health` 200 → 组装模块 `Store/Mailer/GatewayClient/Portal` → **先创建 `Api`（装 BackupManager 门禁）** → `portal.bootstrap()` → `portal.start_background()`。
  - 模块配置：`gateway.base_url` 指向基座回环 `http://127.0.0.1:<端口>`，`usage.source="http"`（从基座 `/usage/recent` 归集用量），`models.new_models_visible=True`。
- `modules/static/panel-ext.js`、`panel-ext.css`：4 个原生页签的渲染与事件逻辑。包裹 `window.nextGo` 与 `window.switchMainTab` 以处理 `mod*` 页签；非 `mod*` 页签一律还原显示上游原生页面。
- `modules/wbportal/`：用户模块业务包（不含独立前端 `web/` 目录，已删除）。
  - `api.py` 本地集成点：
    - `_step_up` 顶部识别服务端内部标记 `ctx.get("panel_authenticated")`（仅桥接在 `_panel_ok()` 通过后注入，HTTP 请求无法伪造），与上游原生面板凭据口径一致。
    - 新增 `@route("POST", r"/api/admin/users/create", auth="admin")`（校验邮箱与密码强度，创建用户并尽力自动下发 `sk-wb-` Key 到基座）。
    - 支付 303 回跳地址保留指向 `/`（模块页签在 `/` 内，回跳回基座首页由前端按 hash 处理）。
  - 其他模块内兼容补丁（沿用）：`gateway.py`（`account_pool`/`poolScope`/`unified_models_enabled`/回环绕过系统代理）、`service.py` `_sync_models` 非空勾选过滤、`config.py`/`gateway_admin.py` `raccoon` 支持。

## 5. 用户端补充集成

- `modules/static/user-ext.js`：原生登录闸门 `#panelGate` 卡片内的用户登录/注册切换与同页用户工作台（总览、我的 Key、模型广场、用量明细、套餐与兑换、账户中心），书签支持 `/?user=1`。
- `modules/bridge.py` 用户会话分发：除 `/api/admin/*`（基座 `X-Panel-Token` + `_panel_ok()`）外，对精确命中 `wbportal.api.ROUTES` 的非 admin 路由（排除 `/api/external*` 和 `*/notify` 支付回调）用模块自己的 `wb_portal_sid` Cookie 会话处理，强制非 GET 的 CSRF（`X-CSRF-Token`）与 Origin 校验并透传 `Set-Cookie`。其余路径全部回落基座 `super()`。


## 6. 用户与管理登录页分离（最新口径）

- `frontend/dashboard.html` **不再引用** `user-ext.js`，`/` 恢复为纯管理员面板密码闸门（仅保留管理页签与底栏退出按钮）。
- 用户端独立挂载在基座端口的路径 `/user`（`/user/`）：由 `modules/bridge.py` 的 `_serve_user_page` 直接返回 `modules/static/user.html`，配 CSP（`script-src 'self' 'unsafe-inline'` 兼容上游风格内联按钮事件）。
- `modules/static/user-ext.js` 只在 `/user` 页面加载，与上游 `#panelGate` 完全无耦合；用户页内没有面板密码框。
