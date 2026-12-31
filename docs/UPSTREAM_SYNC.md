# 上游同步指南（UPSTREAM_SYNC）

基座是上游 `workbuddy2api-hub`，本地改动集中在少数文件。同步上游时不要把 `modules/` 删掉，并核对下面几处集成点。

## 1. 本地改动位置速查（同步上游后核对）

1. **`frontend/dashboard.html`**（上游 HTML 文件，我们直接在里面加了 3 处，见 `UPSTREAM_BASE.md` 3.1）：
   - `<head>` 的 `/module-assets/panel-ext.css` link；
   - `#nextNav` 内 `id="modNavGroup"` 的「用户与运营」分组（4 个按钮）；
   - `</body>` 前的 `/module-assets/panel-ext.js` script。
   - 上游若重构了侧栏 DOM（例如去掉 `#nextNav` 或改 `.next-nav-item` 结构），需要把分组 HTML 与 `modules/static/panel-ext.js` 里的 `modOpen` DOM 选择器适配到新侧栏。
2. **`backend/wb_proxy.py`**：`_GATEWAY_MODULE_READY = True` 之后的 `_install_optional_modules()` 挂钩（上游覆盖文件后需重新加回）。
3. **`backend/wb_management_settings.py` / `wb_management_http.py`**：`account_pool` 映射与 `_get_accounts` 的 `realm`/`models`、纯面板令牌鉴权。
4. **`Dockerfile` / `docker-compose.yml`**：`Dockerfile` 保留 `COPY modules/ /app/modules/` 和 `GOPROXY` 构建参数；compose 保留模块 `portal-data` 卷与 `WB_MODULE_*` 环境变量。`docker-entrypoint.sh` 保持上游原版不动。

`modules/`（`bridge.py`、`static/`、`wbportal/`、`tests/`）全部是本项目新增，**不要从上游覆盖**。

## 2. 同步步骤示例

```bash
git clone https://github.com/niyouqianma/workbuddy2api-hub.git /tmp/wb2api-upstream
cd /tmp/wb2api-upstream
git log -1 --format=%H   # 新基线 commit
git diff --name-only 680b7031442a3c7b1e5cca764486390d1fd4bf1a HEAD
```

覆盖 `backend/`（跳过本地补丁文件或三方合并）、`frontend/`（三方合并 `dashboard.html` 保留上述 3 处集成点）、`gateway/`、`tools/`、`tests/` 等目录后，重新核对上述 4 点，更新 `UPSTREAM_BASE.md` 基线 commit，跑下面测试：

```bash
python -m unittest modules.tests.test_bridge -v
python -X utf8 modules/tests/smoke_module_mount.py
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```
