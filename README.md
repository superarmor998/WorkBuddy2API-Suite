# 🧩 WorkBuddy2API-Hub · 基座集成版（网关 + 管理端 + 用户端分离入口）

[简体中文](README.md) · [English](README_EN.md)

<p>
  <img alt="base" src="https://img.shields.io/badge/base-WorkBuddy2API--Hub%20v2.9.7-5b45e0">
  <img alt="ui" src="https://img.shields.io/badge/UI-原生面板内集成-purple">
  <img alt="port" src="https://img.shields.io/badge/port-8788%20(single)-2496ED">
  <img alt="python" src="https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-blue">
  <a href="https://github.com/superarmor998/WorkBuddy2API-Suite/releases/latest"><img alt="release" src="https://img.shields.io/github/v/release/superarmor998/WorkBuddy2API-Suite"></a>
  <img alt="ci" src="https://github.com/superarmor998/WorkBuddy2API-Suite/actions/workflows/suite-tests.yml/badge.svg">
</p>

## 合作伙伴

<div align="center">
  <a href="https://shifter.io/r/BV2Dw/product/residential-proxies/z3yG" target="_blank">
    <img src="assets/shifter-banner.png" alt="Shifter 全球住宅代理网络" width="100%">
  </a>
</div>

**Shifter 全球住宅代理，连接全球，洞察本地。** 拥有超 2.05 亿个真实住宅 IP，覆盖全球 225 个国家和地区，支持城市级精准定位、多协议接入与无限并发连接。无论是跨境电商、数据采集、市场调研还是广告验证，都能为您提供高速、稳定、灵活的代理服务，助力全球业务高效拓展。

<p align="center">
  <a href="https://shifter.io/r/BV2Dw/product/residential-proxies/z3yG" target="_blank"><strong>👉 https://shifter.io/r/BV2Dw/product/residential-proxies/z3yG</strong></a>
</p>

---

