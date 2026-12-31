# 融合基线与本地补丁清单（UPSTREAM_BASE）

本仓库由两个开源项目融合为**单进程、单端口**的一体化产品。本文件记录精确基线与所有本地改动，供后续追踪上游使用。

## 1. 基线版本

| 来源 | 仓库 | 基线 commit / 状态 | 许可证 |
|---|---|---|---|
| 网关（数据面 + 原生面板） | https://github.com/niyouqianma/workbuddy2api-hub | `680b7031442a3c7b1e5cca764486390d1fd4bf1a`（release v2.9.7，上游 README 注明为 `ardeyouxipianyi/workbuddy2api-hub` 原作者继续维护版本） | MIT（原文 `docs/upstream/LICENSE-gateway`） |
| 门户（控制面 + 用户前台） | https://github.com/superarmor998/Workbuddy2API-Hub-Portal | v0.1.0 源码状态（融合前 commit `47fa87c` 工作树） | MIT（Copyright (c) 2026 superarmor998） |

## 2. 目录映射与单进程原则

| 内容 | 位置 | 说明 |
|---|---|---|
| 网关 Python 后端 | `backend/` | 上游原目录 + 新增 `wb_embedded.py`（同进程运行时加载器，不开 socket）与 `wb_management_*.py` 集成补丁 |
| 网关原生前端 | `frontend/dashboard.html`、`frontend/web/` | 上游原文件，未改动 |
| 网关 Go 源码 | `gateway/` | 保留在仓库中供上游同步参考；单进程一体化运行使用进程内 Python 引擎，**不在一体化镜像内编译 Go 二进制，也不启动独立 Go 网关进程** |
| 门户包与前端 | `portal/wbportal/`、`portal/run.py` | `wbportal` 包 36 个模块 + 原生 JS 前端；根目录唯一入口为 `run.py`（门户 `portal/run.py` 保留作源码参考，非主入口） |
| 单进程融合层 | `suite/` | `config.py`（单端口统一配置）、`bootstrap.py`（密钥与门户配置装配）、`app.py`（唯一 HTTP 服务与路由分发）、`healthcheck.py` |
| 唯一构建与编排 | `Dockerfile`、`docker-compose.yml` | **仓库根目录只有这两个部署文件**，只有单阶段 Python 镜像、只有一个服务、只映射一个端口 8090；无 split/双容器编排 |
| 上游文档与原始配置归档 | `docs/upstream/` | 原 README、AGENTS、LICENSE、原始 CI 工作流、原 `docker-compose.yml`（存于 `docs/upstream/deploy/docker-compose.yml`） |

## 3. 网关侧改动（`backend/`）

### 3.1 新增 `wb_embedded.py`
- `EmbeddedGatewayRuntime`：在当前 Python 进程内设置 `sys.path` 与 `WB_GATEWAY_ENGINE=python`，
  调用 `wb_proxy._parse_cli_args()`（传入 `--host 127.0.0.1`、`--accounts-dir`、`--usage-dir`、`--panel-password`）、
  `wb_proxy._apply_cli_overrides(args)` 与 `wb_proxy._bootstrap_runtime(args)`，然后执行 `wb_workers.configure(...)`。
- **不调用** `_serve_forever` / `_serve_forever_python` / `wb_gateway_manager.Manager`，因此不创建独立 HTTP 端口、不启动网关子进程。
- `stop()` 依次停 `DEVICE_TOKEN_FEEDER`、`_stop_wizard_writers()`（调度器与刷新任务）、`wb_workers.stop()`、
  `wb_gateway_supervisor._close_storage(wb)`，保证主进程退出码 0 干净退出。

### 3.2 `wb_management_settings.py`
- `panel_options(app)` 返回新增 `account_pool`（镜像 `wb_settings.pool_separation_enabled`）。
- `apply_options` 中 `pool_separation_enabled` 分支同步回写 `reply["account_pool"]`，新增 `account_pool` 入参分支
  （布尔或带 `enabled`/`pool_separation_enabled` 的对象），落盘到同一开关。

