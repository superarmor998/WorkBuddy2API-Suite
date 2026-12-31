# 🌐 WorkBuddy2API-Suite · 网关 + 门户一体化平台

[简体中文](README.md) · [English](README_EN.md)

<p>
  <img alt="python" src="https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white">
  <img alt="go" src="https://img.shields.io/badge/go-1.24%2B-00ADD8?logo=go&logoColor=white">
  <img alt="engines" src="https://img.shields.io/badge/engines-Python%20%26%20Go-0DBD8B">
  <img alt="api" src="https://img.shields.io/badge/API-OpenAI%20Compatible-412991">
  <img alt="runtime deps" src="https://img.shields.io/badge/runtime%20deps-stdlib%20only-success">
  <img alt="docker" src="https://img.shields.io/badge/docker-all--in--one-2496ED?logo=docker&logoColor=white">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-blue">
</p>

**把 WorkBuddy2API-Hub 网关（数据面）和 Workbuddy2API-Hub-Portal 门户（控制面）融成一套开箱即用的完整产品。**

以前要搭一套「自己的模型 API 站」，得分别部署网关、想办法对接面板口令、挂用量账本目录、再补门户前端和反代配置，还容易踩上游账本格式和接口字段不一致的坑。本仓库在源码层面把两者合在一起，并修平了两侧之间的接口缝隙：

1. **一套代码库**：上游网关（`backend/` + `gateway/` Go 引擎 + `frontend/` 原生看板）完整保留原目录结构，
   门户（`portal/wbportal/` 控制面 + 用户前台 + 运营后台）放在 `portal/`，融合编排层独立在 `suite/`。
2. **一个容器、一条命令**：根目录 `Dockerfile` 把 Python 网关、Go 网关、uTLS 指纹桥和门户打进同一个镜像，
   由 `suite/entrypoint.py` 作为 PID 1 守护两个进程：先起网关并等 `/health` 就绪，再起门户完成自动对接。
3. **单端口对外、自动计量**：默认门户自计量代理模式，用户只需一个 `http://<host>:8090/v1` 地址和一把 `sk-wb-` Key。
   门户在入口限流、解析响应 usage 记账扣积分，再把流式响应实时透传给客户端。
4. **密钥零手工同步**：网关面板口令和 TOTP 密钥首次自动生成并持久化（0600），门户与网关自动共用；
   口令明文绝不写进配置文件。管理员密码留空则自动生成并强制首登修改。
5. **修平真实接口缝隙**：实测上游 v2.9.7 与门户当前代码之间存在 7 处字段/鉴权/模型目录/代理配置问题，
   本仓库已在两侧代码中直接修复（见下文「融合时修掉的接缝」），并通过了端到端自动化测试。

![WorkBuddy2API-Suite 首页](assets/01-home.png)

> **风险提示**：上游网关 README 明确提示——自 2026-10-23 起官方收紧非官方客户端拦截。本项目仅供协议学习与个人自用，
> 请优先使用官方客户端，勿用主账号、勿共享或转售账号额度。请在 `runtime/accounts` 中只导入你本人拥有处置权的账号，
> 不要暴露网关原生面板到公网。

---

## 📑 目录

