# 🧩 WorkBuddy2API-Hub · 基座增强版（网关基座 + 门户模块）

[简体中文](README.md) · [English](README_EN.md)

<p>
  <img alt="base" src="https://img.shields.io/badge/base-WorkBuddy2API--Hub%20v2.9.7-5b45e0">
  <img alt="port" src="https://img.shields.io/badge/port-8788%20(same%20port)-2496ED">
  <img alt="python" src="https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white">
  <img alt="module" src="https://img.shields.io/badge/plugin-in--process%20modules-success">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-blue">
  <img alt="ci" src="https://github.com/superarmor998/WorkBuddy2API-Suite/actions/workflows/suite-tests.yml/badge.svg">
</p>

**以 `workbuddy2api-hub` 网关为基座，把用户门户功能作为模块添加进去。**

这次架构彻底摆正了主次关系：

- **基座就是上游 `workbuddy2api-hub` 原版**：上游原生启动器 `wb_upgrade.py` / `docker-entrypoint.sh`、原生端口 **8788**、原生首页 `dashboard.html`（WorkBuddy 原生紫色控制台）、原生 `/v1` 数据面、原生 `accounts/` 和 `usage/` 目录、uTLS 指纹桥和双引擎构建——全部保持上游原样。
- **你的门户功能作为模块挂载到基座进程和同一个端口上**（代码全部在 `modules/` 目录）：新增了 `/portal` 用户门户与运营后台页面、挂载在 `/api/*` 上的模块接口，并在基座原生首页右下角加了一个通往模块的「**用户门户 / 运营模块 →**」按钮。
- **不抢基座任何核心路由**：`/v1` 模型调用完全由基座原生处理；模块签发的 `sk-wb-` Key 通过基座 `api_keys` 下发后，用户直接调用基座原生 `/v1` 接口，基座自己鉴权、限并发和执行推理。

![基座原生控制台与模块入口](assets/01-base-native-dashboard.png)

> 上图就是上游网关**原生首页**（默认面板口令 `admin`，上游原版可改），右下角紫色胶囊按钮「用户门户 / 运营模块 →」是模块注入的唯一入口。点它就在同一端口的 `/portal` 打开你的门户功能模块。

> **风险提示**：上游网关 README 明确提示自 2026-10-23 起官方收紧非官方客户端拦截。本项目仅供协议学习与个人自用，请优先使用官方客户端，勿用主账号、勿共享或转售。只导入你本人拥有处置权的账号。

---

## 📑 目录

