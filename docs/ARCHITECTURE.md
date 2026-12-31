# 架构设计（ARCHITECTURE）

## 1. 两个子系统在融合后的角色

| 层 | 来源 | 进程 | 端口 | 职责 |
|---|---|---|---|---|
| 数据面网关 | niyouqianma/workbuddy2api-hub | `wb_upgrade.py` → `wb_proxy.py`（默认）或 `wb-gateway`（Go） | 容器内 8788 | 账号池、渠道转发、模型目录、`/v1/*` 推理、原生面板 |
| 控制面与门户 | Workbuddy2API-Hub-Portal | `portal/run.py` | 容器内 8090 | 用户注册/OTP 登录、Key 开通与下发、模型广场、用量、套餐支付、运营后台、自计量代理 |
| 编排层 | 本项目新增 `suite/` | `suite.entrypoint`（PID 1） | — | 配置合并、密钥生成与持久化、面板口令同步、门户配置生成、双进程启停与崩溃守护 |

## 2. 一体化请求链路（默认 `usage_mode=portal`）

```
客户端（OpenAI SDK / Cherry Studio / 任何 OpenAI 兼容工具）
  │  Authorization: Bearer sk-wb-xxx
  │  Base URL: http://<host>:8090/v1
  ▼
门户 8090（proxy.py 自计量代理）
  ├─ 校验 Key 摘要归属、套餐配额、RPM / TPM / TPD 分档限流
  ├─ 强制 stream_options.include_usage=true（Chat Completions 流式）
  ├─ 加权/健康优先选择启用网关（默认 http://127.0.0.1:8788），剔除 Cookie/CSRF/面板头
  ▼
网关 8788（同容器进程组）
  ├─ 识别 api_keys 中的用户 Key（门户创建时同步写入网关 settings.json）
  ├─ 强制 realm / models 白名单 / 并发 / 日 Token / 积分上限
  └─ 转发上游 WorkBuddy / CodeArts / Raccoon 渠道并返回响应（SSE 或 JSON）
  ▼
门户解析响应中的 usage，写入门户 SQLite（积分、用量日聚合、事件去重、最新调用）
  ▼
用户在门户「总览 / 用量洞察 / 账户中心」实时看到消耗
```

为什么默认走门户自计量代理：
- **单端口对外**：一个 `8090` 同时承载 Web UI 与 OpenAI 兼容 API，展示给用户的
  `gateway_base_url` 自动就是 `http://<host>:<port>/v1`。
- **不依赖账本文件格式**：上游 `wb_upgrade.py` 新装会把主账本转成 `usage/ledger.sqlite3`
  并把 `usage.jsonl` 归档；自计量直接从响应流解析 `usage`，不受归档/轮转影响。
- **限额前置**：套餐的 RPM/TPM/TPD 在进入上游之前拦截。

网关自身的 `usage` 统计与门户自计量互不干扰：网关仍记录它自己的账本用于原生面板，
门户账本则对应用户套餐积分。两者不要在同一入口重复计入同一套积分（因此门户在非 `portal`
模式下会对 8090 的 `/v1/*` 明确返回 503 `portal_proxy_disabled`，防止双计）。

## 3. 控制面调用链（门户 → 网关）

门户后端用 `GatewayClient` 在服务器对服务器地调用网关，不经过浏览器跨域：

- `POST /panel/login`（`{"password": ...}`）→ 换 `X-Panel-Token`（进程内缓存 45 分钟，401 自动重登一次）。
- `GET /settings`、`POST /settings/save`（始终带 `deleted_api_key_ids` 走 upsert）→ 下发/启停/轮换/删除 Key 与渠道配置。
- `GET /v1/models`（`Authorization: Bearer <门户服务 Key>`）→ 拉取网关真实模型目录，结合 `/agents/model-selection` 已勾选集合过滤。
- `GET /accounts`、`GET /codearts/accounts`、`GET /raccoon/accounts` → 渠道与账号快照（融合网关已补齐 `realm`、`models` 并支持面板令牌）。
- `POST /accounts/set` / `/{provider}/accounts/{action}` → 账号启停、分组、权重、连通性测试。

## 4. 双进程守护（`suite/supervisor.py`）

- 先启动网关子进程并轮询 `http://<loopback>:<gw_port>/health`（最长 90s；Python 引擎恒 200，Go 引擎 503 视为已监听降级）。
- 网关就绪后再启动门户，门户 `bootstrap()` 第一次就能连通网关：创建设备服务 Key、下发配额、同步模型目录。
- 子进程退出后按指数退避重启（秒退 1s → 2s → 4s … 封顶 30s；稳定运行超 5 分钟后故障恢复 1s 快重启）。
- 子进程 stdout/stderr 直接写入 `runtime/logs/gateway.log` 与 `portal.log` 文件，不经过 supervisor 管道，避免缓冲打满死锁。
- 收到 SIGTERM/SIGINT 时先停门户再停网关，POSIX 下向进程组发信号回收 `wb_upgrade.py` 及其孙进程。

## 5. 双容器分离模式（`docker-compose.split.yml`）

适合希望网关与门户分开扩缩/重启的场景：
- `gateway` 容器：`Dockerfile.gateway` 构建，监听 8788，存储在 `./runtime/gateway/{accounts,usage}`。
- `portal` 容器：`Dockerfile.portal` 构建，`gateway.base_url=http://gateway:8788`（走 compose 内部 DNS），
  通过只读共享挂载 `./runtime/gateway/usage:/gw-usage` 使用 `file` 账本采集用量。
- 注意 `file` 模式下用户直连模型 API 走网关 8788（`gateway.public_base_url` 在模板里填展示地址）。