- [融合前后对比](#-融合前后对比)
- [功能矩阵](#-功能矩阵)
- [架构](#-架构)
- [快速开始](#-快速开始)
- [用量模式选择](#-用量模式选择)
- [界面预览](#-界面预览)
- [融合时修掉的接缝](#-融合时修掉的接缝)
- [配置与环境变量](#-配置与环境变量)
- [仓库结构](#-仓库结构)
- [API 摘要](#-api-摘要)
- [测试与 CI](#-测试与-ci)
- [安全设计](#-安全设计)
- [已知边界](#-已知边界)
- [仓库同步与上游基线](#-仓库同步与上游基线)
- [许可与致谢](#-许可与致谢)
- [免责声明](#-免责声明)

---

## 🔄 融合前后对比

| 项 | 分开部署（上游网关 + 门户） | 本融合项目 WorkBuddy2API-Suite |
|---|---|---|
| 部署组件 | 分别部署网关、门户、配反代规则 | 默认一个容器，一条 `docker compose up -d --build` |
| 网关面板口令 | 手工设置后填进门户口令变量，改一处忘另一处就 401 | 自动生成/统一注入 `wb_settings.set_panel_password`，门户走同一环境变量 |
| 服务 Key | 首次调用可能因网关未就绪而失败 | 编排层先等网关 `/health` 就绪再启动门户，自动创建设备服务 Key |
| 用户 API 入口 | 8090 在非 `portal` 模式返回 503，需额外反代 `/v1` 到 8788 | 默认 `usage_mode=portal`，8090 同端口直接代理 `/v1/*` 并自计量 |
| 用量账本 | 上游默认转 `ledger.sqlite3`、归档 `usage.jsonl`，tail 文件漏账 | 门户自计量从响应解析 usage；仍可切换 `file` / `sqlite` / `http` 账本模式 |
| 模型目录同步 | 网关未保存勾选时门户把目录过滤成 0 个 | 只在已勾选集合非空时再过滤，模型广场开箱可见 |
| 渠道账号接口 | `/accounts` 只带面板令牌 401、缺 `models`/`realm`、字段大小写不一致 | 网关与门户双侧对齐，渠道同步/回退池可直接用 |
| 本机代理环境 | Windows 系统代理开启时 `urllib` 把回环请求发给代理，控制面全 502 | 回环/私网网关地址强制直连，同时修系统代理与 supervisor 探测 |

---

## ✨ 功能矩阵

### 网关数据面能力（来自上游 workbuddy2api-hub v2.9.7，全部保留）

| 模块 | 说明 |
|---|---|
| 🌐 **四出口统一接口** | 聚合 WorkBuddy（国际版 / 国内版）、CodeArts、小浣熊 Raccoon；标准 OpenAI Chat / Responses（及可选 Anthropic Messages）接口 |
| ⚙️ **Python / Go 双引擎** | 默认 Python 引擎开箱稳定；一体化镜像内同时编译了 `wb-gateway` Go 二进制与 `wb-tls-bridge`（uTLS ClientHello 指纹桥），设置 `WB_GATEWAY_ENGINE=go` 即可切换 |
| 👥 **多账号池与出口隔离** | 浏览器 OAuth 导入账号、每账号独立 HTTP/SOCKS5 代理槽、设备指纹隔离、配额轮转、自动故障转移 |
| 🛡️ **Key 权限分发与护栏** | 网关侧 Key 支持出口（`realm`）、模型白名单、账号白名单、并发上限、日 Token 上限（百万单位）、积分上限 |
| 🎁 **自动化签到与福利任务** | 国内版成长任务与运营福利、国际版每日签到、CodeArts 自动签到；需真人操作的任务只提示不伪造 |
| 🖥️ **原生可视化看板** | 网关自带看板保留（默认通过宿主机 `127.0.0.1:8788` 本机回环访问，账号导入与管理用它最顺手） |
| 🧩 **多端部署与双模选择** | 本一体化（单容器）与双容器分离（`docker-compose.split.yml`）可选，纯网关也可单独构建 `Dockerfile.gateway` |

### 门户控制面能力（`wbportal` v1.0.0）

| 模块 | 说明 |
|---|---|
| 👤 **用户体系** | 邮箱注册、邮箱 OTP 二次验证、可选 TOTP 两步验证、登录信任设备/IP、会话管理 |
| 🔑 **API Key 管理** | 按用户自动开通 `sk-wb-` Key、多 Key 创建/启停/轮换/删除、查看明文需 step-up 邮箱验证（每日次数上限） |
| 🏪 **模型广场** | 从网关同步真实模型目录，按能力（推理/视觉/工具调用）筛选，复制模型 ID；支持展示别名与档位 |
| 📊 **用量洞察** | 按日/月聚合积分消耗、原始 Token、请求成功率与最近调用明细 |
| 💳 **套餐与充值** | Free / Plus / Pro / Ultra 四档套餐、加量包、支付宝与知微支付通道（可配置开关）、兑换码 |
| 💰 **权益账本** | 付费周期、升降级折算、套餐/赠送/加量包三类余额、事件重放与确定性 Reducer |
| 🌐 **多网关与回退池** | 多网关注册、权重路由、健康优先与故障转移、跨渠道有序回退池 |
| 🛠️ **运营后台** | 用户管理、模型管理、网关连接与连通性测试、渠道与账号、支付订单与通道、兑换码、系统设置、邮件配置、SQLite 在线备份与恢复、审计日志与站点公告 |
| ⚡ **自计量反向代理** | `/v1/*` 流式转发到内网网关，SSE/JSON 自动解析 usage，按套餐限制 RPM / TPM / TPD |

---

## 🏗️ 架构

```
浏览器 / OpenAI SDK / Codex / Claude Code
  │
  │  http://<host>:8090/        （Web 门户 UI）
  │  http://<host>:8090/v1/*    （OpenAI 兼容 API，带 sk-wb- 用户 Key）
  ▼
┌────────────────────────────────────────────────────────────────┐
│  wb-suite 一体化容器（PID 1：python -m suite.entrypoint）        │
│                                                                │
│  ├─ Supervisor（suite/supervisor.py）                           │
│  │   ├─ 启动前：预设网关面板口令（wb_settings PBKDF2）            │
│  │   │         生成持久化 TOTP 密钥，生成门户配置（0600）          │
│  │   ├─ 先拉网关并等 /health 就绪 → 再拉门户                     │
│  │   └─ 崩溃退避重启 + SIGTERM 进程组回收                        │
│  │                                                             │
│  ├─ 门户进程（portal/run.py，监听 0.0.0.0:8090）                 │
│  │   ├─ Web SPA / 认证 OTP / Key / 套餐 / 运营后台 API           │
│  │   └─ 自计量代理 proxy.py：鉴权+限流 → 转发 → 解析 usage 记账  │
│  │              │  服务器对服务器（127.0.0.1:8788）               │
│  │              ▼                                               │
│  └─ 网关进程组（wb_upgrade.py → wb_proxy.py / wb-gateway，8788） │
│          账号池 · 模型路由 · 配额护栏 · TLS 指纹桥（uTLS）         │
└────────────────────────────────────────────────────────────────┘
        │                                   │
        ▼                                   ▼
  上游模型渠道                       持久化目录 /data（宿主机 ./runtime）
（WorkBuddy / CodeArts / Raccoon）   ├─ accounts/  网关凭证与 settings.json
                                     ├─ usage/     网关自身用量账本
                                     ├─ portal/    门户 portal.db / 备份 / 自动配置
                                     ├─ outbox/    本地邮件文件（file 后端）
                                     ├─ secrets/   面板口令与 TOTP 密钥（0600）
                                     └─ logs/      进程日志与 supervisor 状态
```

---

## 🚀 快速开始

### 方式一：Docker Compose 一体化（推荐）

要求：Docker Engine 20.10+ 与 Docker Compose v2（无需 buildx，兼容旧版 builder）。磁盘预留约 3 GB 构建空间。

```bash
git clone https://github.com/superarmor998/WorkBuddy2API-Suite.git
cd WorkBuddy2API-Suite

# 1. 准备环境变量文件（全留默认也能直接起）
cp .env.example .env

# 2. 构建并启动
docker compose up -d --build

# 国内构建加速 Go 模块可带参数：
# GOPROXY=https://goproxy.cn,direct docker compose up -d --build

# 3. 查看状态（约 15-30 秒变为 healthy）
docker compose ps
docker compose logs -f suite
```

启动后入口：

| 入口 | 默认地址 | 说明 |
|---|---|---|
| 门户（用户注册/登录/模型广场/运营后台） | `http://127.0.0.1:8090` | 对局域网开放 |
| 模型 API Base URL（给用户客户端填） | `http://127.0.0.1:8090/v1` | 门户自计量代理，兼容 OpenAI |
| 网关原生面板与直连 API | `http://127.0.0.1:8788` | **默认只绑宿主机回环**，导入/管理网关账号用它 |
| 持久化数据 | `./runtime/` | `accounts`、`portal`、`outbox`、`secrets`、`logs` 全在里面 |

**首次登录管理员：**

- 如果 `.env` 填了 `SUITE_ADMIN_PASSWORD`：用 `SUITE_ADMIN_EMAIL`（默认 `admin@portal.local`）+ 该密码登录，
  登录时需要邮箱验证码——默认发信后端是 `file`，邮件落在 `runtime/outbox/` 目录的 `.txt` 文件里：

  ```bash
  ls -t runtime/outbox/ | head -1 | xargs -I{} cat runtime/outbox/{}
  ```

- 如果 `SUITE_ADMIN_PASSWORD` 留空（默认）：门户首次启动自动生成强随机密码并写入
  `runtime/portal/bootstrap-admin.txt`，同时标记 `must_change_password=1`（首登后强制改密）：

  ```bash
  cat runtime/portal/bootstrap-admin.txt
  ```

**导入模型账号（上游额度来源）：**

一体化容器本身不带任何第三方账号。通过网关原生面板导入你自己的账号（默认只绑 `127.0.0.1:8788`）：

```bash
# 在你自己的电脑上把 220/服务器的 8788 转发到本地浏览器访问
ssh -L 8788:127.0.0.1:8788 root@<服务器IP>
# 然后本地浏览器打开 http://127.0.0.1:8788/ ，面板口令见 runtime/secrets/panel_password：
cat runtime/secrets/panel_password
```

也可以直接编辑 `./runtime/accounts/` 放入网关格式的账号 JSON 后重启容器。

### 方式二：本地源码直跑（无需 Docker）

要求：Python 3.9+（建议 3.12），不需要 `pip install` 任何第三方库。

```bash
# Windows：双击 start-suite.bat，或命令行：
python -X utf8 -m suite.entrypoint --data-dir ./runtime

# Linux / macOS：
chmod +x start-suite.sh
./start-suite.sh --data-dir ./runtime
```

浏览器打开 `http://127.0.0.1:8090`。网关面板默认在 `http://127.0.0.1:8788`（口令同样在 `runtime/secrets/panel_password`）。

自检配置与目录（不启动进程）：

```bash
python -m suite.entrypoint --data-dir ./runtime --check
```

### 方式三：双容器分离部署（生产隔离）

网关与门户各自独立容器，互不影响重启和扩缩容：

```bash
# 1. 先给网关生成一致的面板口令（写进本地 runtime/gateway/accounts）
python scripts/init-gateway-password.py --accounts-dir ./runtime/gateway/accounts --password '你的强面板口令'

# 2. 在 .env 中填同一个值
echo 'SUITE_PANEL_PASSWORD=你的强面板口令' >> .env

# 3. 启动双容器
docker compose -f docker-compose.split.yml up -d --build
```

双容器模式下：
- 门户地址为宿主机 `8090`；模型调用直连网关 `8788`（或反代 `/v1` 到网关），账本通过共享只读卷 `/gw-usage` 以 `file` 模式采集。
- 模板配置在 `config/portal.split.example.json`（公网部署请把 `security.allow_any_host` 改 `false` 并填 `public_url`）。

---

## ⚙️ 用量模式选择

通过 `SUITE_USAGE_MODE` 切换（详见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)）：

| 模式 | 用户调用入口 | 用量与积分来源 | 适用场景 |
|---|---|---|---|
| `portal`（默认，推荐） | 门户 `8090/v1/*`（单端口） | 门户自计量代理从响应 `usage` 解析记账 | 一体化自托管、不想折腾账本文件、需要套餐级 RPM/TPM/TPD 限流 |
| `file` | 网关直连 `8788/v1/*` 或反代 `/v1` 到网关 | 读网关 `usage.jsonl`（注意上游默认转 SQLite 后 `usage.jsonl` 会归档，慎用） | 明确让网关继续写 `usage.jsonl` 的实例 |
| `sqlite` | 网关直连 | 读 `<usage_dir>/ledger.sqlite3` 的 `events` 表 | Go 引擎或纯 SQLite 账本实例（跨容器需共享目录） |
| `http` | 网关直连或按 Key 直调 | 门户走网关 `/usage/recent` 接口拉取 | 跨机分离且不便共享账本目录；受 `recent_max_rows` 窗口限制 |

---

## 🖥️ 界面预览

以下 12 张截图均来自本融合项目在 `127.0.0.1` 上的 Docker 实测部署
（容器 `wb-suite`，镜像 `workbuddy2api-suite:local`，对外端口 `18091`，后端网关端口 `8788` 映射到宿主机回环 `18791`），
无任何 mock 页面。截图时上游测试机原有 13 个账号均处于令牌未就绪状态（`accounts_ready=0`，与原生产容器一致），
因此模型广场展示的是网关目录模型，推理可用性取决于你导入的有效账号。

### 1. 首页（带接入示例代码）

![首页](assets/01-home.png)

### 2. 登录页与邮箱 OTP

| 密码登录 | 邮箱验证码 |
|---|---|
| ![登录](assets/02-login.png) | ![OTP](assets/03-otp.png) |

### 3. 用户工作台总览

![工作台](assets/04-dashboard.png)

### 4. 模型广场（网关模型自动同步）

![模型广场](assets/05-models.png)

### 5. 账户中心（主 Key 自动开通、额度与登录保护）

![账户中心](assets/06-account-keys.png)

### 6. 用量洞察与套餐充值

| 用量洞察 | 套餐与充值 |
|---|---|
| ![用量洞察](assets/07-usage.png) | ![套餐与充值](assets/08-billing.png) |

### 7. 接入指南（自动生成 Base URL 与示例）

![接入指南](assets/09-docs.png)

### 8. 运营后台

| 运营概览 | 模型管理 | 网关连接（默认网关 `http://127.0.0.1:8788` 在线） |
|---|---|---|
| ![运营概览](assets/10-admin-overview.png) | ![模型管理](assets/11-admin-models.png) | ![网关连接](assets/12-admin-gateways.png) |

---

## 🧩 融合时修掉的接缝

这些都是实测上游 v2.9.7 + 门户当前代码时真实复现、并在本仓库代码里修好的问题（详细文件与原因见 [UPSTREAM_BASE.md](UPSTREAM_BASE.md)）：

| # | 原问题 | 本仓库修复位置 |
|---|---|---|
| 1 | 门户读/写 `workbuddy` 渠道的 `account_pool`，上游只有 `pool_separation_enabled`，写入被静默忽略 | `backend/wb_management_settings.py`（`account_pool` 双向映射 + 视图回写）；`portal/wbportal/gateway.py`（回退读取） |
| 2 | 统一模型映射 `save_unified_models` 只写映射不开开关（上游 `unified_models_enabled` 默认关），且上游把 key 转小写导致读回比对失败 | `portal/wbportal/gateway.py`（同步开启 `unified_models_enabled=True` + 小写键归一比较） |
| 3 | `GET /accounts` 内部多调 `_authorized()`，纯 `X-Panel-Token` 请求被 401 | `backend/wb_management_http.py`（面板令牌或 API Key 任一有效即放行） |
| 4 | `GET /accounts` 缺顶层 `models` 和 `realm`，门户模型来源同步把 workbuddy 目录刷成 0；账号 `scope` 与上游 `poolScope` 大小写不一致 | `backend/wb_management_http.py`（补 `realm`/`models`）；`portal/wbportal/gateway.py`（兼容 `poolScope`） |
| 5 | 门户 `realm` 白名单不含上游已支持的 `raccoon` | `portal/wbportal/config.py`、`gateway_admin.py`（加入 `raccoon`） |
| 6 | 网关未保存勾选（`configured=False`）或勾选为空时，门户把 `/v1/models` 整份目录过滤成 0 个 | `portal/wbportal/service.py`（仅 `selected_set` 非空时再取交集，与上游 `filter_models_by_selection` 一致） |
| 7 | 开启系统代理且未配置内网绕过（如 Windows `ProxyOverride` 为空）时，`urllib` 把发往 `127.0.0.1` 的控制面请求发给代理，门户连不上本机网关全部 502 | `portal/wbportal/gateway.py`（回环/私网目标强制 `ProxyHandler({})` 直连）；`suite/supervisor.py` 与 `suite/healthcheck.py` 同样禁用代理 |

---

## ⚙️ 配置与环境变量

完整配置字段说明见 **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)**，这里列最常用的环境变量（`.env` 或直接 `-e`）：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `SUITE_PUBLIC_URL` | 空 | 对外站点地址（如 `https://api.example.com`）；填了它自动开启严格 Host/Origin 校验 |
| `SUITE_OPEN_HOST` | `true` | 未填 `public_url` 时允许任意 Host（方便内网 IP 直接访问）；公网建议设 `public_url` |
| `SUITE_PUBLISH_PORT` | `8090` | 宿主机映射给用户的端口（门户 UI + `/v1` API） |
| `SUITE_GATEWAY_BIND` | `127.0.0.1:8788` | 网关原生面板/直连在宿主机上的绑定，默认仅本机回环 |
| `SUITE_ADMIN_EMAIL` | `admin@portal.local` | 初始管理员邮箱 |
| `SUITE_ADMIN_PASSWORD` | 空（自动生成） | 管理员初始密码；不能为空字符串绕过强度，含邮箱前缀 `admin` 会被拒 |
| `SUITE_PANEL_PASSWORD` | 空（自动生成） | 网关面板口令，自动生成后保存在 `runtime/secrets/panel_password` |
| `SUITE_USAGE_MODE` | `portal` | `portal` / `file` / `sqlite` / `http` |
| `WB_GATEWAY_ENGINE` | `python` | 网关引擎：`python` / `go` / `hybrid` |
| `SUITE_SMTP_BACKEND` | `file` | `file`（默认，写 `runtime/outbox`）/ `smtp` / `console` |
| `WB_PORTAL_SMTP_PASSWORD` | 空 | SMTP 授权码（后端选 `smtp` 时） |
| `WB_PORTAL_TOTP_KEY` | 空（自动生成） | 32 字节 hex TOTP 密钥，持久化到 `runtime/secrets/totp.key` |

需要 SMTP 服务器地址、套餐默认额度等细粒度项时，在根目录放一份 `suite.json`（参考 `config/suite.example.json`），
并在 `docker-compose.yml` 中取消 `./suite.json:/app/suite.json:ro` 挂载注释。

---

## 🗂️ 仓库结构

```
├─ Dockerfile                     # 一体化 All-in-One 镜像（Go 桥 + Go 引擎 + Python 网关 + 门户）
├─ Dockerfile.gateway             # 上游原网关 Dockerfile（纯网关构建）
├─ Dockerfile.portal              # 门户独立镜像 Dockerfile（双容器模式用）
├─ docker-compose.yml             # 默认：一体化单容器编排
├─ docker-compose.split.yml       # 双容器分离编排（gateway + portal）
├─ docker-compose.gateway-only.yml # 上游原纯网关编排
├─ docker-compose.build.yml       # 上游源码本地构建纯网关编排
├─ .env.example                   # 环境变量模板
├─ VERSION                        # 套件版本（1.0.0）
├─ start-suite.bat / start-suite.sh # Windows / POSIX 免 Docker 本地一键启动
├─ config/
│  ├─ suite.example.json          # 一体化配置模板
│  └─ portal.split.example.json   # 双容器模式门户配置
├─ suite/                         # 融合编排层（纯标准库）
│  ├─ __init__.py                 # 版本号
│  ├─ config.py                   # 统一配置加载：suite.json + 环境变量，端口/模式/路径校验
│  ├─ bootstrap.py                # 目录初始化、密钥生成持久化、网关面板口令 PBKDF2 预设、门户配置生成
│  ├─ supervisor.py               # 双进程守护：启动健康门控、退避重启、日志落盘、进程组优雅停机
│  ├─ entrypoint.py               # PID 1 入口：--config / --data-dir / --check / --version
│  ├─ healthcheck.py              # 同时探测网关与门户健康端点
│  └─ tests/
│     ├─ test_config.py           # 配置优先级/路径/校验单测
│     ├─ test_bootstrap.py        # 装配与口令哈希落盘、配置无敏感明文单测
│     └─ smoke_fusion.py          # 端到端冒烟：真网关+真门户+OTP登录+step-up建Key+代理转发+回收
├─ portal/                        # 门户子系统（纯 Python 标准库）
│  ├─ run.py                      # 门户独立入口
│  ├─ VERSION                     # 1.0.0
│  ├─ config.example.json         # 门户独立配置样例
│  └─ wbportal/                   # 门户包（api / service / store / gateway / proxy / payments / 等 36 模块）
│     └── web/                    # 零依赖原生 JS 单页前端（hash 路由）
├─ backend/                       # 上游网关 Python 后端（含 2 处集成补丁，wb_upgrade.py / wb_proxy.py 等）
├─ frontend/                      # 上游网关原生面板前端（dashboard.html + web/）
├─ gateway/                       # 上游 Go 网关引擎源码（go.mod / cmd/wb-gateway）
├─ tools/wb-tls-bridge/           # 上游 Go/uTLS 指纹桥（含第三方许可证文本）
├─ scripts/                       # 上游脚本 + 新增 init-gateway-password.py
├─ tests/                         # 上游完整测试套件（531 个测试文件，run_all.py 驱动）
├─ docs/
│  ├─ ARCHITECTURE.md             # 架构与请求链路设计
│  ├─ CONFIGURATION.md            # 配置与环境变量全参考
│  ├─ UPSTREAM_SYNC.md            # 后续如何安全同步两个上游
│  └─ upstream/                   # 上游 README、AGENTS、LICENSE 原文与原始 CI 归档
├─ assets/                        # README 中的 12 张真实部署截图
├─ LICENSE                        # MIT（含双方版权行）
├─ NOTICE                         # 上游来源与组件署名
├─ THIRD_PARTY_NOTICES.md         # Go / PyYAML 等第三方组件许可证说明
├─ UPSTREAM_BASE.md               # 融合基线 commit 与全部本地补丁明细（同步上游必读）
└─ AGENTS.md                      # 仓库维护约定
```

---

## 📡 API 摘要

### 用户对外调用（OpenAI 兼容，走 8090 `/v1`）

| 接口 | 认证 | 说明 |
|---|---|---|
| `GET /v1/models` | `Authorization: Bearer sk-wb-...` | 返回当前账户可调用的模型目录（由门户代理转发网关） |
| `POST /v1/chat/completions` | 同上 | 模型推理，支持流式（自动补 `stream_options.include_usage` 用于计量）与 JSON 响应 |
| `POST /v1/responses` / `POST /v1/messages` | 同上 | Responses / Anthropic Messages 兼容入口（视网关与上游渠道支持情况） |

### 门户 HTTP API（`8090`，前缀 `/api`）

- 公开：`/api/health`、`/api/public/config`、`/api/public/models`、`/api/public/announcements`、
  `/api/auth/register/start`、`/api/auth/register/verify`、`/api/auth/login/start`、`/api/auth/login/verify`
- 登录用户（Cookie + 写操作带 `X-CSRF-Token`）：`/api/me`、`/api/models`、`/api/usage`、`/api/usage/recent`、
  `/api/keys` 及 `create` / `toggle` / `reveal` / `rotate` / `delete`、`/api/redeem`、`/api/payment/*`
- 管理员（`role=admin`）：`/api/admin/users`、`/api/admin/stats`、`/api/admin/models`、
  `/api/admin/gateways`、`/api/admin/channels`、`/api/admin/pools`、`/api/admin/plans`、
  `/api/admin/backups`、`/api/admin/redeem-codes`、`/api/admin/announcements`、`/api/admin/payment/orders` 等。

### 网关原生接口（宿主机默认 `127.0.0.1:8788`）

`POST /panel/login`（`{"password":"..."}` → `token`）、`GET /settings`、`POST /settings/save`（upsert 需带
`deleted_api_key_ids` 数组）、`GET /agents/model-selection`（`POST` 同路径保存 `{"models":[...]}`）、
`GET /accounts`、`POST /accounts/set`、`/health`、`/usage/recent` 以及网关原生看板 `/` 的全部接口。

---

## ✅ 测试与 CI

仓库提供四层验证（纯标准库，CI 见 `.github/workflows/suite-tests.yml`）：

```bash
# 1. 融合层单元测试：配置合并/校验/路径 + 口令哈希落盘/配置无敏感明文
python -m unittest suite.tests.test_config suite.tests.test_bootstrap -v

# 2. 端到端融合冒烟：真启动网关+门户，OTP 登录，step-up 建 Key，门户代理 /v1/models，进程回收无残留
python -X utf8 suite/tests/smoke_fusion.py

# 3. 上游网关 settings / accounts 回归（Python + 前端 JS）
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4

# 4. 本地配置自检
python -m suite.entrypoint --data-dir ./runtime --check
```

本仓库发布前实测结果（在提交说明与本文记录真实执行结果）：

- 融合单测：**4 passed, 0 failed**
- 端到端冒烟：**18 项断言全部 PASS**（含「门户代理返回 200」「伪造 Key 返回上游 401」「停机后网关与门户端口完全释放」）
- 上游回归：`settings` **10 passed**（含 JS 测试），`accounts` **7 passed**（含 JS 测试），均 0 failed 0 skipped
- 127.0.0.1 Docker 实测：`docker build` 与 `docker compose up -d` 成功，容器 20 秒内进入 `healthy` 状态，
  `python -m suite.healthcheck` 返回 `healthy`，局域网访问门户 `/api/health` 返回 `{"ok":true}`，
  门户同步到 13 个模型，网关连接显示 `在线`。

---

## 🔒 安全设计

| 维度 | 措施 |
|---|---|
| 端口暴露面 | 默认对外只暴露门户 `8090`；网关原生面板/管理端口 `8788` 在宿主机默认绑定 `127.0.0.1` |
| 面板口令 | 强随机生成并持久化（0600），只以 PBKDF2-HMAC-SHA256 哈希存进网关 `settings.json`；明文不进门户配置文件 |
| 管理员初始化 | 未设密码时自动生成随机口令、强制首登改密；设密码时启动前预检强度规则，弱口令直接拒绝而不是进无限重启 |
| 服务间鉴权 | 门户持有 `portal-service` 设备 Key（网关 `api_keys` 中的一行普通 Key）用于模型目录与用量接口；面板令牌缓存与 401 自愈 |
| Key 存储与查看 | 门户只存 Key 的 SHA-256 摘要与掩码；查看明文/创建/轮换需邮箱 step-up 验证 |
| 密码与 TOTP | 门户 scrypt 口令哈希；TOTP 密钥使用独立持久化密钥加密后落库 |
| 代理隔离 | 转发上游时剥离 Cookie、CSRF、`x-wb-*`、`x-portal-*` 头；回环/私网管理请求强制不走系统代理 |
| 网络门禁 | 内网/回环网关地址在 `allow_private_targets=true` 下受控放行（元数据 169.254.169.254 等仍拒绝）；可配置 Host 白名单与 `public_url` |
| 数据卷隔离 | 宿主机持久化放在 `./runtime/`（已 gitignore），与仓库自带的 `./data/` 目录完全分开，提交代码不会带走账号与数据库 |

---

## 📌 已知边界

- **账号可用性由网关侧决定**：本仓库负责把网关和门户拧成一套系统，不破解也不绕过官方风控。若网关 `/health`
  显示 `accounts_ready: 0`（例如令牌过期、未登录账号或官方风控），模型目录仍能显示目录缓存/内置表模型，
  但实际 `/v1/chat/completions` 推理会失败或不可用。请先在网关原生面板确认账号 ready 与模型可用。
- **`api_keys` 生效后的网关原 Key**：上游网关规则是——一旦 `api_keys` 列表非空，`launcher_key` / 顶层全局 `API_KEY`
  不再作为推理 Key 兜底。一体化启动后请统一使用门户签发的 `sk-wb-` Key 调用模型。
- **一体化镜像不在容器内自更新**：刻意不启用 `WB_DOCKER_UPGRADE=1`。升级请拉取新代码执行
  `docker compose up -d --build`，持久化数据都在 `./runtime` 不会丢。不要直接照抄上游的 Watchtower 自动替换方案。
- **非 `portal` 模式下 8090 不代理 `/v1`**：这是门户防双计设计。切到 `file` / `sqlite` / `http` 后，客户端
  Base URL 要填网关 8788 的 `/v1`（或反代 `/v1` 到网关），并把 `gateway.public_base_url` 配置为对应对外地址。
- **多进程/单文件存储**：门户用 SQLite WAL + 后台同步线程，定位是中小团队/个人运营（几十到几百并发控制面请求）；
  极高并发场景建议用双容器分离模式并在前面加 Nginx/Caddy。
- **Grafana/监控与 TLS 终结不在默认编排内**：生产上 HTTPS 证书与限流外层建议用 Nginx、Caddy 或 Cloudflare Tunnel 终结，
  配 `SUITE_PUBLIC_URL=https://你的域名`。

---

## 🔗 仓库同步与上游基线

- 网关基线：`https://github.com/niyouqianma/workbuddy2api-hub` commit
  `680b7031442a3c7b1e5cca764486390d1fd4bf1a`（v2.9.7；上游 README 说明其为 `ardeyouxipianyi/workbuddy2api-hub` 原作者继续维护的后续版本）。
- 门户基线：`https://github.com/superarmor998/Workbuddy2API-Hub-Portal`（v0.1.0 源码融合）。
- 两个上游继续独立存在，本仓库不会反向修改它们。后续合并上游新版本时，请先读
  [UPSTREAM_BASE.md](UPSTREAM_BASE.md) 与 [docs/UPSTREAM_SYNC.md](docs/UPSTREAM_SYNC.md)，按补丁清单逐一核对。

---

## 📄 许可与致谢

本仓库整体以 [MIT](LICENSE) 许可证开源：

- 网关代码来自 **WorkBuddy2API-Hub**（MIT，上游原始 LICENSE 原文保存在
  [docs/upstream/LICENSE-gateway](docs/upstream/LICENSE-gateway)，感谢原作者与贡献者）；
  其中 Go/uTLS 桥相关第三方版权与许可证见 `tools/wb-tls-bridge/` 及 [NOTICE](NOTICE)、
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- 门户代码来自 **Workbuddy2API-Hub-Portal**（MIT，Copyright (c) 2026 superarmor998）。

## ⚠️ 免责声明

本软件仅用于个人学习、协议研究与**你本人拥有处置权**的环境和账号。

- **处置权自担**：使用前请自行确认对导入的账号、部署的主机与网络有合法处置权限。
- **风控与封禁自负**：使用非官方接口与客户端存在被上游限流、风控或封禁的风险，请勿使用主账号、勿共享或转售。
  因使用本软件产生的任何后果由使用者自行承担，开发者不参与、不认可也不承担任何责任。
- **支付模块**：支付宝与知微支付对接为代码级功能，接入真实资金前请自行完成商户合规审核与安全评估。

---

<p align="center">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-blue">
  <img alt="stars" src="https://img.shields.io/github/stars/superarmor998/WorkBuddy2API-Suite?style=social">
</p>
