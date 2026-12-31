# 🌐 WorkBuddy2API-Suite · 单进程一体化模型平台

[简体中文](README.md) · [English](README_EN.md)

<p>
  <img alt="python" src="https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white">
  <img alt="process" src="https://img.shields.io/badge/process-single%20process-success">
  <img alt="port" src="https://img.shields.io/badge/listen-1%20port%20(8090)-2496ED">
  <img alt="api" src="https://img.shields.io/badge/API-OpenAI%20Compatible-412991">
  <img alt="deps" src="https://img.shields.io/badge/runtime%20deps-stdlib%20only-success">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-blue">
  <img alt="ci" src="https://github.com/superarmor998/WorkBuddy2API-Suite/actions/workflows/suite-tests.yml/badge.svg">
</p>

**把 WorkBuddy2API-Hub 网关和 Workbuddy2API-Hub-Portal 门户真正整合成一个程序：一个进程、一个端口、一套界面、一条命令启动。**

这不是把两个项目放进两个容器再用 compose 连起来，也不是用 supervisor 在容器里守两个进程。本项目在源码层面做了**进程内融合**：

- **单进程**：网关运行时在同一个 Python 进程内初始化（账号池、调度器、模型路由、上游转发全部内嵌运行），**不开第二个 HTTP 端口、不启第二个服务进程**。
- **单端口**：唯一一个 `ThreadingHTTPServer` 监听 `8090`。Web 页面、门户 API、`/v1` 模型调用、网关原生管理路由全走这一个端口。
- **一套原生界面**：整个站点只有同一套绿色原生 UI，**不用 iframe、不嵌入第二套皮肤**。门户「**运营后台 → 网关控制台**」下直接内置了四个原生管理页：**网关概览**（切出口/看状态）、**模型账号池**（启停/测试/权重/删除直连内嵌网关）、**模型勾选与同步**（勾选网关模型，保存后自动同步到门户模型广场）、**网关参数**（常用开关直写网关）。
- **一套部署**：仓库根目录只有 **`Dockerfile`** 和 **`docker-compose.yml`** 两个部署文件，只有一个 `app` 服务，只映射一个端口 `8090`，宿主机只有一个 `./runtime` 数据目录。

![WorkBuddy2API-Suite 首页](assets/01-home.png)

> **风险提示**：上游网关 README 明确提示自 2026-10-23 起官方收紧非官方客户端拦截。本项目仅供协议学习与个人自用，
> 请优先使用官方客户端，勿用主账号、勿共享或转售。只导入你本人拥有处置权的账号。

---

## 📑 目录

