# 🧩 WorkBuddy2API-Hub · 基座集成版（网关 + 管理端 + 用户端一体化）

[简体中文](README.md) · [English](README_EN.md)

<p>
  <img alt="base" src="https://img.shields.io/badge/base-WorkBuddy2API--Hub%20v2.9.7-5b45e0">
  <img alt="ui" src="https://img.shields.io/badge/UI-原生面板内集成-purple">
  <img alt="port" src="https://img.shields.io/badge/port-8788%20(single)-2496ED">
  <img alt="python" src="https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-blue">
  <img alt="ci" src="https://github.com/superarmor998/WorkBuddy2API-Suite/actions/workflows/suite-tests.yml/badge.svg">
</p>

**以上游 `workbuddy2api-hub` 为唯一基座，把你的门户业务模块同时集成出「管理端页签」和「用户端自助工作台」，跑在同一个进程、同一个端口、同一套原生紫色视觉体系里。**

- **管理端**：打开 `/` 用基座面板密码登录 → 进入上游原版紫色 `dashboard.html`，左侧多了「用户与运营」4 个原生页签（用户管理、模型广场、套餐与兑换、运营后台），左下角「关闭网关」上方新增了原生「退出登录」按钮（清除面板令牌并返回登录框）。
- **用户端**：打开 `/`（未登录状态下）的原生登录卡片里就有「**我是用户 · 邮箱登录 / 注册**」入口；点击后在同一张登录卡里切换为邮箱注册/登录（收邮箱验证码），登录成功直接在当前页面展开**用户自助工作台**（总览、我的 Key、模型广场、用量明细、套餐与兑换、账户中心）。
- **没有任何独立跳转站、没有 iframe、没有双进程多端口**：用户端和管理端都在基座 `8788` 端口的 `/` 文档里渲染，界面使用上游原生的 CSS 变量与组件样式。

> **风险提示**：上游网关 README 明确提示官方对非官方客户端有拦截风险。本项目仅供协议学习与个人自用，优先使用官方客户端，勿用主账号、勿共享或转售。只导入你本人拥有处置权的账号。

---

## 📑 目录