- [基座与模块怎么分工](#-基座与模块怎么分工)
- [架构与路由分配](#-架构与路由分配)
- [快速开始](#-快速开始)
- [默认账号与密码在哪看](#-默认账号与密码在哪看)
- [模块添加了哪些功能](#-模块添加了哪些功能)
- [界面预览](#-界面预览)
- [配置说明](#-配置说明)
- [仓库结构与基座改动](#-仓库结构与基座改动)
- [测试与 CI](#-测试与-ci)
- [已知边界](#-已知边界)
- [上游同步与许可证](#-上游同步与许可证)
- [免责声明](#-免责声明)

---

## 🧭 基座与模块怎么分工

| 对比项 | 基座（上游 workbuddy2api-hub） | 挂载的用户功能模块（本仓库新增） |
|---|---|---|
| 代码位置 | `backend/`、`frontend/`、`gateway/`、`tools/` | `modules/`（`bridge.py` + `modules/wbportal/`） |
| 启动方式 | 上游原版 `docker-entrypoint.sh` → `wb_upgrade.py` → `wb_proxy.py`；本地用上游 `start-wb-proxy.*` | 不单独启动：基座 `wb_proxy.py` 启动时自动加载模块挂钩 |
| 监听端口 | 基座端口，默认 **8788** | 不监听任何端口，直接挂在基座 HTTP 服务上 |
| 首页 `/` | 上游原生 `dashboard.html`（WorkBuddy 原生面板） | 仅在 HTML 响应尾部加一个 `/portal` 入口按钮（不改源文件） |
| 数据面 `/v1/*` | **基座原生处理**（支持 OpenAI Chat/Responses、Anthropic Messages 等） | **完全不接管 `/v1`** |
| 基座管理接口 | `/panel/*`、`/settings*`、`/accounts*`、`/usage/*`、`/health` 全归基座 | 通过基座回环地址调用基座已有接口同步 Key、模型和用量 |
| 账号与用量目录 | `./accounts`、`./usage`（与上游完全一致） | 独立放 `./portal-data`（模块 SQLite、邮件文件、备份，不混进基座目录） |
| 新增页面 | — | `/portal`（用户注册登录、自助 Key、模型广场、用量、套餐充值、运营后台） |
| 新增 API | 仅保留基座自己的 `/api/external/*` | `/api/*`（除 `/api/external/*`），由模块业务层处理 |

---

## 🏗️ 架构与路由分配

```
浏览器 / 客户端
  │  只访问基座的一个端口（默认 8788）
  ▼
┌────────────────────────────────────────────────────────────────────┐
│  基座：上游 WorkBuddy2API-Hub 网关进程（wb_proxy.py / 默认 Python 引擎）│
│  ├─ uTLS 指纹桥子进程（上游原生，内网随机回环端口）                   │
│  ├─ 原生账号池 / 调度器 / 代理槽 / 设置                               │
│  │                                                                 │
│  └─ GatewayServer（基座原生监听 :8788）                              │
│       Handler = ModuleGatewayHandler（继承上游原生 Handler）          │
│         ├─ / 、/dashboard、/ui    → 基座原生 HTML + 注入模块按钮       │
│         ├─ /v1/*                 → 基座原生推理数据面（不经过模块）    │
│         ├─ /settings /panel 等    → 基座原生管理面                    │
│         ├─ /api/external/*       → 基座原生外部接口                   │
│         │                                                          │
│         ├─ /portal 与 /portal-assets/* → 模块前端静态资源              │
│         └─ /api/*（非 external）      → 模块 wbportal.Api 处理         │
└────────────────────────────────────────────────────────────────────┘
           ▲                              │
           │  用户拿模块签发的 sk-wb- Key   │ 模块内部回环 127.0.0.1:8788
           │  直接调基座 /v1/*             │ ① /settings/save 下发 Key（upsert）
           └──────────────────────────────┤ ② /usage/recent 拉取用量入账
                                          │ ③ /v1/models + model-selection 同步模型
                                          ▼
```

详细的路由表、浅实例状态隔离（`_headers_buffer` 清理、非 GET 关连接防残留）、初始化顺序（先装 BackupManager 门禁再启动后台循环）见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

---

## 🚀 快速开始

### 方式一：Docker Compose（基座单服务，一条命令）

要求：Docker Engine 20.10+ 与 Docker Compose v2（无需 buildx；兼容有/无 buildx 的 builder）。

```bash
git clone https://github.com/superarmor998/WorkBuddy2API-Suite.git
cd WorkBuddy2API-Suite

cp .env.example .env       # 默认配置开箱可用
docker compose up -d --build
# 国内网络构建慢时默认 .env 已带 GOPROXY=https://goproxy.cn,direct
```

部署完就一个容器 `wb-proxy-suite`（compose 服务名 `wb-proxy`，与上游一致），只映射一个端口（默认 `8788`）：

| 入口 | 默认地址 | 说明 |
|---|---|---|
| **基座原生控制台（首页）** | `http://127.0.0.1:8788/` | 上游原版面板；右下角有「用户门户 / 运营模块 →」按钮 |
| **用户门户与运营模块** | `http://127.0.0.1:8788/portal` | 也可点首页右下角按钮进入 |
| **模型 API Base URL** | `http://127.0.0.1:8788/v1` | 基座原生 `/v1` 接口（模块签发的 Key 直接可用） |

### 方式二：本地直接跑上游网关（无需 Docker）

用上游原生的启动脚本或启动器，模块挂钩在 `wb_proxy.py` 内自动生效：

```bash
# Windows：双击上游原版启动脚本（根目录原文件）
start-wb-proxy.bat

# Linux / macOS：
./start-wb-proxy.sh

# 或直接调上游启动器（默认端口 8788）：
python -X utf8 backend/wb_upgrade.py --accounts-dir ./accounts --usage-dir ./usage
```

访问 `http://127.0.0.1:8788/`（基座原生首页）和 `http://127.0.0.1:8788/portal`（模块页面）。
本地运行时模块数据默认存到 `./portal-data/`，基座账号与用量仍在 `./accounts` 与 `./usage`（与上游源码运行习惯一致；如上游脚本使用 `data/` 子目录，以基座自身日志输出的 store 路径为准）。

### 导入模型账号

在基座原生面板 `http://127.0.0.1:8788/` 登录（上游默认口令 `admin`），在「账号」页导入/登录你自己的 WorkBuddy 账号——这一步与纯上游网关完全一样。导完后模块的「模型广场」会自动同步基座模型目录。

---

## 🔑 默认账号与密码在哪看

注意本项目有**两套独立的登录体系**，互不替代：

| 登录体系 | 默认账号 / 口令 | 怎么查 |
|---|---|---|
| **基座原生面板**（`/` 或内嵌提示处） | 口令默认上游的 **`admin`**（若在 `.env` 设了口令或之前预设过则以那个为准） | 在 `.env` 里查 `WB_PANEL_PASSWORD`；或在服务器上 `<账号目录>/settings.json` 看是否默认（不要改库文件，直接页面改密后同步 `.env`） |
| **模块管理员**（`/portal` 登录页） | 邮箱默认 `admin@portal.local`；密码来自 `.env` 的 `WB_MODULE_ADMIN_PASSWORD` | 若 `.env` 留空：自动生成，查看 `cat portal-data/bootstrap-admin.txt`（首登强制改密） |
| **模块登录邮箱验证码** | 默认发信后端 `file` | `ls -t portal-data/outbox/ \| head -1 \| xargs -I{} cat portal-data/outbox/{}`（Windows PowerShell 看 `portal-data\outbox` 里最新 `.txt`） |

**改了基座面板口令后记得同步一件事**：把 `.env` 里的 `WB_PANEL_PASSWORD` 改成同一个新口令，执行 `docker compose up -d` 重启。否则模块后台同步 Key 到基座时会被基座判 401（模块用户登录和 `/portal` 页面浏览本身不受影响）。

---

## ✨ 模块添加了哪些功能

以下是你的门户功能模块（挂载在 `/portal` + `/api/*`）为基座补充的能力：

| 模块功能 | 说明 |
|---|---|
| 👤 **用户注册与登录** | 邮箱注册 + 邮箱 OTP 验证、密码 + 邮箱 OTP 二次登录、可选 TOTP 两步验证、登录信任设备/IP |
| 🔑 **自助 API Key** | 每个用户独立开通 `sk-wb-` Key，支持多 Key 创建、启停、轮换、删除、查看明文（需 step-up 邮箱验证，每日限额） |
| 🔗 **与基座 Key 打通** | 模块签发的 `sk-wb-` Key 自动通过基座 `/settings/save`（upsert，`deleted_api_key_ids: []`）写入基座 `api_keys`，基座原生 `/v1` 直接认可 |
| 🏪 **模型广场** | 从基座 `/v1/models` + 勾选清单同步模型目录，按推理/视觉/工具调用筛选、一键复制模型 ID；管理员可设档位与上下架 |
| 📊 **用量洞察** | 用户维度的积分消耗、月度额度、30 天曲线、调用明细（通过基座 `/usage/recent` 定时归集到用户名下） |
| 💳 **套餐与充值** | Free / Plus / Pro / Ultra 套餐、加量包、兑换码、支付宝与知微支付通道代码模块（按需启用） |
| 🎁 **邀请与公告** | 邀请码、首次成功调用奖励、站点公告展示 |
| 🛠️ **运营后台** | 用户管理、模型管理、网关连接（连的就是同一个基座）、渠道配置、回退池、支付订单/通道、兑换码、系统设置、SQLite 备份与恢复、审计日志 |
| 🧭 **网关控制台页** | 模块后台「网关控制台」提供网关概览、模型账号池管理、模型勾选同步与常用参数页（通过后端 `gw_bridge` 调基座管理接口，面板令牌只留在后端） |

基座本身的功能（多账号池、出口隔离、代理槽、签到福利任务、uTLS 指纹桥、原生模型目录与看板、Python/Go 双引擎源码）原封不动全部保留。

---

## 🖥️ 界面预览

以下 9 张截图来自 `127.0.0.1` 上的 Docker 实测部署（基座容器端口 `8788` 映射宿主机 `18088`，模块挂在同一端口）。截图时上游测试机导入的账号令牌处于异常/停用状态，模型广场展示网关目录模型。

### 1. 基座原生首页（上游原版 WorkBuddy 控制台 + 右下角模块入口按钮）

![基座原生首页](assets/01-base-native-dashboard.png)

### 2. 点击入口按钮打开的模块落地页（`/portal`）

![模块落地页](assets/02-module-landing.png)

### 3. 模块登录页与登录后总览（`/portal#/dashboard`）

| 模块登录页 | 模块用户总览 |
|---|---|
| ![模块登录](assets/03-module-login.png) | ![模块总览](assets/04-module-dashboard.png) |

### 4. 模块模型广场、账户 Key 与套餐

| 模型广场（同步自基座） | 账户中心 Key | 套餐与充值 |
|---|---|---|
| ![模型广场](assets/05-module-models.png) | ![账户中心](assets/06-module-account-keys.png) | ![套餐](assets/07-module-billing.png) |

### 5. 模块运营后台

| 模块运营概览 | 模块用户管理 |
|---|---|
| ![运营概览](assets/08-module-admin-overview.png) | ![用户管理](assets/09-module-admin-users.png) |

---

## ⚙️ 配置说明

完整环境变量表见 [docs/CONFIGURATION.md](docs/CONFIGURATION.md)。`.env` 中最常用的几项：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PUBLISH_PORT` | `8788` | 基座对外端口（容器内基座固定 8788） |
| `WB_GATEWAY_ENGINE` | `python` | 基座引擎；`python` 时模块进程内挂载（`go` 原生模式不挂载模块，见已知边界） |
| `WB_PANEL_PASSWORD` | `admin`（模块兜底） | 基座面板口令，改基座面板密码后同步改这里 |
| `WB_MODULE_ADMIN_EMAIL` | `admin@portal.local` | 模块管理员邮箱 |
| `WB_MODULE_ADMIN_PASSWORD` | 空（自动生成） | 模块管理员初始密码 |
| `WB_MODULE_PUBLIC_URL` | 空 | 留空时模块按请求 Host 自动推导（IP 和域名访问都方便）；填固定域名时开启严格 Host/Origin 校验 |
| `WB_MODULE_SMTP_BACKEND` | `file` | `file`（验证码写 `portal-data/outbox`）/ `smtp` / `console` |
| `WB_PORTAL_SMTP_PASSWORD` | 空 | SMTP 授权码 |

---

## 🗂️ 仓库结构与基座改动

```
├─ Dockerfile                     # 上游原版 Dockerfile + 一行 COPY modules/ + Go 构建 GOPROXY/旧 builder 兼容参数
├─ docker-entrypoint.sh           # 上游原版入口脚本（未改）
├─ docker-compose.yml             # 上游原版单服务 wb-proxy（端口 8788），加模块数据卷与 WB_MODULE_* 环境变量
├─ start-wb-proxy.bat / .sh 等    # 上游原版本地启动脚本（原样可用，自动挂模块）
├─ backend/
│  ├─ wb_proxy.py                 # 上游原版 + 末尾一处可选挂钩 _install_optional_modules()（无 modules/ 时等同纯上游）
│  ├─ wb_management_settings.py   # 本地小补丁：account_pool 与 pool_separation_enabled 兼容映射
│  └─ wb_management_http.py       # 本地小补丁：/accounts 纯面板令牌可用并补 realm/models 字段
├─ frontend/                      # 上游原版面板与静态文件（未改）
├─ gateway/                       # 上游原版 Go 网关源码（未改）
├─ tools/                         # 上游原版工具与 uTLS 桥源码（未改）
├─ modules/                       # ★ 用户添加的功能模块（全部是新增文件）
│  ├─ bridge.py                   #   模块挂载桥：Handler 包装、/portal 与 /api 路由、入口按钮注入、后台初始化
│  ├─ config.example.json         #   模块配置样例说明
│  ├─ wbportal/                   #   门户业务模块包（36 个模块 + 前端 web/）
│  └─ tests/                      #   模块单测与「基座+模块」端到端冒烟测试
├─ tests/                         # 上游完整测试套件（未改，直接可跑）
├─ assets/                        # README 的 9 张实测截图
├─ docs/                          # 架构、配置、上游同步指南与上游原文归档
├─ UPSTREAM_BASE.md               # 基线 commit 与全部本地改动明细
└─ .github/workflows/suite-tests.yml # CI
```

**只给基座打了 4 处极小改动**（见 [UPSTREAM_BASE.md](UPSTREAM_BASE.md)），除此之外基座目录与上游 `workbuddy2api-hub` 一致。如果把 `modules/` 目录删掉（或设环境变量 `WB_SUITE_SKIP_MODULES=1`），基座行为和纯上游网关完全一致。

---

## ✅ 测试与 CI

```bash
# 1. 模块配置单测
python -m unittest modules.tests.test_bridge -v

# 2. 基座+模块端到端冒烟：启动的是上游原生 wb_upgrade.py，不是自定义服务
python -X utf8 modules/tests/smoke_module_mount.py

# 3. 上游基座回归
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```

本版本实测结果：

- 模块单测：通过。
- 基座+模块冒烟：**15 项断言全 PASS**，覆盖：
  - 上游 `wb_upgrade.py` 启动在单一端口就绪；基座首页保持原生 `panelPwdInput` 面板并含 `href="/portal"` 注入按钮；
  - `/portal` 与 `/portal-assets/app.js` 同端口正常加载；`/api/public/config` 返回模块配置且模型 Base URL 指向同端口基座 `/v1`；
  - 基座自身 `/api/external/*` 未被模块抢占；
  - 模块 OTP 登录、step-up 建 `sk-wb-` Key，**直接调基座原生 `/v1/models` 返回 200** 且 Key 真实写入基座 `api_keys`；
  - 全部运行日志无 `closed database` 异常；停机后端口释放无孤儿进程。
- 并发回归实测：浏览器同页 30 个并发模块 API 请求全部返回合法 JSON（验证 `_headers_buffer` 隔离修复）。
- 上游回归：`settings` 10 项、`accounts` 7 项（含 JS）0 failed 0 skipped（与上游一致，推送后 CI 自动复核）。

---

## 📌 已知边界

- **基座引擎默认 `python`**：模块作为 Python 模块挂在基座 Python `Handler` 上，仅支持基座 `python` 主引擎挂载。若把 `WB_GATEWAY_ENGINE` 切到 `go`（Go 原生对外服务），基座网关照常运行，但进程内 Python 模块不会挂载（模块接口返回 404/原生网关响应）。默认 `.env` 已设为 `python`。
- **用量数据更新有分钟级延迟**：模块用 `usage.source="http"` 从基座 `/usage/recent` 按 `usage.poll_seconds`（默认 60 秒）拉取入账。因此用户调完模型后，**基座原生「用量」页立刻可见**，而模块「总览 / 用量洞察」的积分扣减最多延迟约一分钟刷新（单次模型调用鉴权和执行都在基座，不受此影响）。接口窗口受网关 `recent_max_rows` 限制，调用量极大时需缩小同步周期或改造拉取策略。
- **两套账号体系**：基座原生面板口令（管理网关）与模块管理员账号（管理用户/套餐/运营）是两套独立登录，密码各管各的；只需注意基座改面板口令后同步 `WB_PANEL_PASSWORD` 给模块连接用。
- **基座 `api_keys` 非空后全局 launcher_key 失效于推理**：上游网关规则——模块下发用户 Key 后，基座 `api_keys` 非空，基座启动时的 `launcher_key` 不再作为推理 Key 使用，请统一用模块签发的 `sk-wb-` Key。
- **原生面板的「关闭网关」按钮**：与上游一致作用于基座进程，容器内配置了 `restart: unless-stopped`，点击关闭后 Docker 会自动重启基座容器。
- **模块数据独立目录**：模块数据库在 `portal-data/`，备份功能备份的是模块库，不包含基座 `accounts/` 账号凭证；基座数据请按上游方式备份 `accounts/` 和 `usage/`。

---

## 🔗 上游同步与许可证

- **基座上游**：`https://github.com/niyouqianma/workbuddy2api-hub`（commit `680b7031442a3c7b1e5cca764486390d1fd4bf1a`，v2.9.7，MIT；上游 README 说明其为 `ardeyouxipianyi/workbuddy2api-hub` 原作者继续维护版本）。上游原 README 与 LICENSE 保存在 `docs/upstream/`。
- **模块来源**：`https://github.com/superarmor998/Workbuddy2API-Hub-Portal`（v0.1.0 源码抽取为 `modules/wbportal` 模块，MIT）。
- 同步上游网关只需更新基座目录并保留 4 处小改动与 `modules/` 挂载，步骤见 [docs/UPSTREAM_SYNC.md](docs/UPSTREAM_SYNC.md)。
- 本仓库以 [MIT](LICENSE) 开源；第三方组件许可证见 [NOTICE](NOTICE) 与 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## ⚠️ 免责声明

本软件仅用于个人学习、协议研究以及你本人拥有处置权的环境与账号。

- **处置权自担**：导入任何账号前请确认你拥有该账号与主机的合法处置权限。
- **风险自负**：非官方接口与客户端存在限流、风控或封禁风险，请勿使用主账号、勿共享或转售。因使用本软件产生的一切后果由使用者自行承担。
- **支付模块**：支付对接代码在接入真实资金前请自行完成合规与安全评估。