- [与「分开部署」的区别](#-与分开部署的区别)
- [功能特性](#-功能特性)
- [架构原理](#-架构原理)
- [快速开始](#-快速开始)
- [使用流程](#-使用流程)
- [界面预览](#-界面预览)
- [配置与环境变量](#-配置与环境变量)
- [仓库结构](#-仓库结构)
- [集成时修掉的接口缝隙](#-集成时修掉的接口缝隙)
- [API 摘要](#-api-摘要)
- [测试与 CI](#-测试与-ci)
- [安全设计](#-安全设计)
- [已知边界](#-已知边界)
- [上游基线与许可](#-上游基线与许可)
- [免责声明](#-免责声明)

---

## 🆚 与「分开部署」的区别

| 对比项 | 两个项目分开部署 / 双进程拼装 | 本项目（WorkBuddy2API-Suite） |
|---|---|---|
| 进程数 | 2 个或 2 组进程树（网关进程 + 门户进程，外加守护器） | **1 个 Python 进程**（容器内 PID 1 就是 `run.py`） |
| HTTP 监听端口 | 门户 8090 + 网关 8788 两个端口 | **1 个端口（默认 8090）**，连网关 `/health`、`/settings`、`/dashboard` 也都在它上面 |
| Web 界面 | 门户一套网址 + 网关面板另一个网址/端口 | **一套界面**：网关原生面板内嵌在「运营后台 → 网关控制台」，也可用 `/dashboard` |
| 部署文件 | 多个 Dockerfile、多个 compose（主用/分离/纯网关） | **只有 `Dockerfile` + `docker-compose.yml`**，只有一个 `app` 服务 |
| 持久化目录 | 网关 `accounts/`、`usage/` 和门户 `data/` 分开挂卷 | 只有 `./runtime/` 一个目录挂到容器 `/data` |
| 配置与密钥 | 网关面板口令、门户 `gateway.panel_password` 要手工对齐 | 面板口令自动生成并持久化，同一进程内网关初始化与门户环境变量自动共用 |
| 用户调用地址 | 自计量和网关直调混用时 `/v1` 容易 503 或双计 | 8090 同端口的 `/v1` 就是统一自计量入口，无需配额外反代规则 |

---

## ✨ 功能特性

| 类别 | 能力 | 说明 |
|---|---|---|
| **网关内核（上游 v2.9.7）** | 多出口模型路由 | 聚合 WorkBuddy（国际版/国内版）、CodeArts、小浣熊 Raccoon；OpenAI Chat / Responses（及可选 Anthropic Messages） |
| | 多账号池与故障转移 | 账号池配额轮转、冷却切换、自动故障转移；网关凭证只从本地 `runtime/accounts` 读取 |
| | 代理与出口控制 | 账号独立 HTTP/SOCKS5 代理槽、设备指纹隔离、出口 realm 管理 |
| | 自动签到与福利任务 | 国内版成长任务与运营福利、国际版签到、CodeArts 自动签到（需真人操作的任务只提示） |
| **门户控制面** | 用户与认证 | 邮箱注册、邮箱 OTP 二次验证、可选 TOTP 两步验证、登录信任设备与 IP |
| | `sk-wb-` Key 管理 | 按用户开通、多 Key 创建/启停/轮换/删除、查看明文需 step-up 邮箱验证 |
| | 模型广场 | 网关模型目录自动同步到门户，按推理/视觉/工具调用能力筛选，一键复制模型 ID |
| | 用量与配额 | 积分账本、月度额度、30 天消耗曲线、按 Key/模型过滤的调用明细 |
| | 套餐与商业化 | Free/Plus/Pro/Ultra 套餐、加量包、兑换码、支付宝与知微支付模块（可配）、站点公告、邀请奖励 |
| | 运营后台 | 用户管理、模型管理、网关连接与连通性、渠道与回退池、支付管理、系统设置、邮件、SQLite 在线备份与恢复、审计日志 |
| **一体化自计量代理** | `/v1` 统一入口与计费 | 客户端把 Base URL 填成 `http://<host>:8090/v1`：门户先校验 Key、限流（RPM/TPM/TPD）和并发，再转内嵌网关并从响应 usage 记账扣积分 |

---

## 🏗️ 架构原理

```
客户端 / 浏览器
  │  只访问一个地址：http://<host>:8090
  ▼
┌─────────────────────────────────────────────────────────────────────┐
│  唯一进程：python run.py（Python 3.12）                             │
│                                                                     │
│  ┌─ EmbeddedGatewayRuntime（backend/wb_embedded.py）                 │
│  │   进程内初始化 wb_proxy 运行时：账号池/调度/模型目录/TLS 配置/后台任务│
│  │   ★ 不监听任何端口、不 fork 子进程                                  │
│  │   ★ 提供原生处理类 wb_proxy.Handler                                 │
│  │                                                                    │
│  └─ UnifiedHTTPServer（唯一 ThreadingHTTPServer，监听 8090）           │
│       入口处理器 UnifiedHandler 按规则分发：                          │
│       • 门户静态页与 /api/*（除 /api/external）→ 门户 Handler          │
│       • 外部用户 /v1/*（sk-wb- Key）→ 门户自计量代理                   │
│           └─ 内部回源 127.0.0.1:8090/v1/*（带每次启动随机的跳转令牌）  │
│                → 网关 Handler（同端口直达，不会递归回代理）            │
│       • 网关面板与原生路由 /dashboard、/settings、/accounts、/health…  │
│           以及原生面板带 X-Panel-Token 的 /v1/models → 网关 Handler    │
└─────────────────────────────────────────────────────────────────────┘
                          │
                          ▼
          持久化目录（宿主机 ./runtime ↔ 容器 /data）
          accounts/  portal/portal.db  outbox/  secrets/  usage/
```

更多底层细节（浅实例 `Handler` 状态隔离、跳转头防伪造、启动就绪门与停机清理顺序）见
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

---

## 🚀 快速开始

### 方式一：Docker Compose（一条命令，唯一方式）

要求：Docker Engine 20.10+ 与 Docker Compose v2（无需 buildx，纯 Python 镜像单阶段构建，十几秒即可构建完成）。

```bash
git clone https://github.com/superarmor998/WorkBuddy2API-Suite.git
cd WorkBuddy2API-Suite

cp .env.example .env      # 默认全空也能直接跑；按需填写端口或密码
docker compose up -d --build
```

启动完成后的唯一入口（默认）：

| 地址 | 用途 |
|---|---|
| `http://127.0.0.1:8090` | 平台主界面（用户前台 + 运营后台 + 内嵌网关控制台） |
| `http://127.0.0.1:8090/v1` | 给用户的 OpenAI 兼容 API Base URL（配合 `sk-wb-` Key） |
| `http://127.0.0.1:8090/dashboard` | 网关原生面板直达地址（与上面同一端口；也可直接在门户「运营后台 → 网关控制台」内嵌页操作） |
| `./runtime/` | 唯一宿主机持久化目录（映射容器 `/data`） |

### 方式二：本地源码直跑（无需 Docker）

要求：Python 3.9+（建议 3.12），无需 `pip install` 任何运行时依赖（网关只用标准库）。

```bash
# Windows：双击 start-suite.bat，或
python -X utf8 run.py

# Linux / macOS：
chmod +x start-suite.sh
./start-suite.sh
```

指定端口或数据目录：

```bash
python run.py --port 18090 --data-dir ./runtime
python run.py --check     # 只检查配置与目录，不启动
```

### 首次登录信息在哪看

1. **门户管理员**：
   - 如果在 `.env` 填了 `SUITE_ADMIN_PASSWORD`：用 `SUITE_ADMIN_EMAIL`（默认 `admin@portal.local`）和它登录。
   - 留空（默认）：自动生成初始密码写入 `runtime/portal/bootstrap-admin.txt`，并强制首次登录修改：
     ```bash
     cat runtime/portal/bootstrap-admin.txt
     ```
   - 邮箱验证码：默认邮件后端是 `file`，邮件落盘在 `runtime/outbox/*.txt`（内网开箱免配 SMTP）：
     ```bash
     ls -t runtime/outbox/ | head -1 | xargs -I{} cat runtime/outbox/{}
     ```
   - 公网使用请把 `SUITE_SMTP_BACKEND` 改为 `smtp`，在 `suite.json` 中填 SMTP 主机/账号并用环境变量 `WB_PORTAL_SMTP_PASSWORD` 提供授权码。

2. **网关原生面板口令**（内嵌页里导入账号时需要）：
   ```bash
   cat runtime/secrets/panel_password
   ```
   （若在 `.env` 里设了 `SUITE_PANEL_PASSWORD`，口令就是它。）

---

## 📋 使用流程

1. **启动服务**：`docker compose up -d --build`（或本地 `python run.py`）。
2. **进入主界面并登录管理员**：`http://<服务器>:8090`，从 outbox 或 SMTP 邮件拿验证码登录。
3. **配置模型账号池**：左栏进「运营后台 → 网关控制台 → 模型账号池」，这里直接显示内嵌网关的实时账号，可启停、测试、调权重（不需要面板口令）。
   - **第一次用 OAuth 网页登录导入新账号**：打开同一端口的 `http://<服务器>:8090/dashboard`（原生页首次 OAuth 流程入口），用网关面板口令（`runtime/secrets/panel_password` 或 `.env` 里的 `SUITE_PANEL_PASSWORD`）进入后完成账号登录导入；导完后回「模型账号池」即可全程在 Suite 原生页管理。
4. **勾选模型并自动上架**：进入「网关控制台 → 模型勾选与同步」，勾选要让用户看到的模型，点「**保存勾选并同步到模型广场**」——程序会同时写入网关模型限制和门户模型目录，用户侧「模型广场」立即更新，无需再手工跑同步。
5. **开通用户 Key 并调用模型**：在「账户中心」或注册普通用户拿到 `sk-wb-` Key；客户端配置：
   - **Base URL**：`http://<服务器>:8090/v1`（门户「接入指南」页自动展示正确地址和 Python/curl/Node 示例）
   - **API Key**：`sk-wb-...`
   - **Model**：模型广场里复制的模型 ID

---

## 🖥️ 界面预览

以下 15 张截图全部来自本项目在 `127.0.0.1` 上的 Docker 实测部署
（容器 `wb-suite`，`docker top` 实测只有 1 个 Python 进程，只发布 `18091->8090` 一个端口），无 mock。
截图时上游测试机原有账号令牌处于未就绪状态，模型广场展示网关目录模型；推理可用性以你导入的有效账号为准。

### 1. 首页

![首页](assets/01-home.png)

### 2. 登录与邮箱验证码

| 密码登录 | 邮箱 OTP |
|---|---|
| ![登录](assets/02-login.png) | ![OTP](assets/03-otp.png) |

### 3. 用户总览

![总览](assets/04-dashboard.png)

### 4. 模型广场与账户 Key 中心

| 模型广场 | 账户中心（已自动开通主 Key） |
|---|---|
| ![模型广场](assets/05-models.png) | ![账户中心](assets/06-account-keys.png) |

### 5. 用量洞察与套餐充值

| 用量洞察 | 套餐与充值 |
|---|---|
| ![用量](assets/07-usage.png) | ![套餐](assets/08-billing.png) |

### 6. 接入指南（自动生成的单端口 Base URL）

![接入指南](assets/09-docs.png)

### 7. 运营后台

| 运营概览 | 模型管理 |
|---|---|
| ![运营概览](assets/10-admin-overview.png) | ![模型管理](assets/11-admin-models.png) |

### 8. 原生一体化「网关控制台」（无 iframe，同一套界面）

门户「运营后台 → 网关控制台」由 4 个原生页面组成，外观与交互和门户完全同一套设计，前端只调用同源的 `/api/admin/gateway/*`（需要门户 admin 会话 + CSRF），由后端桥接进程内网关管理接口，网关面板令牌只留在后端、绝不传给浏览器。

**网关概览**（内嵌网关状态、账号就绪数、一键切换默认出口）：

![网关概览](assets/12-admin-gateway-overview.png)

**模型勾选与同步**（勾选网关可提供的模型，保存后自动写网关并触发门户模型同步）：

![模型勾选与同步](assets/13-admin-gateway-selection.png)

**模型账号池**（直接操作内嵌网关账号池的启停、连通测试、权重与删除）：

![模型账号池](assets/14-admin-gateway-accounts.png)

**网关参数**（可用性过滤、池隔离、协议入口与故障回退开关直写网关）：

![网关参数](assets/15-admin-gateway-settings.png)

---

## ⚙️ 配置与环境变量

完整说明见 **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)**。常用环境变量（写在 `.env`）：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `SUITE_PUBLISH_PORT` | `8090` | Docker 映射到宿主机的对外端口（只映射这一个端口） |
| `SUITE_PORT` | `8090` | 程序监听端口（本地直跑改端口用它） |
| `SUITE_PUBLIC_URL` | 空 | 对外访问地址（如 `http://192.168.1.10:8090` 或 `https://api.example.com`），填了开启严格 Host/Origin 校验 |
| `SUITE_OPEN_HOST` | `true` | 未填 `public_url` 时允许任意 Host（内网默认；公网建议填 `public_url`） |
| `SUITE_SITE_NAME` | `WorkBuddy2API-Suite` | 站点名称 |
| `SUITE_ADMIN_EMAIL` | `admin@portal.local` | 管理员邮箱 |
| `SUITE_ADMIN_PASSWORD` | 空（自动生成） | 管理员初始密码，不能与邮箱账号部分同名 |
| `SUITE_PANEL_PASSWORD` | 空（自动生成） | 网关原生面板口令（存于 `runtime/secrets/panel_password`） |
| `SUITE_SMTP_BACKEND` | `file` | `file`（验证码写 `runtime/outbox`）/ `smtp` / `console` |
| `WB_PORTAL_SMTP_PASSWORD` | 空 | SMTP 授权码 |

需要修改 SMTP 主机、注册默认额度、新模型是否默认上架等细项时，放一份 `suite.json`（参考 `config/suite.example.json`）
到 `/app/suite.json`（可挂载只读卷）或本地当前目录。注意 `host` / `port` 只有一个，没有网关独立端口配置。

---

## 🗂️ 仓库结构

```
├─ run.py                         # ★ 唯一启动入口（单进程：内嵌网关 + 门户 + 统一端口）
├─ Dockerfile                     # ★ 唯一 Dockerfile（单阶段 python:3.12-alpine，无 Go 编译）
├─ docker-compose.yml             # ★ 唯一 compose（只有一个 app 服务、只映射 8090 一个端口）
├─ start-suite.bat / .sh          # 本地免 Docker 启动脚本（直接调 run.py）
├─ VERSION                        # 1.0.0
├─ .env.example                   # 环境变量模板
├─ config/suite.example.json      # suite.json 配置模板
├─ suite/                         # 单进程融合层（纯标准库）
│  ├─ __main__.py                 # 支持 python -m suite
│  ├─ config.py                   # 单端口统一配置（load_config）
│  ├─ bootstrap.py                # 目录、持久化密钥、跳转令牌、门户内存配置生成
│  ├─ app.py                      # UnifiedHandler 路由分发 + UnifiedHTTPServer + SingleProcessApp 生命周期
│  ├─ healthcheck.py              # 同一端口上探测 /api/health 与 /health
│  └─ tests/
│     ├─ test_config.py           # 单端口配置与校验单测
│     ├─ test_bootstrap.py        # 单端口配置生成与秘密不落盘单测
│     └─ smoke_fusion.py          # 子进程跑 run.py 的单进程端到端测试（20 项断言）
├─ backend/                       # 网关 Python 运行时
│  ├─ wb_embedded.py              # ★ 新增：进程内网关运行时加载器（不开 socket、不启子进程）
│  ├─ wb_proxy.py                 # 上游网关主模块（含 wb_proxy.Handler 与运行时 bootstrap）
│  └─ wb_*.py                     # 上游网关其余模块（含集成补丁 wb_management_settings / wb_management_http）
├─ frontend/                      # 上游网关原生面板 dashboard.html 与 web/
├─ portal/
│  └─ wbportal/                   # 门户包（含 api.py / service.py 与原生后台桥接 gw_bridge.py）
│     └── web/                    # 门户前端（app.js 新增内嵌「网关控制台」页）
├─ gateway/                       # 上游 Go 源码（仅作上游参考保留，不参与一体化运行时与镜像构建）
├─ tools/wb-tls-bridge/           # 上游 uTLS 桥源码与第三方许可证文本
├─ tests/                         # 上游完整测试套件（531 个测试文件）
├─ assets/                        # README 的 15 张实测截图
├─ docs/
│  ├─ ARCHITECTURE.md             # 单进程路由与 Handler 隔离原理
│  ├─ CONFIGURATION.md            # 配置全参考
│  ├─ UPSTREAM_SYNC.md            # 上游同步指南
│  └─ upstream/                   # 上游 README/AGENTS/LICENSE/原配置归档
├─ UPSTREAM_BASE.md               # 精确基线 commit 与本地改动清单
├─ LICENSE / NOTICE / THIRD_PARTY_NOTICES.md
└─ .github/workflows/suite-tests.yml # CI（单测 + 单进程冒烟 + 上游回归）
```

---

## 🧩 集成时修掉的接口缝隙

除了把两个程序合并进一个进程和一个端口，源码级融合也修掉了两侧原版本之间实测存在的接口问题：

| # | 原问题 | 本仓库修复 |
|---|---|---|
| 1 | 门户渠道配置读写 `account_pool`，上游只有 `pool_separation_enabled` | 网关 `wb_management_settings.py` 双向映射，门户 `gateway.py` 兼容读取 |
| 2 | 统一模型映射只写映射不开上游 `unified_models_enabled` 开关，且小写 key 读回比对失败 | 门户 `save_unified_models` 同步开启开关并按小写 key 比较 |
| 3 | `/accounts` 只带面板令牌被上游二次鉴权挡成 401 | 网关 `_get_accounts` 改为面板令牌或 API Key 任一有效即放行 |
| 4 | `/accounts` 缺 `models` 和 `realm`，账号 `poolScope` 与门户 `scope` 字段不一致 | 网关补 `realm`/`models`，门户兼容 `poolScope` |
| 5 | 门户 realm 白名单缺上游支持的 `raccoon` | `config.py`、`gateway_admin.py` 加入 `raccoon` |
| 6 | 网关未保存勾选模型时门户把目录过滤成 0 个 | 门户 `_sync_models` 只在勾选非空时过滤 |
| 7 | 系统代理开启且未配内网绕过时，门户 `urllib` 把 `127.0.0.1` 管理请求发给代理导致 502 | 门户 `_raw` 对回环/私网强制 `ProxyHandler({})` 直连 |
| 8 | 同端口融合下：外部 `/v1` 代理回源可能递归回门户、原生面板 `/v1/models` 因面板令牌被剥离而 401 | 随机跳转令牌区分内外部回源（防递归且不可伪造）；`X-Panel-Token` 请求直达网关；原生管理页由 `/api/admin/gateway/*` 后端桥接 |

全部改动文件与原因明细见 [UPSTREAM_BASE.md](UPSTREAM_BASE.md)。

---

## 📡 API 摘要

**统一监听在唯一端口 `8090` 上：**

| 路径 | 处理方 | 说明 |
|---|---|---|
| `GET /v1/models` | 外部 `sk-wb` Key → 门户代理；带 `X-Panel-Token` → 网关 | OpenAI 模型列表 |
| `POST /v1/chat/completions` / `/v1/responses` / `/v1/messages` | 门户自计量代理 → 内嵌网关 | 模型调用（Bearer `sk-wb-...`） |
| `/api/auth/*`、`/api/me`、`/api/models`、`/api/keys/*`、`/api/usage*`、`/api/payment/*` | 门户 | 门户前台接口 |
| `/api/admin/*` | 门户（admin） | 运营后台接口 |
| `/dashboard`、`/panel/*`、`/settings*`、`/accounts*`、`/usage/*`、`/health`、`/realm` | 内嵌网关 | 网关原生面板与管理接口（同端口，面板口令换 `X-Panel-Token`） |

---

## ✅ 测试与 CI

本地验证命令：

```bash
# 1. 配置与装配单测
python -m unittest suite.tests.test_config suite.tests.test_bootstrap -v

# 2. 单进程端到端冒烟（独立子进程运行 run.py）
python -X utf8 suite/tests/smoke_fusion.py

# 3. 上游回归（settings / accounts）
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```

本版本实测结果：

- 融合单测：**4 passed, 0 failed**。
- 单进程冒烟：**20 项断言全部 PASS**，关键证据：
  - 独立子进程 `run.py` 只监听一个端口，网关 `/health`、`/dashboard`、`/settings`、`/accounts` 与门户 `/api/*` 同端口同时 200；
  - 原生面板带 `X-Panel-Token` 调 `/v1/models` 直达网关返回 200；
  - 用户 `sk-wb-` Key 经同端口自计量代理访问 `/v1/models` 返回 200 无递归；
  - 伪造 `X-Suite-Internal-Hop` 头 + 错误 Key 仍返回 **401**（绕不过门户）；
  - 发送停机信号后**进程以退出码 0 干净退出，唯一监听端口完全释放**。
- 上游回归：`settings` **10 passed**、`accounts` **7 passed**（含 JS），0 failed 0 skipped。
- 220 Docker 实测：`docker compose up -d --build` 后容器 `healthy`，`docker top` 仅 **1 个** Python 进程，
  端口仅 **`18091->8090` 一个映射**，`/api/health`、网关 `/health`、`/dashboard` 全在同端口 200。

---

## 🔒 安全设计

- **端口收敛**：只监听一个端口；没有第二个管理端口暴露风险。网关敏感路由仍由网关自身 `X-Panel-Token` 鉴权保护。
- **秘密不落盘**：网关面板口令、TOTP 密钥、门户会话密钥管理遵循各自安全机制；内部跳转令牌每次启动随机生成，只在内存/环境变量中，配置文件（0600）里不含任何口令或跳转令牌。
- **不可绕过计量**：外部客户端自带的 `X-Suite-Internal-Hop` 不会进入上游（代理白名单剥离 + 令牌不匹配），伪造跳转头会被打回门户鉴权。
- **口令与 Key**：scrypt 密码哈希、PBKDF2 网关面板口令哈希、用户 `sk-wb-` Key 只存摘要、敏感操作邮箱 step-up、可选 TOTP。
- **回环不走代理**：内部管理 HTTP 强制直连 `127.0.0.1`，不受宿主机系统代理配置干扰。
- **停机彻底**：不残留子进程或孤儿监听 socket（上游原有看板里的「关闭网关」按钮在本模式下只清理内部会话或按上游接口提示，主服务生命周期由 `docker stop` / 进程信号统一管理）。

---

## 📌 已知边界

- **运行时引擎**：进程内内嵌的是网关 Python 引擎（原生稳定推荐），一体化镜像不编译 Go 二进制（`gateway/` 源码保留仅供参考）；出站 TLS 指纹在 `auto` 下回退使用 Python/OpenSSL。如果强依赖 uTLS 指纹桥二进制，本项目一体化单进程模式默认不启用它。
- **面板「关闭网关」类按钮**：原生面板底部的「关闭网关」设计目标是独立网关进程，单进程融合下请勿用它试图关停整个站点；停站点用 `docker compose stop` 或 Ctrl+C。
- **账号可用性取决于上游凭证**：如果导入的账号令牌过期或被上游风控，`/health` 中 `accounts_ready` 为 0，模型广场仍能展示目录，但实际推理会报错。请在内嵌「网关控制台 → 账号」里检查账号健康状态。
- **网关 `api_keys` 非空后全局 `launcher_key` 失效于推理**：上游网关规则如此——一旦 `api_keys` 列表非空，全局 `launcher_key` 不再作为推理 Key 使用。统一用门户签发的 `sk-wb-` Key。
- **升级方式**：`git pull` 后重新 `docker compose up -d --build`，数据保留在 `./runtime`。不用 Watchtower 替换进程内文件树。

---

## 🔗 上游基线与许可

- 网关上游：`https://github.com/niyouqianma/workbuddy2api-hub`（commit `680b7031442a3c7b1e5cca764486390d1fd4bf1a`，v2.9.7，MIT；上游 README 说明其为 `ardeyouxipianyi/workbuddy2api-hub` 原作者继续维护版本）。
- 门户上游：`https://github.com/superarmor998/Workbuddy2API-Hub-Portal`（v0.1.0 源码融合，MIT）。
- 本仓库以 [MIT](LICENSE) 开源；上游 LICENSE 原文见 [docs/upstream/LICENSE-gateway](docs/upstream/LICENSE-gateway)，
  第三方许可证说明见 [NOTICE](NOTICE) 与 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- 同步上游时请先阅读 [UPSTREAM_BASE.md](UPSTREAM_BASE.md) 和 [docs/UPSTREAM_SYNC.md](docs/UPSTREAM_SYNC.md)，
  保持单进程、单端口、单套部署文件的架构红线。

---

## ⚠️ 免责声明

本软件仅用于个人学习、协议研究以及你本人拥有处置权的环境与账号。

- **处置权自担**：导入任何账号前请确认你拥有该账号与主机的合法处置权限。
- **风险自负**：非官方接口与客户端存在限流、风控或封禁风险，请勿使用主账号、勿共享或转售。因使用本软件产生的一切后果由使用者自行承担。
- **支付模块**：支付对接代码在接入真实资金前请自行完成合规与安全评估。