- [基座、管理端、用户端怎么共存](#-基座管理端用户端怎么共存)
- [用户端页面（新增）](#-用户端页面)
- [管理端新增的原生页签](#-管理端新增的原生页签)
- [快速开始](#-快速开始)
- [账号与密码/验证码在哪查](#-账号与密码验证码在哪查)
- [架构与安全设计](#-架构与安全设计)
- [界面预览](#-界面预览)
- [配置项](#-配置项)
- [仓库改动范围](#-仓库改动范围)
- [测试与 CI](#-测试与-ci)
- [已知边界](#-已知边界)
- [上游同步与许可证](#-上游同步与许可证)

---

## 🧭 基座、管理端、用户端怎么共存

| 角色 | 入口地址 | 登录凭据 | 看到什么 |
|---|---|---|---|
| **网关管理员** | `http://<host>:8788/` | 基座面板口令（上游默认 `admin`） | 上游原版紫色面板全部 11 个原生页签 + 新增「用户与运营」4 个管理页签（同一会话，不二次登录）；左下角「退出登录」退出面板 |
| **终端用户（客户）** | `http://<host>:8788/`（点登录卡上的「我是用户 · 邮箱登录 / 注册」），或收藏直达 `http://<host>:8788/?user=1` | 用户自己的邮箱 + 密码 + 邮箱验证码（独立用户会话 Cookie） | 原生紫色「用户中心」工作台：总览、我的 Key、模型广场、用量明细、套餐与兑换、账户中心 |
| **程序调用方** | `http://<host>:8788/v1` | 用户工作台自助获取的 `sk-wb-` Key | **100% 基座原生推理数据面**（OpenAI Chat/Responses、Anthropic Messages 等） |

基座自身的启动方式、账号池目录 `./accounts`、用量目录 `./usage`、`uTLS` 指纹桥、原生 `dashboard.html` 全部保留上游形态。

---

## 👤 用户端页面

用户端不是另开一个项目或另开一个端口，而是直接挂在基座原生登录闸门（`#panelGate`）里：

1. **登录卡双角色切换**：未登录访问 `/` 时，上游登录框底部多了一颗「我是用户 · 邮箱登录 / 注册」按钮。点它就在原卡片里切换成「邮箱登录 / 注册新账号」两个标签，也可以一键「返回面板管理员登录」。
2. **邮箱注册**：填邮箱、设密码（可填邀请码）→ 点「发送注册验证码」→ 输 6 位邮箱码 → 「完成注册并进入用户中心」。注册成功直接登录，并**一次性展示明文 `sk-wb-` 初始 Key**（带「复制 Key」和「我已保存，收起」按钮）。
3. **邮箱登录**：填邮箱 + 密码 → 点「获取邮箱验证码」（可信回环来源按模块安全策略可免验证码直登，外网来源发 6 位验证码）→ 输码登录。
4. **登录后的用户工作台（6 个板块）**：
   - **总览**：当前套餐、Key 数量、账户邮箱、接口 Base URL 展示与一键复制、curl 接入示例；
   - **我的 Key**：自助新建多把 `sk-wb-` Key（邮箱二次验证后创建并同步基座 `api_keys`）、补开默认主 Key、启停 Key；
   - **模型广场**：按当前用户套餐档位过滤后的可用模型目录（推理/视觉/工具徽标、上下文长度、复制模型 ID、复制 Base URL）；
   - **用量明细**：本月请求数、积分消耗、Token 统计、最近调用记录与按模型汇总；
   - **套餐与兑换**：输入兑换码立即充值积分/兑换权益、查看可购买套餐与产品、下单与查看我的订单；
   - **账户中心**：查看账户资料、修改登录密码（当前密码 + 邮箱二次验证，改完自动退出重登）、退出登录。
5. **会话安全**：登录态使用模块原生 `HttpOnly`、`SameSite=Lax` 会话 Cookie（`wb_portal_sid`）；所有用户写请求强制校验 `X-CSRF-Token` 与 `Origin`/`Sec-Fetch-Site`（缺令牌返回 403、跨站 Origin 返回 403，均已写入冒烟断言）；退出登录后服务端会话立即作废。

---

## 🛠️ 管理端新增的原生页签

管理员用基座面板密码登录 `/` 后，左侧「用户与运营」分组提供：

| 页签 | 标签 ID | 功能 |
|---|---|---|
| **用户管理** | `modUsers` | 用户统计、表单新建用户（自动下发 Key 到基座）、下拉改套餐（free/plus/pro/ultra）、启用/停用、重置密码 |
| **模型广场** | `modModels` | 基座同步模型列表、在线改模型档位、开放/隐藏、关键词过滤、一键从基座重新同步 |
| **套餐与兑换** | `modPlans` | 套餐月度额度与并发在线编辑、积分兑换码批量生成（明文一次性展示）与启停 |
| **运营后台** | `modOps` | 基座管理面连接状态、号池就绪账号统计、立即同步用量、公告发布与上下线、审计日志 |

---

## 🚀 快速开始

### 方式一：Docker Compose（一条命令）

```bash
git clone https://github.com/superarmor998/WorkBuddy2API-Suite.git
cd WorkBuddy2API-Suite
cp .env.example .env
docker compose up -d --build
```

部署后只有一个容器、一个对外端口（默认 `8788`）：

- 统一地址：`http://127.0.0.1:8788/`（管理员登录面板密码 / 用户点「我是用户」进用户中心）
- 用户端书签直达（自动弹出用户登录卡或恢复已登录用户工作台）：`http://127.0.0.1:8788/?user=1`
- 模型 API Base URL：`http://127.0.0.1:8788/v1`

### 方式二：本地直接跑上游启动脚本（无需 Docker）

```bash
start-wb-proxy.bat      # Windows
./start-wb-proxy.sh     # Linux / macOS
# 或：python -X utf8 backend/wb_upgrade.py --accounts-dir ./accounts --usage-dir ./usage
```

模块随 `wb_proxy.py` 自动挂载，模块独立数据库默认在 `./portal-data/portal.db`。

### 导入模型账号

管理员登录 `http://127.0.0.1:8788/`（面板密码）在原生「账号」页导入你自己的 WorkBuddy 账号（与纯上游完全相同）。模型目录会自动同步到模块并出现在用户端「模型广场」。

---

## 🔑 账号与密码/验证码在哪查

| 项目 | 默认 / 获取方式 |
|---|---|
| **基座面板密码**（管理员登录） | 上游默认 `admin`；若改过，查 `.env` 的 `WB_PANEL_PASSWORD` 或面板内设置的新密码 |
| **模块后台连接基座的密码** | `.env` 的 `WB_PANEL_PASSWORD`：**改了面板密码务必同步改成新值并 `docker compose up -d`**，否则后台同步 Key/模型会收到基座 401 |
| **用户注册/登录/二次验证的邮箱验证码** | 生产环境请在 `.env` 配 `WB_MODULE_SMTP_BACKEND=smtp` 及 SMTP 参数发给用户邮箱；默认 `file` 模式下写在宿主机 `./portal-data/outbox/*.txt` 里（查看最新文件即可拿到 6 位码） |
| **模块内置管理员记录** | 邮箱 `WB_MODULE_ADMIN_EMAIL`（默认 `admin@portal.local`），密码在 `WB_MODULE_ADMIN_PASSWORD` 或自动生成的 `portal-data/bootstrap-admin.txt`。管理员正常使用基座面板令牌管理即可，一般无需直接登录它 |

---

## 🏗️ 架构与安全设计

```
同一个基座进程：wb_proxy.py（默认 Python 引擎，监听 8788）
  └─ Handler = ModuleGatewayHandler（继承基座 Handler）
       ├─ `/`（未登录）  → 上游原版 dashboard.html（含 4 行新增：管理扩展 CSS/JS、用户端 user-ext.js）
       │                    user-ext.js 在原生登录闸门卡 #panelGate 里加「我是用户」入口与用户工作台
       ├─ `/`（管理员登录）→ 上游原生 dashboard.html + panel-ext.js 的「用户与运营」原生页签
       ├─ `/module-assets/*` → 返回 modules/static/ 下的 JS/CSS 扩展资源
       ├─ `/api/admin/*`     → 管理路由：先过基座 _panel_ok()（X-Panel-Token）
       │                       再直接 Python 调用 wbportal.Api 中 auth=="admin" 的路由方法
       ├─ 其它模块路由 /api/auth/*、/api/keys、/api/me、/api/models、/api/usage、/api/payment/* 等
       │                    → 只在匹配 wbportal.api.ROUTES 且非 admin/非回调时接管
       │                    → 用模块 Cookie（wb_portal_sid）解析会话，严格校验 CSRF 与 Origin
       │                    → 直接在 Python 进程内调用模块路由方法（读取完整 body、Set-Cookie 原样透传）
       └─ 其余一切（/v1/*、/settings、/accounts、/panel/*、/health、/api/external/*）
                            → 100% super().do_*() 交给基座原生 Handler，模块绝不拦截 /v1
```

- **路由零抢占原则**：模块只在路径精确命中 `wbportal.api.ROUTES` 时才接管该 `/api/...`；基座自身 `/api/external/*` 和其他所有路由一律回落 `super()`。
- **不碰 HTTP 浅实例**：模块接口在真实的基座请求线程里直接调用 `wbportal` 方法，拿到返回字典后一次写标准 JSON 响应，`Content-Length` 精确、支持 keep-alive。
- **管理员与用户权限完全隔离**：管理员走 `X-Panel-Token`（基座面板令牌）；用户走独立的 `wb_portal_sid` HttpOnly Cookie + 会话 CSRF 令牌。管理员 token 不能冒用普通用户接口（用户接口的 `ctx["user"]` 只从模块用户会话 Cookie 解析，管理员分支仅作用于 `/api/admin/*`）。

---

## 🖥️ 界面预览

以下截图均来自 127.0.0.1 上的真实 Docker 容器（单端口 18088 映射容器 8788）。用户注册与重登均真实完成了收码与建会话（页面 JS `pageerror = 0`）。

### A. 用户端全流程（从原生登录卡进去）

| 原生登录卡新增用户入口 | 用户登录卡 | 用户注册卡（填表） |
|---|---|---|
| ![登录卡入口](assets/08-native-gate-with-user-entry.png) | ![用户登录卡](assets/09-user-login-card.png) | ![用户注册卡](assets/10-user-register-card.png) |

| 注册成功直达用户总览（明文 Key 提示） | 我的 Key | 模型广场（按套餐过滤） |
|---|---|---|
| ![用户总览](assets/11-user-overview-with-key.png) | ![用户 Key](assets/12-user-keys.png) | ![用户模型广场](assets/13-user-models.png) |

| 用量明细 | 套餐与兑换 | 退出后从用户卡重新登录成功 |
|---|---|---|
| ![用户用量](assets/14-user-usage.png) | ![用户套餐](assets/15-user-billing.png) | ![用户重登成功](assets/17-user-relogin-ok.png) |

### B. 管理端原生面板集成效果

| 基座原生首页（侧栏含「用户与运营」分组，无跳转按钮） | 原生页签「用户管理」（可表单建号） | 原生页签「模型广场」 |
|---|---|---|
| ![基座首页](assets/01-native-home-integrated-sidebar.png) | ![管理用户](assets/03-native-users-after-create.png) | ![管理模型](assets/04-native-models-tab.png) |

| 套餐与兑换 | 运营后台 | 切回上游原生模型目录（无干扰） |
|---|---|---|
| ![管理套餐](assets/05-native-plans-tab.png) | ![管理运营](assets/06-native-ops-tab.png) | ![上游原生模型目录](assets/07-native-upstream-model-catalog-unaffected.png) |

---

## ⚙️ 配置项

完整说明见 [docs/CONFIGURATION.md](docs/CONFIGURATION.md)。核心 `.env`：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PUBLISH_PORT` | `8788` | 基座对外端口（容器内固定 8788） |
| `WB_GATEWAY_ENGINE` | `python` | 必须保持 `python` 以启用进程内模块挂载 |
| `WB_PANEL_PASSWORD` | 空（按 `admin` 连） | 基座面板口令（模块后台下发 Key/同步模型用） |
| `WB_MODULE_DATA_DIR` | `/app/modules-data` | 模块 SQLite、备份、outbox 目录（映射宿主机 `./portal-data`） |
| `WB_MODULE_SMTP_BACKEND` | `file` | 给用户发验证码的通道：`file`（写 `portal-data/outbox`）或 `smtp` |
| `WB_MODULE_SMTP_HOST` / `_PORT` / `_TLS` / `_USER` / `_FROM` | — | 选 `smtp` 时的发件服务器配置 |
| `WB_PORTAL_SMTP_PASSWORD` | 空 | SMTP 授权码 |
| `WB_MODULE_PUBLIC_URL` | 空（按 Host 自动推导） | 若使用固定域名访问建议填入如 `https://api.example.com`（模块按它校验 Origin 和 Cookie Secure） |
| `GOPROXY` | `https://proxy.golang.org,direct` | Go 构建代理（国内可用 `https://goproxy.cn,direct`） |

---

## 🗂️ 仓库改动范围

- **新增 `modules/`**：
  - `bridge.py`：基座 `Handler` 子类与后台初始化（管理令牌鉴权分发 + 用户 Cookie 会话分发，直接 Python 调用模块路由）；
  - `static/panel-ext.js` + `panel-ext.css`：管理端 4 个原生页签 + 用户端通用样式；
  - `static/user-ext.js`：用户端自助门户（原生登录闸门卡入口 + 同页紫皮工作台）；
  - `wbportal/`：门户业务模块包（纯 Python 业务层，无独立 `web/` 目录）；
  - `tests/`：单元测试与端到端冒烟测试。
- **基座改动仅 4 处**（详见 [UPSTREAM_BASE.md](UPSTREAM_BASE.md)）：
  1. `frontend/dashboard.html`：插入侧栏「用户与运营」按钮组、左下角「退出登录」按钮，以及 `panel-ext.css` / `panel-ext.js` / `user-ext.js` 引用；
  2. `backend/wb_proxy.py`：`_GATEWAY_MODULE_READY` 后加可选挂钩 `_install_optional_modules()`（无 `modules/` 时等同纯上游）；
  3. `backend/wb_management_settings.py`、`backend/wb_management_http.py`：`account_pool` 映射与 `_get_accounts` 小补丁；
  4. `Dockerfile`（上游原版 + 一行 `COPY modules/` + Go 构建 `ARG GOPROXY`）与 `docker-compose.yml`（上游单服务加 `portal-data` 卷和模块环境变量）。`docker-entrypoint.sh` 未改。

---

## ✅ 测试与 CI

```bash
python -m unittest modules.tests.test_bridge -v
python -X utf8 modules/tests/smoke_module_mount.py
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```

本版本冒烟 **21 项断言全 PASS**：
- 管理侧：基座原生 HTML 含集成页签无跳转；未带 `X-Panel-Token` 401 / 带面板令牌 200；新建用户并自动下发 Key 到基座 `api_keys`；改套餐成功；keep-alive 连续请求帧合法；
- **用户侧（Cookie 会话，不带管理员令牌）**：公开注册发码 → 邮箱验证码注册成功拿 `HttpOnly` Cookie → `/api/me` 200；**缺 CSRF 写请求 403、跨站 Origin 写请求 403**；step-up 邮箱验证后用户自助建 `sk-wb-` Key → **用户自己的 Key 直连基座原生 `/v1/models` 返回 200** → 模型广场 `/api/models` 正常 → 退出登录后原 Cookie 立即变 401；
- 全程无 `closed database` 异常，停机端口释放。上游回归 `settings` 10 项、`accounts` 7 项 0 failed 0 skipped。

---

## 📌 已知边界

- **引擎要求 `python`**（默认已配好）；纯 `go` 对外引擎下模块不挂载。
- **模块用量归集有约 1 分钟延迟**：模型调用本身在基座 `/v1` 实时执行，用户端「用量明细」从基座 `/usage/recent` 按 `usage.poll_seconds`（默认 60s）归集。
- **邮件通道生产要切 `smtp`**：默认 `file` 模式方便无 SMTP 环境开箱测试（验证码写服务器 `outbox` 目录）；对外给真实用户用前在 `.env` 配好 SMTP 并设置固定 `WB_MODULE_PUBLIC_URL`。
- **存储分库**：基座数据在 `accounts/`、`usage/`，模块用户/订单数据在 `portal-data/`（SQLite `portal.db`），备份请一并覆盖。

---

## 🔗 上游同步与许可证

- 基座上游：`https://github.com/niyouqianma/workbuddy2api-hub`（commit `680b7031442a3c7b1e5cca764486390d1fd4bf1a`，v2.9.7，MIT）。上游 LICENSE/README 存于 `docs/upstream/`。
- 业务模块来源：`https://github.com/superarmor998/Workbuddy2API-Hub-Portal`（MIT）。
- 同步步骤见 [docs/UPSTREAM_SYNC.md](docs/UPSTREAM_SYNC.md) 与 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。
- 本仓库以 [MIT](LICENSE) 开源；第三方声明见 [NOTICE](NOTICE) 与 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## ⚠️ 免责声明

本软件仅供个人学习、协议研究与本人合法处置范围内的环境使用。非官方客户端接口存在风控与封禁风险，请勿使用主账号、勿共享或转售。支付对接代码接入真实资金前请自行评估合规与安全。