### 3.3 `wb_management_http.py`
- `_get_accounts` 鉴权改为 `self._panel_ok() or self._authorized()`（支持纯面板令牌，原代码 `_authorized()` 把纯面板令牌请求 401）。
- 响应新增 `realm` 与 `models`（由新增 `_account_catalog_models` 从 `wb_http_models._all_models_payload` 提取并按 realm 去重）。

## 4. 门户侧改动（`portal/wbportal/`）

### 4.1 `gateway.py`
- `account_pool` 读回兼容 `pool_separation_enabled` 且不把布尔 `False` 转 `{}`。
- 账号 `scope` 兼容 `poolScope`。
- `unified_models` 读回 key 小写归一比较；`save_unified_models` 同步写 `unified_models_enabled: True` 并校验开关开启。
- `gateway.realm` 支持 `raccoon`（同步 `config.py` 与 `gateway_admin.py` 白名单）。
- `_bypass_system_proxy(url)`：回环/私网地址在 `_raw` 的 opener 中显式 `urllib.request.ProxyHandler({})`，防止本机回环请求被系统代理截走。
- `_raw` 在环境变量 `WB_SUITE_HOP_TOKEN` 非空时自动附加 `X-Suite-Internal-Hop: <token>` 请求头，供统一端口分发识别内部管理请求。

### 4.2 `proxy.py`
- 导入 `os`；在 `forward_headers = _forward_request_headers(...)` 后注入 `X-Suite-Internal-Hop: <WB_SUITE_HOP_TOKEN>`，
  标记这是门户自计量代理的内部回源（防止同端口 `/v1` 请求再次被路由回代理造成递归）。
- `_forward_request_headers` 原有的请求头白名单保证客户端自带的 `X-Suite-Internal-Hop` 不被透传。

### 4.3 `service.py`
- `_sync_models` 只在 `selected_set` 非空时再与网关勾选交集（网关未保存勾选时不再把目录过滤成 0 个）。

### 4.4 `config.py` 与 `__init__.py`、版本文件
- 默认站点名 `WorkBuddy2API-Suite`、默认发件名 `WorkBuddy2API-Suite`。
- 版本统一为 `1.0.0`（根 `VERSION`、`portal/VERSION`、`portal/wbportal/__init__.py`、`suite/__init__.py`）。

### 4.5 `web/app.js`、`web/app.css` 与新增 `gw_bridge.py`
- `ADMIN_NAV` 的 `gw-console` 下建 4 个原生页面：`overview`（网关概览）、`accounts`（模型账号池）、
  `selection`（模型勾选与同步）、`settings`（网关参数）。全部由原生 DOM 渲染，不使用 iframe 嵌入上游紫皮面板。
- 新增 `portal/wbportal/gw_bridge.py` 并在 `api.py` 注册 `/api/admin/gateway/overview|accounts|realm|accounts/action|model-selection|settings`
  （GET/POST，`auth="admin"`，CSRF 由门户统一拦截，操作写审计日志）。网关 `X-Panel-Token` 只在后端使用。
- `save_model_selection` 先 `POST /agents/model-selection` 写网关勾选，再立即调用 `portal.sync_models(force=True)`，
  把网关勾选结果同步进门户模型管理与模型广场。
- 设置页复选框行样式使用 `app.css` 中的 `.gw-setting-row`（遵守 CSP `style-src 'self'`）。

## 5. 关键运行决策

- **Python 引擎内嵌**：网关原生调度、代理池与上游转发代码全部进程内运行。对外出站 TLS 指纹由网关 `auto` 模式在缺少
  uTLS 桥二进制时自动回退到 Python/OpenSSL（网关日志 `outbound_tls.last_route=python`，功能可用）。
- **容器内不启用自更新**：一体化镜像升级统一通过重新 `docker build` / 拉代码重建完成。
- **宿主机持久化目录 `./runtime`** 映射容器 `/data`，不覆盖上游仓库自带的 `./data/`（内有三份 `README.txt`）。