> **📌 开发来源与上游署名（必读）**
> - **基座来源**：本项目基于 **上游 WorkBuddy2API-Hub** 开发增强 —— 仓库 [niyouqianma/workbuddy2api-hub](https://github.com/niyouqianma/workbuddy2api-hub)，基线版本 **v2.9.7**（commit `680b7031`）。按上游 README 原文说明：**「本项目为原仓库 `ardeyouxipianyi/workbuddy2api-hub` 原作者继续开发与持续维护的后续版本」**——即**原作者与维护者为 [@ardeyouxipianyi](https://github.com/ardeyouxipianyi)**（当前仓库账号为 [@niyouqianma](https://github.com/niyouqianma)）。上游网关核心、`wb_upgrade.py` 启动器、原生 `dashboard.html` 面板、`/v1` 数据面与 uTLS 桥均来自上游。
> - **增强与模块开发者**：**[@superarmor998](https://github.com/superarmor998)**。本人将自己开发的门户项目 [Workbuddy2API-Hub-Portal](https://github.com/superarmor998/Workbuddy2API-Hub-Portal) 的用户/套餐/Key/支付等业务模块原生集成进上游基座面板，并新增了独立的 `/user` 用户端页面，形成本新项目。
> - **许可证**：基座上游与本项目增强均以 [MIT](LICENSE) 开源，上游 LICENSE 原文保留在 `docs/upstream/LICENSE-gateway`。

**以 `workbuddy2api-hub` 为唯一基座，把你的门户模块集成进上游原生面板，并为用户提供独立的 `/user` 自助门户。**

## 两个角色、两个入口、严格分开（但共用基座同一个进程和 8788 端口）

| 角色 | 专属访问地址 | 登录凭据 | 页面内容 |
|---|---|---|---|
| **管理员** | `http://<host>:8788/`（或根路径） | **基座面板口令**（上游默认 `admin`） | 上游原版面板登录框（没有任何用户登录入口）→ 登录后进入上游原生紫色控制台：11 个原生页签 + 「用户与运营」4 个管理页签 + 左下角「退出登录」按钮 |
| **终端用户（客户）** | `http://<host>:8788/user` | **用户自己的邮箱 + 密码 + 邮箱验证码**（独立 `HttpOnly` 会话 Cookie） | 纯用户端页面（没有任何面板密码框）：邮箱登录 / 注册 → 同页进入紫色主题用户工作台 |

> 管理员和用户**不在同一个登录框里混填**，各自有独立 URL 和独立会话，但部署时仍然只有**一个容器、一个进程、一个对外端口（默认 8788）**，不需要第二个服务。

---

## 👤 用户端页面（`/user`）

`/user` 是挂载在基座端口上的专属用户页（代码在 `modules/static/user.html` + `user-ext.js`），自带上游原生紫色配色变量（`--accent:#4f46e5` 等）与卡片/表格/徽标组件样式，不加载管理后台 `dashboard.html` 脚本：

- **邮箱注册**：邮箱 + 密码（可选邀请码）→「发送注册验证码」→ 填 6 位验证码 → 注册并直接登录，页面一次性给出明文 `sk-wb-` Key（可复制，带「我已保存，收起」）。
- **邮箱登录**：邮箱 + 密码 → 获取邮箱验证码 → 验证进入（可信内网回环来源按模块安全策略可免验证码直登，两种分支都支持）。
- **用户工作台（6 个板块）**：
  1. **总览**：套餐、Key 数量、账户邮箱、Base URL 一键复制、curl 调用示例；
  2. **我的 Key**：邮箱二次验证后自助创建多把 `sk-wb-` Key、补开默认主 Key、启停 Key（实时写入基座 `api_keys`）；
  3. **模型广场**：按当前用户套餐过滤出的可用模型列表与模型 ID 复制；
  4. **用量明细**：本月请求/积分/Token 汇总、最近调用记录与按模型统计；
  5. **套餐与兑换**：兑换码充值/兑换、套餐与充值产品展示、下单与订单列表；
  6. **账户中心**：资料查看、修改密码（当前密码 + 邮箱二次验证，改后重登）、退出登录（退出后停留在 `/user` 用户登录页，绝不跳去管理员页）。
- 旧书签 `/?user=1` 会自动 **302 重定向到 `/user`**。

---

## 🛠️ 管理端原生页签（`/`）

管理员在 `/` 用基座面板密码登录后，在原生侧栏「用户与运营」分组里操作：

| 页签 | 功能 |
|---|---|
| **用户管理** | 统计卡片、新建用户并自动下发 Key 到基座、下拉改套餐（free/plus/pro/ultra）、启用/停用、重置密码 |
| **模型广场** | 基座同步模型列表、在线改档位、开放/隐藏、关键词过滤、从基座重新同步 |
| **套餐与兑换** | 套餐额度/并发在线编辑、积分兑换码批量生成与启停 |
| **运营后台** | 基座连接状态、号池就绪账号统计、立即同步用量、公告发布与上下线、审计日志 |

左下角「关闭网关」上方有原生样式的「退出登录」按钮，点击清空面板令牌并回到纯面板密码登录框。

---

## ⏰ 定时任务与周期调度（已完成专项调研优化）

> **使用约束**：本项目为非官方产品，其在上游基础上新增的独有功能模块仅供内部团队教学、研究和学习测试；如用于盈利等情况，造成的损失由使用者自行承担。

本项目定时任务分为**上游网关原生调度器**（签到、保活、窗口探针——以上游为主原样保留）与**模块周期维护任务**（权益到期、用量、配额、模型、订单关闭、对账、清理）两层，外加仓库级定时 CI 自检。

经两阶段筛选（核验点名的 18 个仓库 + GitHub 101 个同类候选 + Gitee 2 个实证仓库，深读 16 个高价值候选源码）后完成的优化：

- **防队头阻塞**：替换原单线程串行循环为 **8 个独立 worker 线程**，过期订单关闭与权益到期不再被慢网络同步拖住；
- **错峰与退避**：周期加默认 ±10% 随机抖动（防多实例整分钟同拍齐发），失败按短步长沉降退避重试（封顶 30 分钟）并日志降频，网关签到默认补入 12 分钟整点错峰（不覆盖管理员显式配置）；
- **防重入可观测**：每任务单 worker 串行、手动触发排队不叠加、状态原子落盘 `scheduler-state.json`。管理端「运营后台」页新增「定时任务运行状态」表格与「立即执行」按钮（接口 `GET /api/admin/scheduler` / `POST /api/admin/scheduler/trigger`）；
- **定时 CI 自检**：新增 `scheduled-maintenance.yml`（每日 UTC `03:17` / `15:17` 错峰双时段、防并发取消）跑调度单测、25+ 项冒烟、打包清单自检和上游版本只读漂移巡检。

完整两阶段筛选过程、每个借鉴点的源码证据与取舍理由见 **[docs/SCHEDULER.md](docs/SCHEDULER.md)**。

---

## 📦 程序包与镜像下载（Releases / Packages，与上游形式一致）

### 1. GitHub Releases 程序包（自研打包体系生成）

前往 **[Releases 最新版页面](https://github.com/superarmor998/WorkBuddy2API-Suite/releases/latest)** 下载。全部程序包由本项目**自研打包脚本（`packaging/` 目录）**生成，**不调用上游打包脚本**：使用自研 `builder.py` 动态收集代码、自研运行时裁剪脚本固定并校验 Python 运行时、自研 Go 源码编译 `WorkBuddy2API-Suite.exe` 启动器，并在 CI 里解包用包内 Python 实机启动验证通过（本地发布前也完整实测过包内运行时与 exe 启动）。详见 [docs/PACKAGING.md](docs/PACKAGING.md)。

| 程序包文件 | 说明 | 用法 |
|---|---|---|
| `WorkBuddy2API-Suite-windows-x64-v*.zip` | **Windows 自包含绿色包（推荐）**：根目录直接就是自研 exe 启动器、内置精简 Python 3.12、预编译桥/网关与完整模块 | 解压到独立目录，双击 `WorkBuddy2API-Suite.exe`（自动开浏览器）或 `start-suite.bat` |
| `WorkBuddy2API-Suite-portable-v*.zip` | **跨平台便携包**：`WorkBuddy2API-Suite/` 干净目录布局，含 5 平台桥/网关二进制与 Docker 文件 | Linux/macOS 执行 `./start-suite.sh`，或直接 `docker compose up -d --build` |
| `WorkBuddy2API-Suite-docker-v*.zip` | **Docker 一键部署包**（轻量，仅含部署必需文件与完整模块） | 解压后执行 `cp .env.example .env && docker compose up -d --build` |
| `SHA256SUMS` | 全部程序包的 SHA-256 校验清单 | `sha256sum -c SHA256SUMS` |

### 2. GitHub Packages（GHCR Docker 镜像包）

与上游 `docker-publish.yml` 对齐，Release 发布后自动构建 `linux/amd64` 与 `linux/arm64` 多架构镜像并推送到 GitHub Packages（`ghcr.io`）：

```bash
# 直接拉取镜像运行（无需本地 build）
docker pull ghcr.io/superarmor998/workbuddy2api-suite:latest
docker run -d --name wb-proxy -p 8788:8788 \
  -e WB_GATEWAY_ENGINE=python -e WB_PANEL_PASSWORD=请改成你的面板口令 \
  -v wb_accounts:/app/accounts -v wb_usage:/app/usage -v wb_portal_data:/app/modules-data \
  ghcr.io/superarmor998/workbuddy2api-suite:latest
```

拉起来后：管理后台 `http://127.0.0.1:8788/`，用户端 `http://127.0.0.1:8788/user`。

---

## 🚀 快速开始

### Docker Compose（一条命令，单容器单端口）

```bash
git clone https://github.com/superarmor998/WorkBuddy2API-Suite.git
cd WorkBuddy2API-Suite
cp .env.example .env
docker compose up -d --build
```

部署后的访问地址（默认映射 8788）：

- **管理后台**：`http://127.0.0.1:8788/`
- **用户门户**：`http://127.0.0.1:8788/user`（把这个地址发给最终客户）
- **模型 API Base URL**：`http://127.0.0.1:8788/v1`（用户用 `sk-wb-` Key 调用，基座原生处理）

### 本地直接跑上游脚本（无需 Docker）

```bash
start-wb-proxy.bat      # Windows
./start-wb-proxy.sh     # Linux / macOS
```

本地运行时用户端同样是 `http://127.0.0.1:8788/user`，模块数据默认在 `./portal-data/`。

---

## 🔑 账号、密码与验证码查询

| 项目 | 查看方式 |
|---|---|
| 基座面板口令 | 上游默认 `admin`（若 `.env` 或面板改过以新值为准） |
| 模块同步基座的口令 | `.env` 的 `WB_PANEL_PASSWORD`。**改了基座面板密码后同步改这里并 `docker compose up -d`** |
| 用户收验证码（生产） | `.env` 配 `WB_MODULE_SMTP_BACKEND=smtp` 与 `WB_MODULE_SMTP_HOST` 等参数发真实邮件，并建议设 `WB_MODULE_PUBLIC_URL=https://你的域名` |
| 用户收验证码（默认 `file` 测试模式） | 查看宿主机 `./portal-data/outbox/` 里最新的 `.txt` 文件，里面有 6 位验证码 |

---

## 🏗️ 路由与鉴权隔离

```
基座同一个进程（wb_proxy.py，端口 8788）
Handler = ModuleGatewayHandler（继承上游原生 Handler）
  ├─ GET /user 或 /user/          → 返回模块独立用户页面 user.html（CSP 防外站脚本注入）
  ├─ GET /?user=1                 → 302 重定向到 /user（兼容旧书签）
  ├─ GET /module-assets/<文件>     → 模块 JS/CSS 扩展资源
  ├─ /api/admin/*                 → 管理员接口：必须过基座 _panel_ok()（X-Panel-Token）
  │                                 才调模块 wbportal.Api 的 auth=="admin" 方法
  ├─ 其它精确命中模块 ROUTES 的 /api/*（排除 /api/external* 和支付回调 */notify）
  │                               → 用户接口：用模块 Cookie wb_portal_sid 解析用户身份，
  │                                 非 GET 强制校验 X-CSRF-Token + Origin/Sec-Fetch-Site
  ├─ GET /                        → 上游原版 dashboard.html（只加了管理员页签和退出按钮）
  └─ /v1/*、/settings、/accounts、/panel/*、/health 等
                                  → 全部 super().do_*() 基座原生处理，模块不碰 /v1
```

权限隔离点：
- 管理员令牌（`PANEL_TOKEN`）与用户 Cookie（`wb_portal_sid`）互不通用：用户接口**只**从 Cookie 解析用户身份，`X-Panel-Token` 在普通用户接口上不会被当成用户登录态；反之管理接口 `/api/admin/*` 只认基座 `X-Panel-Token`，用户 Cookie 打不开管理接口。

---

## 🖥️ 界面预览（220 实测截图）

### A. 管理员登录页（纯面板密码，零用户元素）

![管理员独立登录页](assets/22-admin-gate-pure.png)

### B. 用户端专属页面（`/user` 登录与注册）

| `/user` 邮箱登录 | `/user` 注册新账号 |
|---|---|
| ![用户登录页](assets/19-user-page-login.png) | ![用户注册页](assets/20-user-page-register.png) |

### C. `/user` 登录后的用户工作台

| 用户总览（明文 Key 提示） | 我的 Key |
|---|---|
| ![用户工作台](assets/21-user-page-workspace.png) | ![用户 Key](assets/12-user-keys.png) |

| 用户模型广场 | 用量明细 | 套餐与兑换 |
|---|---|---|
| ![用户模型](assets/13-user-models.png) | ![用户用量](assets/14-user-usage.png) | ![用户套餐](assets/15-user-billing.png) |

### D. 管理后台内部（原生紫色页签与左下角退出按钮）

| 管理首页与页签 | 用户管理 | 左下角「退出登录」按钮 |
|---|---|---|
| ![管理首页](assets/01-native-home-integrated-sidebar.png) | ![管理用户](assets/03-native-users-after-create.png) | ![管理员退出](assets/18-admin-logout-button.png) |

---

## ⚙️ 配置项（`.env`）

完整说明见 [docs/CONFIGURATION.md](docs/CONFIGURATION.md)。

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PUBLISH_PORT` | `8788` | 对外端口（容器内基座 8788） |
| `WB_GATEWAY_ENGINE` | `python` | 模块挂载需要保持 `python` |
| `WB_PANEL_PASSWORD` | `admin`（兜底） | 基座面板口令（后台同步 Key/模型/用量连接用） |
| `WB_MODULE_PUBLIC_URL` | 空（按 Host 推导） | 固定域名访问时建议填 `https://你的域名` |
| `WB_MODULE_SMTP_BACKEND` | `file` | `smtp` 发真实邮件 / `file` 验证码写 `portal-data/outbox` |
| `WB_MODULE_SMTP_HOST` / `_PORT` / `_TLS` / `_USER` / `_FROM` / `WB_PORTAL_SMTP_PASSWORD` | — | SMTP 发信参数 |
| `WB_MODULE_REG_MAX_ACCOUNTS_PER_IP` | `50` | 同一来源 IP 30 天内最多注册账号数（网关用户常共享 NAT/办公出口 IP，默认放宽；原模块默认是 2，需更严可自行调小） |
| `WB_MODULE_REG_MAX_ACCOUNTS_PER_FP` | `10` | 同一浏览器指纹 30 天内最多注册账号数 |
| `GOPROXY` | `https://proxy.golang.org,direct` | Go 构建依赖代理 |

---

## ✅ 测试与 CI

```bash
python -m unittest modules.tests.test_bridge -v
python -X utf8 modules/tests/smoke_module_mount.py
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```

本地与 CI 冒烟覆盖 **25 项断言**（含管理/用户入口 HTML 分离断言：`/` 不含 `user-ext.js` 与用户按钮，`/user` 含用户页且不含 `panelPwdInput`、`/user` CSP 允许内联按钮事件、管理/用户两套会话互不混淆、CSRF 403、跨站 Origin 403、用户自助建 Key 直连基座 `/v1/models`、退出失效等）。

220 浏览器实测：
- `/` 管理员页无 `#usrGateOpenBtn`，面板密码登录 → 点退出按钮回登录框 → 再登录正常；
- `/user` 用户页无 `panelPwdInput`，页面表单完成注册收码进入工作台 → 切换模型广场/Key 正常 → 退出后仍停在 `/user` 用户登录页 → 再从 `/user` 登录成功。两端 `pageerror` 均为 `[]`。

---

## 📌 已知边界

- 需 `WB_GATEWAY_ENGINE=python`（默认）。纯 `go` 对外引擎下模块不挂载。
- 模块「用量明细」从基座 `/usage/recent` 每 60 秒归集，非实时秒级（模型调用本身在基座实时执行）。
- 正式对外给真实客户发验证码前请配置 `smtp` 发信与 `WB_MODULE_PUBLIC_URL`。

## 🔗 上游与许可证

- 基座：`https://github.com/niyouqianma/workbuddy2api-hub`（v2.9.7，commit `680b7031...`，MIT）。业务模块：`Workbuddy2API-Hub-Portal`（MIT）。
- 本仓库以 [MIT](LICENSE) 开源。同步上游见 [docs/UPSTREAM_SYNC.md](docs/UPSTREAM_SYNC.md)。

## ⚠️ 免责声明

本项目为非官方产品，其在上游基础上新增的独有功能模块仅供内部团队教学、研究和学习测试；如用于盈利等情况，造成的损失由使用者自行承担。

仅供个人学习、协议研究与本人合法处置范围内的环境使用。非官方客户端接口存在风控封禁风险，请勿使用主账号、勿共享或转售。
