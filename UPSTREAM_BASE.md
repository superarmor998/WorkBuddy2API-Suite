# 融合基线与本地补丁清单（UPSTREAM_BASE）

本仓库不是简单把两个压缩包放在一起，而是基于下面两个明确基线做的源码级融合，并修复了
两侧之间实测存在的接口/字段缝隙。后续同步上游代码时，请按本清单核对补丁是否需要重放。

## 1. 基线版本

| 来源 | 仓库 | 基线 commit | 说明 |
|---|---|---|---|
| 网关（数据面） | https://github.com/niyouqianma/workbuddy2api-hub | `680b7031442a3c7b1e5cca764486390d1fd4bf1a` | release v2.9.7（2026-12-31） |
| 门户（控制面） | https://github.com/superarmor998/Workbuddy2API-Hub-Portal | `47fa87c`（融合前工作树，含 `run.py` / Dockerfile 等增量） | 门户 v0.1.0 → 融合版 `wbportal` 1.0.0 |

## 2. 目录映射

| 原位置 | 本仓库位置 | 说明 |
|---|---|---|
| 上游 `backend/`、`frontend/`、`gateway/`、`tools/`、`docs/`、`tests/` 等 | 同名根目录 | 原样保留，保证上游测试与构建路径不变 |
| 上游 `README.md` / `README_EN.md` / `AGENTS.md` / `LICENSE` | `docs/upstream/`（LICENSE 为 `docs/upstream/LICENSE-gateway`） | 原文归档备查 |
| 上游 `Dockerfile` | `Dockerfile.gateway` | 纯网关镜像构建文件，未改内容 |
| 上游 `docker-compose.yml` | `docker-compose.gateway-only.yml` | 纯网关 compose，未改内容 |
| 门户 `wbportal/` 包、`run.py`、`VERSION`、`config.example.json` | `portal/` | 门户源码包，含 `portal/wbportal/web/` 前端 |
| 本仓库新增 | `suite/`、`Dockerfile`、`Dockerfile.portal`、`docker-compose.yml`、`docker-compose.split.yml`、`config/`、`VERSION`、`start-suite.*` | 一体化编排层与默认部署入口 |

## 3. 网关侧补丁（`backend/`）

### 3.1 `wb_management_settings.py`
- `panel_options(app)` 返回值新增 `account_pool`（镜像 `wb_settings.pool_separation_enabled`）。
  - 原因：门户 `GatewayClient.channel_config("workbuddy")` 读取 `account_pool`，上游原本无此键。
- `apply_options` 在 `pool_separation_enabled` 分支中同步回写 `reply["account_pool"]`，并新增
  `account_pool` 入参处理（支持布尔或带 `enabled` / `pool_separation_enabled` 键的对象），
  落盘到同一 `pool_separation_enabled` 开关。
  - 原因：门户 `save_channel_config("workbuddy", ...)` 提交 `account_pool`，上游原本静默忽略。

### 3.2 `wb_management_http.py`
- `_get_accounts(query)` 鉴权由仅 `self._authorized()` 改为 `self._panel_ok() or self._authorized()`。
  - 原因：上游 `do_GET` 已对 `_is_panel_route` 校验 `_panel_ok()`，但 `_get_accounts` 里再调
    `_authorized()` 只认 API Key，导致门户只带 `X-Panel-Token` 请求 `/accounts` 收到 401。
- `/accounts` 响应新增顶层 `realm`（与请求 realm 或 `app.CURRENT_REALM` 一致）和 `models` 列表
  （由新增的静态方法 `_account_catalog_models(realm)` 从 `wb_http_models._all_models_payload`
  提取去重后的文本模型 `{"id": ..., "scope": "text"}`，异常时降级为空列表不阻断账号接口）。
  - 原因：门户 `model_sources.py` 从快照读 `snapshot["realm"]` 和 `snapshot["models"]`，上游原本不返回。

## 4. 门户侧补丁（`portal/wbportal/`）

### 4.1 `gateway.py`
- `channel_config("workbuddy")` 的 `account_pool` 改为
  `settings.get("account_pool", settings.get("pool_separation_enabled", False))`，
  避免布尔 `False` 被 `or {}` 变成空字典。
- 账号 `scope` 解析增加 `poolScope` 回退（上游 `Account.public()` 输出 camelCase `poolScope`）。
- `unified_models` 保存后读回比较按 key 小写归一化（上游 `_clean_unified_models` 会把 key 转小写）。
- `save_unified_models(mapping)` 除写 `unified_models` 外同时写 `unified_models_enabled: True`，
  并校验开关为 True 且映射读回一致。
  - 原因：上游统一模型层默认关闭，只写映射不开开关不生效。
- `_raw` 构造 opener 时，对回环/私网目标 URL 增加 `urllib.request.ProxyHandler({})`
  （辅助函数 `_bypass_system_proxy(url)`）。
  - 原因：在开启系统代理（Windows `ProxyEnable=1` 且 `ProxyOverride` 为空）的主机上，`urllib`
    会把发往 `127.0.0.1` 的控制面请求发给代理，导致门户同步/写 Key 全部报 502。

### 4.2 `service.py`
- `_sync_models` 中模型入候选集的条件由 `configured and model_id in selected_set` 改为
  `not selected_set or model_id in selected_set`。
  - 原因：上游 `filter_models_by_selection` 对空选择/未保存选择的语义是「不限制」，
    `/v1/models` 已经做过筛选；旧条件在 `configured=False` 时把整份目录丢弃成 0 个。

### 4.3 `config.py` 与 `gateway_admin.py`
- `gateway.realm` 白名单增加 `raccoon`（上游 Key `realm` 支持 `intl/cn/codearts/raccoon/""`）。
- `DEFAULTS["site_name"]` / `smtp.from_name` 默认品牌改为 `WorkBuddy2API-Suite`。

### 4.4 `run.py` 与包版本
- `portal/run.py` 为标准库启动入口：`--config` / `--check` / `--version` / `--host` / `--port`，
  相对路径相对配置文件目录解析，正确组装 `Store` / `Mailer` / `GatewayClient` / `Portal` 与后台同步线程。
- 版本统一为 `1.0.0`（根 `VERSION`、`portal/VERSION`、`wbportal/__init__.py`、`suite/__init__.py`）。

## 5. 编排与部署决策记录

- 默认引擎 `WB_GATEWAY_ENGINE=python`（可切 `go` / `hybrid`，一体化镜像内已编译 `wb-gateway` 与 `wb-tls-bridge`）。
- 默认用量模式 `usage_mode=portal`（门户自计量代理在门户 8090 转发 `/v1/*` 到内网网关并记账）：
  - 原因：上游 `wb_upgrade.py` 新装会默认把主账本转换为 `ledger.sqlite3` 并将 `usage.jsonl` 归档，
    若门户 tail `usage.jsonl` 会漏账；`portal` 自计量模式完全不依赖账本文件格式，且对外只暴露一个
    8090 端口同时提供 UI 与 API。切 `file` / `sqlite` / `http` 时改 `SUITE_USAGE_MODE` 即可。
- 容器内**不设置** `WB_DOCKER_UPGRADE=1`：一体化镜像升级通过重建/拉取镜像完成，避免上游容器内自更新
  逻辑覆盖文件树后与门户版本错位。
- 宿主机数据目录用 `./runtime` 挂载到容器 `/data`：避免覆盖上游仓库自带的 `./data/`（内有三份 `README.txt`）。
