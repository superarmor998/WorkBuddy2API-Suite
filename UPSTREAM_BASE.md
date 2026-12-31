# 基线与本地改动清单（UPSTREAM_BASE）

本项目采用 **WorkBuddy2API-Hub 为基座 + 用户门户模块挂载** 的架构。本文件记录精确基线与本地改动，供追踪上游与审计使用。

## 1. 基线版本

| 部分 | 仓库 | 基线 commit / 状态 | 许可证 |
|---|---|---|---|
| **基座：网关** | https://github.com/niyouqianma/workbuddy2api-hub | `680b7031442a3c7b1e5cca764486390d1fd4bf1a`（release v2.9.7；上游 README 注明为 `ardeyouxipianyi/workbuddy2api-hub` 原作者继续维护版本） | MIT（原文 `docs/upstream/LICENSE-gateway`） |
| **添加模块：门户** | https://github.com/superarmor998/Workbuddy2API-Hub-Portal | v0.1.0 源码（融合前 commit `47fa87c` 工作树） | MIT（Copyright (c) 2026 superarmor998） |

## 2. 基座保留项（与上游原版一致）

- 启动入口：容器内 `docker-entrypoint.sh`（未改动，调用上游 `wb_upgrade.py --lan`），本地根目录 `start-wb-proxy*.bat` / `start-wb-proxy*.sh` 等上游脚本原样放回根目录可用。
- 原生首页：`/` 输出上游 `frontend/dashboard.html`（磁盘文件未改）。
- 原生数据面 `/v1/*`、原生管理路由 `/panel/*`、`/settings*`、`/accounts*`、`/usage/*`、`/health` 均直接由基座 Handler 处理。
- 原生 `accounts/` 与 `usage/` 数据目录结构保持上游一致。
- Go `wb-gateway` 与 `wb-tls-bridge` 由上游 Dockerfile 原有构建阶段编译并打包进镜像。

## 3. 基座文件的本地改动（仅 4 处，最小化）

1. **`Dockerfile`**（基于上游原版）：
   - 在运行阶段加一行 `COPY modules/ /app/modules/`；
   - 在两个 Go 构建阶段加 `ARG/ENV GOPROXY` 支持国内构建加速，并把第二阶段 `FROM --platform=$BUILDPLATFORM` 改为普通 `FROM golang:1.24-alpine`、`TARGETOS=linux` 默认值，兼容无 buildx 的旧版 Docker builder。
2. **`docker-compose.yml`**（基于上游原版）：
   - 仍为单个 `wb-proxy` 服务（默认端口 8788，上游入口命令），加 `build` 构建配置；
   - 挂载保持上游 `./accounts`、`./usage`，新增模块独立数据目录 `./portal-data:/app/modules-data`；
   - 环境变量加 `WB_PANEL_PASSWORD` 和 `WB_MODULE_*` 模块参数。
3. **`backend/wb_proxy.py`**：在 `_GATEWAY_MODULE_READY = True` 之后加入 `_install_optional_modules()` 函数及调用（约 25 行）。仅在找到 `modules/bridge.py` 且未设 `WB_SUITE_SKIP_MODULES=1`、非 Go 托管 worker 时替换全局 `Handler`。
4. **两个网关管理接口对齐补丁（沿用，供模块渠道/模型同步更顺畅）**：
   - `backend/wb_management_settings.py`：`account_pool` 读写映射到 `pool_separation_enabled`；
   - `backend/wb_management_http.py`：`_get_accounts` 接受纯面板令牌（`self._panel_ok() or self._authorized()`）并返回顶层 `realm`、`models`。

## 4. 新增目录 `modules/`（用户功能模块）

- `modules/wbportal/`：用户的门户模块包（含 `web/` 前端、`gw_bridge.py`）。
  - 包内兼容补丁：`gateway.py`（`account_pool` / `poolScope` / `unified_models_enabled` / `raccoon` / 回环与私网地址 `_bypass_system_proxy` 绕过系统代理）；`service.py` `_sync_models` 仅非空勾选过滤；`config.py`、`gateway_admin.py` 允许 `raccoon`。
  - `api.py`：支付 303 回跳改到 `/portal?payment-return=...` 与 `/portal#/billing`；新增 `/api/admin/gateway/*` 桥接路由（供模块「网关控制台」管理页调用）。
- `modules/bridge.py`：挂载桥，职责：
  - `install_handler` 生成 `ModuleGatewayHandler`（继承上游 `wb_proxy.Handler`），只接管 `/portal`、`/portal-assets/*` 和 `/api/*`（排除 `/api/external*`）；首页 `/`（`/dashboard`、`/ui`）在基座原生 HTML 后追加 `/portal` 入口按钮（强制 `Accept-Encoding: identity` 避免破坏 gzip 流）；
  - 模块配置 `gateway.base_url` 指向基座自身回环 `http://127.0.0.1:<基座端口>`，模块数据库放在独立目录，`usage.source="http"` 从基座 `/usage/recent` 拉取用量；
  - 初始化顺序：等待基座 `/health` 200 → 组装 Store/Portal → **先创建 `Api`（装 BackupManager 门禁）** → `portal.bootstrap()` → `portal.start_background()`；
  - 模块 `ph` 浅实例调用门户 `_dispatch` 前清除 `_headers_buffer`；非 GET 响应后关闭该 keep-alive 连接以防未读 body 残留。

## 5. 已移除的旧方案文件

此前的 `suite/`（双进程 supervisor 或门户包网关的单进程外层方案）、根目录 `run.py`、`start-suite.*`、`backend/wb_embedded.py` 均已删除——本项目不再由门户做外壳。
