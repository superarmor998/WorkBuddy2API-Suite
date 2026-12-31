# AGENTS.md · WorkBuddy2API-Suite 维护指南

本仓库是 **WorkBuddy2API-Hub 网关 + Workbuddy2API-Hub-Portal 门户** 的**单进程融合**项目。

## 核心架构红线：不拆成两个服务

- **只有一个入口**：根目录 `run.py`（也支持 `python -m suite`）。不要在仓库根目录新增第二个入口脚本或启动第二套服务的 compose。
- **只有一个进程**：网关通过 `backend/wb_embedded.py` 的 `EmbeddedGatewayRuntime` 在当前 Python 进程内初始化运行时（不绑 HTTP socket、不启子进程）。
  **不要**重新引入 supervisor / 双进程守护 / 独立 8788 端口监听。
- **只有一个 HTTP 端口**：`suite/app.py` 的 `UnifiedHTTPServer` 是唯一 `ThreadingHTTPServer` 实例，
  `UnifiedHandler._dispatch` 按路由与请求头把请求交给门户 `Handler` 或网关 `wb_proxy.Handler`。
- **只有一套部署文件**：根目录只有 `Dockerfile` 和 `docker-compose.yml`（只有一个服务、一个映射端口 8090）。
  不要恢复 `docker-compose.split.yml`、`Dockerfile.portal`、`Dockerfile.gateway` 等分离部署文件。
- **UI 只有一套外壳、不用 iframe**：「运营后台 → 网关控制台」的 4 个管理页由前端原生 DOM 渲染，
  通过后端桥接 `portal/wbportal/gw_bridge.py`（`/api/admin/gateway/*`）调用内嵌网关，网关面板令牌绝不传给浏览器。
  页面样式一律用 `app.css` 类名（门户 CSP 禁内联 `style=""`）。

## 目录边界

- `backend/`、`frontend/`、`tools/`、`gateway/`、`tests/`：上游网关源码（基线 v2.9.7，commit `680b703`）。
  `gateway/`（Go 源码）仅作上游参考保留，一体化 Python 镜像与运行时不编译也不使用它。
- `portal/wbportal/`：门户包（import 名 `wbportal`），前端在 `portal/wbportal/web/`。
- `suite/`：单进程统一配置、装配、HTTP 分发应用与测试。
- `docs/upstream/`：上游 README/AGENTS/LICENSE/原 compose 归档，不作当前文档维护。

## 路由与鉴权修改注意事项

1. 改 `suite/app.py` 的路由规则时，必须同时保证：
   - 外部 `/v1/*`（无 `X-Panel-Token`、无有效 `WB_SUITE_HOP_TOKEN`）只走门户自计量代理；
   - 门户回源（带有效 `X-Suite-Internal-Hop`）直达网关，绝不再落回代理（防死循环）；
   - 原生面板带 `X-Panel-Token` 的 `/v1/*` 直达网关（网关自校验令牌）。
2. 分发到网关 `Handler` 时必须像 `app.py` 那样按上游 `handle_one_request` 重置
   `key_entry`、`_hybrid_verified`、`_json_etag`、`_json_extra_headers`、`_body_consumed`，并回写 `close_connection`。
3. 网关 `POST /settings/save` 写 Key 始终带 `deleted_api_key_ids` 数组（upsert），防止误删未提交 Key。
4. 机密文件（`runtime/`、`.env`、`suite.json`、`portal.config.json`、`bootstrap-admin.txt`、`totp.key`）严禁提交。

## 必跑验证

```bash
python -m unittest suite.tests.test_config suite.tests.test_bootstrap -v
python -X utf8 suite/tests/smoke_fusion.py   # 独立子进程跑 run.py，验证单端口、无递归、伪造头拦截、退出码 0、端口释放
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
docker compose build
docker compose up -d
```
