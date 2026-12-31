# AGENTS.md · 仓库维护指南（基座 + 模块）

本仓库是 **WorkBuddy2API-Hub 网关为基座，门户功能作为模块挂载** 的项目。

## 架构红线

1. **基座就是上游网关本身**：
   - 容器入口是上游原版 `docker-entrypoint.sh`（`wb_upgrade.py --lan`），不要改成门户 `run.py` 或自定义编排器。
   - 原生首页 `/` 是上游 `frontend/dashboard.html`（`WorkBuddy gateway console`），不要重定向到门户首页。
   - 数据面 `/v1/*`、网关管理路由 `/settings`、`/accounts`、`/panel/*`、`/usage/*`、`/health` 永远走基座 `Handler`（`super()`），模块不得拦截 `/v1`。
   - 基座对外只用一个端口（默认 8788）。
2. **模块只做增量**：
   - 模块代码放在 `modules/`（`bridge.py` + `wbportal/`），不独立部署、不自己监听端口。
   - 模块只挂 `/portal`、`/portal-assets/*` 和 `/api/*`（**必须排除** `/api/external*`，这是基座自己的外部接口）。
   - 不允许用 iframe 当主要集成方式；模块 UI 通过链接 `/portal` 从基座首页进入，模块内路由都是 `#/...` 哈希。
3. **挂载器 `modules/bridge.py` 的三个铁律**：
   - 模块 API 分发浅实例 `ph` 前必须 `ph.__dict__.pop("_headers_buffer", None)`（防止串响应头）。
   - 非 GET 的模块 API 响应后设 `handler.close_connection = True`（防未读 body 残留污染后续请求）。
   - 初始化顺序：**先创建 `wbportal.api.Api`（安装 BackupManager 的 Store 门禁），再 `portal.bootstrap()` / `portal.start_background()`**。
   - 首页注入按钮时必须强制 `Accept-Encoding: identity`（上游 `/` 默认给 gzip，改字节不剥离压缩头会弄坏压缩流）。

## 常用验证命令

```bash
# 模块配置单测
python -m unittest modules.tests.test_bridge -v

# 基座+模块端到端冒烟（启动上游原生 wb_upgrade.py）
python -X utf8 modules/tests/smoke_module_mount.py

# 上游基座回归
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4

# Docker（上游基座 Dockerfile）
docker compose build
docker compose up -d
```

## 敏感数据忽略

`.env`、`accounts/`、`usage/`、`portal-data/` 均已 `.gitignore`。不要提交真实账号凭证、`settings.json`、模块 `portal.db` 或口令文件。
