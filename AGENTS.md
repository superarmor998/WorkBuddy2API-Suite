# AGENTS.md · 维护指南（基座内原生集成）

本项目以 **上游 `workbuddy2api-hub` 为唯一基座**，用户的门户业务模块**直接集成在上游原生 `frontend/dashboard.html` 的侧栏页签与内容容器里**。

## 架构红线（违者就是在退回旧错误路线）

1. **不允许再出现跳转页或第二套 UI**：
   - 不得新增 `/portal` 之类独立 SPA 页面；不得注入浮动跳转按钮；不得使用 iframe 嵌模块页面。
   - `modules/wbportal/` 只保留 Python 业务模块，**没有也不恢复 `web/` 前端目录**（管理端在 `modules/static/panel-ext.js`，用户端在 `modules/static/user-ext.js`）。
   - 用户端与管理员登录严格分开：`/` 只显示上游面板密码登录（不含 user-ext.js、不含用户入口按钮）；用户端独立在 `/user` 路径，由 `bridge.py` 返回 `modules/static/user.html` 并加载 `user-ext.js`（里面严禁出现面板密码框 `panelPwdInput`）。旧书签 `/?user=1` 302 到 `/user`。
2. **页签必须挂在原生面板里**：
   - 新页签写在 `frontend/dashboard.html` 的 `#nextNav` 中（`id="modNavGroup"`，`.next-nav-item` + `data-next-tab` + `nextGo('...')`），页面内容是 `.main-page` 容器，由 `modules/static/panel-ext.js` 渲染。
   - `panel-ext.js` 包裹了 `window.nextGo` 与 `window.switchMainTab`：切到上游原生 tab 时必须 `hideModPages()` 并调用原函数，保证上游原有 11 个页签行为 100% 不变。
3. **单基座端口与启动方式**：
   - 容器入口永远是上游原版 `docker-entrypoint.sh`（`wb_upgrade.py`），端口默认 8788，无额外服务端口。
   - 数据面 `/v1/*`、基座 `/settings`、`/accounts`、`/panel/*` 等全部 `super().do_*()` 交基座原生处理。
4. **后端路由分发安全约束（`modules/bridge.py`）**：
   - 模块接管 `/module-assets/*`、`/api/admin/*` 以及精确命中 `wbportal.api.ROUTES` 的非 admin 模块路由（必须排除 `/api/external*` 和支付回调 `*/notify` 路径，其余路径一律交回基座 `super()`）。
   - `/api/admin/*` 必须先通过基座 `handler._panel_ok()`（原生 `X-Panel-Token`）校验，且只执行 `ROUTES` 中 `auth == "admin"` 的接口。
   - 用户路由必须用模块自己的 `wb_portal_sid` HttpOnly Cookie 解析 `ctx["user"]`；`auth=="user"` 无会话返回 401；非 GET 且已登录时必须校验 `X-CSRF-Token`（与 session csrf `hmac.compare_digest`）和 `Origin`/`Sec-Fetch-Site`；`Set-Cookie` 头必须原样透传给客户端。
   - 直接 Python 调用 `getattr(api_obj, handler_name)(ctx, **groups)` 返回字典，用 `_send_json` 一次性写响应；**不要退回浅实例 HTTP Handler 拷贝 `wfile`/`_headers_buffer` 的做法**。
   - `ctx["panel_authenticated"] = True` 只允许在 `_panel_ok()` 通过后在服务端构造（对应 `api.py` `_step_up` 的内部短路），严禁从请求体读取或信任客户端同名参数。
5. **初始化顺序铁律**：模块后台必须先创建 `Api`（安装 BackupManager 的 Store 连接门禁），再执行 `portal.bootstrap()` 和 `portal.start_background()`。

## 验证命令

```bash
python -m unittest modules.tests.test_bridge -v
python -X utf8 modules/tests/smoke_module_mount.py
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
docker compose build && docker compose up -d
```

## 不入库内容

`.env`、`accounts/`、`usage/`、`portal-data/` 均在 `.gitignore` 内，禁止提交账号凭证、数据库或密钥文件。

## 自研打包边界

- Releases 程序包必须由本项目自研脚本 `packaging/` 生成（`builder.py` / `prepare_python_runtime.py` / `launcher/`），**不得改回调用上游 `release/release_tools.py` 或 `release/windows_clean.py`**。
- 上游 `release/` 目录保持纯原版不改动；打包完整性检查统一走 `packaging/check_sources.py`（动态扫描，不维护 `portable.txt`）。
