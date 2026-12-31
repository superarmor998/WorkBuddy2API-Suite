# 上游同步指南（UPSTREAM_SYNC）

本仓库的两个来源仓库各自独立演进。因为本仓库已经融合改动，直接 `git pull` 上游会冲突；
推荐用「三方对比 + 按补丁清单核对」的方式同步。

## 1. 同步上游网关（niyouqianma/workbuddy2api-hub）

当前基线：`680b7031442a3c7b1e5cca764486390d1fd4bf1a`（v2.9.7）。

```bash
# 1. 在独立目录拉上游最新
git clone https://github.com/niyouqianma/workbuddy2api-hub.git /tmp/wb2api-upstream
git -C /tmp/wb2api-upstream log -1 --format=%H   # 记录新基线 commit

# 2. 对比基线与最新在上游侧改了哪些文件
git -C /tmp/wb2api-upstream diff --name-only 680b7031442a3c7b1e5cca764486390d1fd4bf1a HEAD

# 3. 只把上游目录拷入本仓库（跳过门户与融合目录）
#    覆盖：backend/ frontend/ gateway/ tools/ scripts/ wrt/ tests/ data/ 等
#    注意不要覆盖：Dockerfile（本仓库一体化 Dockerfile）、docker-compose.yml（本仓库一体化 compose）、
#                  portal/、suite/、config/、README.md、AGENTS.md、LICENSE、UPSTREAM_BASE.md
```

重点核对 [UPSTREAM_BASE.md](../UPSTREAM_BASE.md) 中列出的本地补丁是否被上游重构移动：

1. `backend/wb_management_settings.py`：`account_pool` 字段映射（`panel_options` 与 `apply_options`）。
   - 如果上游新增了自己的 `account_pool` 同名键，务必确认语义一致（映射到 `pool_separation_enabled`），避免撞名。
2. `backend/wb_management_http.py`：`_get_accounts` 的 `self._panel_ok() or self._authorized()` 以及
   响应中的 `realm` 与 `models` 字段、`_account_catalog_models` 方法。
3. `Dockerfile` 中上游三阶段构建片段（Go tls-bridge、Go gateway、Python 依赖 PyYAML 版本、复制 `backend/wb_*.py`、
   `frontend/dashboard.html`、`frontend/web/`、`backend/wb_webgateway/` 的路径）：若上游调整了文件名或目录，同步改本仓库根 `Dockerfile`。
4. 上游启动器 `wb_upgrade.py` 的参数（`--port`、`--lan`、`--accounts-dir`、`--usage-dir`）与环境变量
   （`ACCOUNTS_DIR`、`WB_PROXY_USAGE_DIR`）：若改名需同步 `suite/supervisor.py` 与 `suite/bootstrap.py`。

同步后更新 `UPSTREAM_BASE.md` 基线 commit，并跑完 `AGENTS.md` 中列出的全部测试。

## 2. 同步上游门户（superarmor998/Workbuddy2API-Hub-Portal）

门户源码在 `portal/` 下，覆盖 `wbportal/` 时保留并核对本仓库补丁：

- `gateway.py`：`account_pool` 读回、`poolScope` 回退、`unified_models` 小写键比较与 `unified_models_enabled` 自动开启、
  `_bypass_system_proxy` 回环/私网直连。
- `service.py`：`_sync_models` 候选过滤只在 `selected_set` 非空时取交集。
- `config.py` / `gateway_admin.py`：`raccoon` realm 支持。
- `portal/run.py` 若上游版本不同，注意本仓库 `run.py` 配套 `Portal(cfg, store, gateway, mailer, log=...)` 与
  `make_server(cfg, portal, log=...)` 签名，别和旧版 `PortalService` 签名混用。
- 上游若更新 `web/` 下文件，确认路径在 `portal/wbportal/web/` 内。

## 3. 版本号

根目录 `VERSION`、`portal/VERSION`、`portal/wbportal/__init__.py`、`suite/__init__.py` 保持同步递增。
