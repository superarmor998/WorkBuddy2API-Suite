# 上游同步指南（UPSTREAM_SYNC）

因为本项目以 `workbuddy2api-hub` 为基座，同步上游网关非常直接：基座文件就是上游文件，模块与挂钩互不侵入。

## 1. 基座与模块边界

- **上游基座**：根目录的 `Dockerfile`（仅多了 `COPY modules/` 和 4 行 `GOPROXY`/`BUILDPLATFORM` 构建兼容）、`docker-entrypoint.sh`、`docker-compose.yml` 结构、`backend/`、`frontend/`、`gateway/`、`tools/`、`tests/`。
- **本地补丁（少数几处，逐一核对）**：
  - `backend/wb_proxy.py` 末尾 `_install_optional_modules()` 挂钩（`_GATEWAY_MODULE_READY = True` 之后、`if __name__ == "__main__":` 之前）。上游升级覆盖 `wb_proxy.py` 后需把这小段挂钩加回去。
  - `backend/wb_management_settings.py`：`account_pool` 别名（`panel_options` 与 `apply_options`）。
  - `backend/wb_management_http.py`：`_get_accounts` 允许纯面板令牌，并在响应里补 `realm` 与 `models`（供模块渠道模型同步读取）。
- **用户模块**：`modules/`（含 `bridge.py`、`wbportal/`、`tests/`）是本项目新增目录，上游仓库没有，**不要从上游覆盖**。

## 2. 同步步骤

```bash
git clone https://github.com/niyouqianma/workbuddy2api-hub.git /tmp/wb2api-upstream
cd /tmp/wb2api-upstream
git log -1 --format=%H    # 记录新基线 commit

# 对比两个基线间改动
git diff --name-only 680b7031442a3c7b1e5cca764486390d1fd4bf1a HEAD
```

操作：
1. 将上游新版 `backend/`、`frontend/`、`gateway/`、`tools/`、`tests/` 覆盖到本仓库同名目录。
2. 用三方 diff 检查 `Dockerfile`、`docker-compose.yml` 上游是否改动，把本仓库的 `COPY modules/ /app/modules/` 和 `GOPROXY` 构建参数补丁保留到新 `Dockerfile`。
3. 把 `_install_optional_modules()` 挂钩重新加回新版 `backend/wb_proxy.py`（放在 `_GATEWAY_MODULE_READY = True` 之后、`if __name__ == "__main__":` 之前）。
4. 核对上面 3 处本地补丁是否仍需要/是否冲突（例如上游原生修复了 `/accounts` 鉴权，则以新上游为准去重）。
5. 更新 `UPSTREAM_BASE.md` 的基线 commit 并跑测试：

```bash
python -m unittest modules.tests.test_bridge -v
python -X utf8 modules/tests/smoke_module_mount.py
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```

## 3. 模块自身同步

`modules/wbportal/` 来自你的门户项目。合并门户新版本后，确认以下挂载适配仍在：
- `web/index.html` 引用 `/app.css`、`/app.js`、`/gateway-admin.js`、`/favicon.svg`（`bridge.py` 会替换为 `/portal-assets/...`；若上游改了引用写法，同步改 `bridge.py` 的 `_serve_module_index` 替换规则）。
- 支付成功/失败 303 回跳地址指向 `/portal...`（`api.py` 中 `Location` 已改为 `/portal?payment-return=...` 和 `/portal#/billing`）。
- `api.py` 保留我们加入的 `/api/admin/gateway/*` 桥接方法（`gw_bridge.py`），模块后台的「网关控制台」页依赖它们。
