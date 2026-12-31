# 上游同步指南（UPSTREAM_SYNC）

本仓库把上游网关与门户融合为单进程程序。因为目录结构与本地补丁都已定制，不要直接 `git pull` 上游分支进 `main`；
用「对照基线 diff + 覆盖对应源码目录 + 核对集成补丁」的方式同步。

## 1. 同步上游网关（niyouqianma/workbuddy2api-hub）

当前基线：`680b7031442a3c7b1e5cca764486390d1fd4bf1a`（v2.9.7）。

```bash
git clone https://github.com/niyouqianma/workbuddy2api-hub.git /tmp/wb2api-upstream
cd /tmp/wb2api-upstream
git log -1 --format=%H   # 记录新基线 commit
git diff --stat 680b7031442a3c7b1e5cca764486390d1fd4bf1a HEAD -- backend/ frontend/ tools/
```

覆盖规则：
- 可同步目录：`backend/`、`frontend/`、`tools/`、`gateway/`（仅源码参考）、`tests/` 等上游自有目录。
- **不要直接覆盖的本地新增/融合文件**：
  - `backend/wb_embedded.py`（单进程内嵌运行时加载器）
  - `backend/wb_management_settings.py` 和 `backend/wb_management_http.py` 中的本地补丁（见下）
  - 根目录 `Dockerfile`、`docker-compose.yml`、`run.py`、`suite/`、`portal/`、`README.md`、`AGENTS.md`、`UPSTREAM_BASE.md`

同步后必查的补丁点（详见 [UPSTREAM_BASE.md](../UPSTREAM_BASE.md)）：

1. **`wb_proxy.py` 内嵌加载接口**：`suite/` 与 `backend/wb_embedded.py` 依赖 `_parse_cli_args()`、
   `_apply_cli_overrides(args)`、`_bootstrap_runtime(args)`、`Handler` 类、`_stop_wizard_writers()`。
   若上游重构了这些函数名或参数，需同步修改 `backend/wb_embedded.py`。
2. **网关 `Handler` 每请求状态字段**：`suite/app.py` 的 `_dispatch_to_gateway` 重置
   `key_entry`、`_hybrid_verified`、`_json_etag`、`_json_extra_headers`、`_body_consumed`。
   对照上游 `wb_http_core.py` 的 `handle_one_request` 中的重置清单，若上游新增状态字段需同步补上。
3. **集成补丁**：
   - `wb_management_settings.py`：`account_pool` 在 `panel_options` 与 `apply_options` 中的映射。
   - `wb_management_http.py`：`_get_accounts` 的 `self._panel_ok() or self._authorized()` 与响应里的 `realm`、`models`、`_account_catalog_models`。
4. **静态面板路径**：`frontend/dashboard.html` 必须位于 `wb_layout.FRONTEND` 解析的位置（`wb_layout` 按 `backend/` 同级 `frontend/` 自动识别）。
   若上游改为引用外部 JS/CSS 静态文件，确认 `suite/app.py` 的路由规则没有把这些静态文件路径误发给门户。

## 2. 同步上游门户（superarmor998/Workbuddy2API-Hub-Portal）

门户代码在 `portal/wbportal/`，覆盖后保留/重放：

- `gateway.py`：
  - `account_pool` 回退读取 `pool_separation_enabled`；`poolScope` 回退；`unified_models` 小写键比较与自动开 `unified_models_enabled`；
  - `_bypass_system_proxy`（回环/私网 `ProxyHandler({})` 直连）；
  - `_raw` 注入 `X-Suite-Internal-Hop`（单进程内部门户请求直达网关 Handler 的关键）。
- `proxy.py`：`forward_headers` 注入 `X-Suite-Internal-Hop`（防同端口自计量回源递归）。
- `service.py`：`_sync_models` 只在 `selected_set` 非空时过滤交集。
- `config.py` 与 `gateway_admin.py`：`raccoon` realm 支持。
- `web/app.js` 与 `web/app.css`：`gw-console` 导航项、`adminGatewayConsole()` 与 `.gw-setting-row` 样式与后端桥接 `gw_bridge.py`（门户 CSP `style-src 'self'`，不得使用内联 `style=""`）。
- 版本：`VERSION`、`portal/VERSION`、`portal/wbportal/__init__.py`、`suite/__init__.py` 同步更新。

## 3. 同步后必跑

```bash
python -m unittest suite.tests.test_config suite.tests.test_bootstrap -v
python -X utf8 suite/tests/smoke_fusion.py
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```
