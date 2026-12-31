# 🧩 WorkBuddy2API-Hub · 基座集成版（网关 + 用户运营模块一体化）

[简体中文](README.md) · [English](README_EN.md)

<p>
  <img alt="base" src="https://img.shields.io/badge/base-WorkBuddy2API--Hub%20v2.9.7-5b45e0">
  <img alt="ui" src="https://img.shields.io/badge/UI-原生面板内集成-purple">
  <img alt="port" src="https://img.shields.io/badge/port-8788%20(single)-2496ED">
  <img alt="python" src="https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-blue">
  <img alt="ci" src="https://github.com/superarmor998/WorkBuddy2API-Suite/actions/workflows/suite-tests.yml/badge.svg">
</p>

**以上游 `workbuddy2api-hub` 为唯一基座，把门户的功能模块直接写进上游原生面板（`dashboard.html`）和后端路由里，形成一个新的统一项目。**

> 没有 `/portal` 跳转页、没有右下角跳转按钮、没有第二套绿色界面、没有 iframe、没有二次登录。
> 打开基座首页 `/` 就是上游原生紫色控制台，你的模块直接作为**左侧原生导航的新页签**出现在这个面板里，点一下就在当前页显示内容，URL 只是 `?tab=modUsers` 这样的页内切换。

![原生面板集成效果](assets/03-native-users-after-create.png)

> 上图不是另做的新页面，而是上游原版 `WorkBuddy gateway console` 面板：左侧多了「用户与运营」分组（用户管理 / 模型广场 / 套餐与兑换 / 运营后台），主区用上游原生的卡片、表格和徽标样式渲染模块数据。

> **风险提示**：上游网关 README 明确提示官方对非官方客户端有拦截风险。本项目仅供协议学习与个人自用，优先使用官方客户端，勿用主账号、勿共享或转售。只导入你本人拥有处置权的账号。

---

## 📑 目录

- [基座保留什么，集成加了什么](#-基座保留什么集成加了什么)
- [新增的原生页签功能](#-新增的原生页签功能)
- [快速开始](#-快速开始)
- [登录与口令说明](#-登录与口令说明)
- [架构与集成实现细节](#-架构与集成实现细节)
- [界面预览](#-界面预览)
- [配置项](#-配置项)
- [仓库改动范围](#-仓库改动范围)
- [测试与 CI](#-测试与-ci)
- [已知边界](#-已知边界)
- [上游同步与许可证](#-上游同步与许可证)

---

## 🧭 基座保留什么，集成加了什么

| 维度 | 处理方式 |
|---|---|
| **启动链与入口** | 100% 上游原版：容器内原版 `docker-entrypoint.sh` → `wb_upgrade.py` → `wb_proxy.py`；本地用上游原版 `start-wb-proxy.bat` / `start-wb-proxy.sh` 直接启动，模块自动加载 |
| **端口与进程** | 同一个基座进程、同一个端口（默认 **8788**）。没有额外监听的 HTTP 服务 |
| **首页与前端** | 首页 `/` 直接就是上游原版 `frontend/dashboard.html`。我们只是在这个 HTML 源码里加了：① 侧栏「用户与运营」分组按钮（4 个）② 自己的 `panel-ext.css` 和 `panel-ext.js` 引用。上游原有 11 个页签代码一行没改 |
| **模块界面渲染** | 在 `dashboard.html` 自己的内容容器里新增 4 个 `.main-page` 容器，由扩展 JS 渲染；复用上游的 CSS 变量和 `.card` / `table` / `.badge` / `button` 组件类 |
| **登录与会话** | **复用基座面板会话**：你在原生面板登录一次拿到 `X-Panel-Token`，模块集成页请求 `/api/admin/*` 时携带这个令牌，后端通过基座自身的 `_panel_ok()` 校验后直接处理，无需任何二次登录 |
| **数据面 `/v1/*`** | **完全由基座原生处理**（OpenAI Chat/Responses、Anthropic Messages 等），模块绝不拦截 `/v1` |
| **模块业务后端** | `modules/wbportal/` 提供用户、套餐、兑换码、支付渠道、公告、审计等业务层与 SQLite 存储（独立数据目录 `portal-data/`，不混进基座 `accounts/`） |
| **与基座数据联动** | 模块签发的 `sk-wb-` Key 自动写入基座 `api_keys`（用户直接调基座原生 `/v1`）；模型目录从基座同步；用量通过 `usage.source="http"` 从基座 `/usage/recent` 归集 |

---

## ✨ 新增的原生页签功能

在原生侧栏「核心运行」下方新增的「用户与运营」分组里：

| 页签 | 标签 ID | 具体能力 |
|---|---|---|
| **用户管理** | `modUsers` | 门户用户总数/停用数/模型开放数统计；表单新建用户（自动生成并下发 `sk-wb-` Key 到基座 `api_keys`）；列表内下拉修改套餐（free/plus/pro/ultra）、启用/停用账号、重置密码 |
| **模型广场** | `modModels` | 基座模型同步到门户后的列表（能力徽标：推理/视觉/工具、上下文长度）；在线改模型档位、开放或隐藏；搜索过滤；一键「从基座重新同步模型目录」 |
| **套餐与兑换** | `modPlans` | 4 个套餐卡片在线改月度额度与并发限制；积分兑换码批量生成（生成结果明文一次性展示供复制）与启用/停用管理 |
| **运营后台** | `modOps` | 基座管理面连接状态、基座号池就绪账号统计、本月请求与用户指标；一键「立即同步用量」；站点公告发布与上线下线；最近审计日志列表 |

基座自身原有的总览、账号、接入、模型目录、用量、自动化任务、媒体、路由调度、设置、日志等页签全部保持上游原生功能。后端模块 `wbportal` 完整的用户、邀请、支付对接、渠道、备份等底层能力也都在模块包里，需要更多页签时可以直接在同一套 `panel-ext.js` 模式里继续挂。

---

## 🚀 快速开始

### 方式一：Docker Compose（上游基座 Dockerfile，一条命令）

```bash
git clone https://github.com/superarmor998/WorkBuddy2API-Suite.git
cd WorkBuddy2API-Suite
cp .env.example .env
docker compose up -d --build
```

构建完只有一个容器（compose 服务名 `wb-proxy`），只暴露一个端口（默认 `8788`）：

- **统一控制台入口（基座首页）**：`http://127.0.0.1:8788/`
- **登录后在左侧直接点击新页签**：「用户管理」「模型广场」「套餐与兑换」「运营后台」（也可以直接访问书签 `http://127.0.0.1:8788/?tab=modUsers`）
- **模型 API Base URL**：`http://127.0.0.1:8788/v1`（直接用模块给用户签发或写入基座的 `sk-wb-` Key 调用）

### 方式二：本地直接跑上游启动脚本（无需 Docker）

```bash
# Windows：双击上游原版脚本
start-wb-proxy.bat

# Linux / macOS
./start-wb-proxy.sh

# 或直接调上游启动器
python -X utf8 backend/wb_upgrade.py --accounts-dir ./accounts --usage-dir ./usage
```

启动后访问 `http://127.0.0.1:8788/` 即可。模块在 `wb_proxy.py` 里挂钩自动加载，模块独立数据默认放在 `./portal-data/`。

---

## 🔑 登录与口令说明

### 面板怎么登录

登录的就是**基座原生面板口令**（`/` 输入框），模块集成页与上游原生页完全共用这一个登录。

- 上游面板默认口令是 **`admin`**（如果 `.env` 里指定了密码或面板里改过，以新密码为准）。
- **改了基座面板密码后的唯一注意项**：把 `.env` 里的 `WB_PANEL_PASSWORD` 改成同样的新密码并执行 `docker compose up -d`。因为模块后台需要凭面板口令连接基座去写 `api_keys`、同步模型和拉用量（不改的话集成页本身仍可浏览，但后台调用基座接口会报 401）。

### 模块自身的内部管理员（一般不用你手动登录）

模块数据库内部会建一个承载审计归属的管理员记录：

- 邮箱：`.env` 里 `WB_MODULE_ADMIN_EMAIL`（默认 `admin@portal.local`）；
- 密码：`.env` 里 `WB_MODULE_ADMIN_PASSWORD`；留空则自动生成并写到 `portal-data/bootstrap-admin.txt`（Docker 部署在宿主机 `./portal-data/bootstrap-admin.txt`）；
- 因为面板的集成页直接认基座 `X-Panel-Token`，**你正常用基座面板密码登录后就能直接管理全部模块，不用管这个内部管理员密码**，也不用收邮箱验证码登录。

---

## 🏗️ 架构与集成实现细节

```
浏览器访问 http://host:8788/
  │
  ▼
基座进程（上游 wb_proxy.py，GatewayServer 监听 :8788）
  Handler = ModuleGatewayHandler（继承上游 Handler）
    ├─ GET /                         → super().do_GET() 上游原版 dashboard.html（里面含我们的侧栏分组与 script 标签）
    ├─ GET /module-assets/panel-ext.js|.css → 模块静态扩展资源
    ├─ 任意 /api/admin/*             → bridge._dispatch_admin_api()
    │      1. self._panel_ok() 验证基座原生 X-Panel-Token
    │      2. 读完请求体 JSON
    │      3. 在 wbportal.api.ROUTES 匹配路由（只放行 auth=="admin"）
    │      4. 直接在 Python 进程内调用 getattr(api_obj, handler_name)(ctx, **groups)
    │      5. 一次写出标准 JSON 响应
    ├─ /v1/*、/settings、/accounts、/panel/*、/health 等
    │                                → 全部 super().do_*() 基座原生处理
    └─ 模块后台 daemon 线程           → Store(SQLite) / Portal / GatewayClient(回环127.0.0.1:8788)
                                         · 先创建 Api（装备份门禁）再启动后台循环
                                         · 下发 Key 到基座 /settings/save（upsert）
                                         · 同步模型 /v1/models，拉取用量 /usage/recent
```

### 前端融合是怎么做到的（非 iframe、非跳转）

上游原生页签切换函数 `switchMainTab` 内部写死了 11 个页面元素的数组，因此扩展脚本采用**运行时函数包装**：
- `panel-ext.js` 在页面加载后包装全局 `nextGo` 和 `switchMainTab`：
  - 传进来的是 `modUsers` / `modModels` / `modPlans` / `modOps` 四个新 tab 之一 → 点亮我们自己的 `.main-page` 容器、渲染模块页面、更新上游顶栏标题与 URL `?tab=...`；
  - 传进来的是任何上游原有 tab → 先隐藏我们的容器，再原样调用上游原函数。
- 上游原生轮询或脚本调用 `switchMainTab('overview')` 时同样会被正确还原，不会残留两套内容叠加。

### 后端为什么直接调 Python 方法

模块接口不转发 HTTP、也不劫持底层 socket：
- 外层就是基座真实的 `BaseHTTPRequestHandler` 实例，`_send_json` 一次 `send_response` + 一次写 body，`Content-Length` 精确；
- 进来先完整读走 `Content-Length` 字节请求体，keep-alive 连接上绝无残留字节；
- 模块方法返回 `(status, payload_dict)` 直接 `json.dumps` 输出，行为与后端函数调用完全等价。

完整设计与踩坑记录见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

---

## 🖥️ 界面预览

以下截图取自 127.0.0.1 上的 Docker 部署（基座容器端口 8788，宿主机映射 18088）。截图时测试机上的网关账号令牌本身已失效停用（账号行显示异常是账号自身状态），模型与模块功能均正常工作。

### 1. 基座原生首页（左侧已带「用户与运营」分组，无跳转按钮）

![原生首页集成](assets/01-native-home-integrated-sidebar.png)

### 2. 同页点击「用户管理」与表单实测创建用户

| 进入用户管理页签 | 页面表单创建 `demo_user@example.com` 成功入列表 |
|---|---|
| ![用户管理](assets/02-native-users-tab.png) | ![创建用户成功](assets/03-native-users-after-create.png) |

### 3. 「模型广场」页签（同套紫色原生样式）

![模型广场页签](assets/04-native-models-tab.png)

### 4. 「套餐与兑换」与「运营后台」页签

| 套餐与兑换 | 运营后台 |
|---|---|
| ![套餐与兑换](assets/05-native-plans-tab.png) | ![运营后台](assets/06-native-ops-tab.png) |

### 5. 切回上游原生「模型目录」页签完全不受影响

![上游原生模型目录不受影响](assets/07-native-upstream-model-catalog-unaffected.png)

---

## ⚙️ 配置项

完整环境变量说明见 [docs/CONFIGURATION.md](docs/CONFIGURATION.md)。`.env` 核心几项：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PUBLISH_PORT` | `8788` | 基座对外端口（容器内固定基座 8788） |
| `WB_GATEWAY_ENGINE` | `python` | 基座引擎；模块挂在 Python `Handler` 上，需保持 `python`（`go` 引擎原生对外时不挂模块） |
| `WB_PANEL_PASSWORD` | 空（模块按 `admin` 连） | 基座面板口令，用于模块后台连接基座下发 Key、同步模型和用量 |
| `WB_MODULE_DATA_DIR` | `/app/modules-data` | 模块 SQLite、备份、outbox 目录（Compose 映射 `./portal-data`） |
| `WB_MODULE_ADMIN_EMAIL` | `admin@portal.local` | 模块内部管理员账号记录邮箱 |
| `WB_MODULE_ADMIN_PASSWORD` | 空（自动生成） | 模块内部管理员密码（自动生成时看 `portal-data/bootstrap-admin.txt`） |
| `WB_MODULE_SMTP_BACKEND` | `file` | 模块发信后端；`file` 把发给模块用户的邮件写到 `portal-data/outbox/*.txt` |
| `GOPROXY` | `https://proxy.golang.org,direct` | Docker 构建 Go 依赖代理（国内建议 `https://goproxy.cn,direct`） |

---

## 🗂️ 仓库改动范围

相比上游 `workbuddy2api-hub`，这个项目只加了以下内容、改了四处基座文件：

- **新增 `modules/`**（核心集成与业务模块）：
  - `bridge.py`：基座 `Handler` 子类、面板令牌鉴权后的模块 `/api/admin/*` Python 路由分发、模块后台初始化线程；
  - `static/panel-ext.js` 与 `panel-ext.css`：4 个原生页签的界面渲染与交互；
  - `wbportal/`：门户业务模块包（36 个 Python 模块，含存储、权限、支付、套餐、邀请等；**不含独立 `web/` 前端**）；
  - `tests/`：单元测试与端到端冒烟测试。
- **基座文件只改了 4 处**（明细见 [UPSTREAM_BASE.md](UPSTREAM_BASE.md)）：
  1. `frontend/dashboard.html`：加了侧栏「用户与运营」按钮分组 + CSS/JS 两个引用标签；
  2. `backend/wb_proxy.py`：文件末尾 `_GATEWAY_MODULE_READY` 后加了约 20 行可选挂钩 `_install_optional_modules()`（找不到 `modules/` 时与纯上游无异）；
  3. `backend/wb_management_settings.py` 与 `backend/wb_management_http.py`：`account_pool` 兼容映射与 `_get_accounts` 返回字段小补丁（供模块渠道接口兼容）；
  4. `Dockerfile` 与 `docker-compose.yml`：`Dockerfile` 是上游原版加一行 `COPY modules/` 和构建加速 `ARG GOPROXY`；`docker-compose.yml` 仍是上游单服务 `wb-proxy`，加了模块数据卷和 `WB_MODULE_*` 环境变量。`docker-entrypoint.sh` 与根目录上游启动脚本未改。

如果把 `modules/` 删掉或设 `WB_SUITE_SKIP_MODULES=1` 并还原 `dashboard.html` 的 3 行标签，就是纯上游网关。

---

## ✅ 测试与 CI

```bash
# 模块桥接配置单测
python -m unittest modules.tests.test_bridge -v

# 端到端冒烟（启动上游原版 wb_upgrade.py）
python -X utf8 modules/tests/smoke_module_mount.py

# 上游基座回归测试
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```

实测覆盖：

- 本地冒烟 **12 项断言全 PASS**：基座原生 `dashboard.html` 含内嵌分组且无 `/portal` 跳转；扩展 JS/CSS 正常返回；基座 `/api/external/*` 不被模块抢；无面板令牌调 `/api/admin/users` 401；仅凭基座 `X-Panel-Token` 返回 200（免二次登录）；新建用户自动下发 Key 写入基座 `api_keys`；面板令牌修改套餐成功；同一 keep-alive 连接 8 个请求响应帧全部合法；无 `closed database`；停机端口释放。
- 浏览器实测（Playwright）：在原生面板左侧依次点击 4 个新页签、填写「新建用户」表单提交创建 `demo_user@example.com` 并确认出现在用户列表、切换回上游「模型目录」验证无干扰，全程页面 JS `pageerror` 为 0。
- 上游回归：`settings` 10 项、`accounts` 7 项 0 failed 0 skipped；GitHub Actions `suite-tests` 自动运行上述全部测试。

---

## 📌 已知边界

- **引擎要求 `python`**：进程内模块挂在 Python `wb_proxy.Handler` 上，`WB_GATEWAY_ENGINE` 默认 `python`。切到纯 `go` 对外引擎时基座正常跑，但模块接口与页签数据不可用。
- **模块用量归集有约 1 分钟延迟**：模块按 `usage.poll_seconds`（默认 60s）从基座 `/usage/recent` 拉用量。用户模型调用鉴权和执行都在基座 `/v1`（实时生效），只是模块侧的用户积分汇总延迟最多约一分钟（也可在「运营后台」手动点「立即同步用量」）。
- **模块管理接口鉴权即基座面板令牌**：模块 `/api/admin/*` 只接受基座面板管理员 `X-Panel-Token`（通过后调用模块 `auth=="admin"` 的路由，模块内部管理员标记由此代表管理员权限）。模块普通的终端用户自助 API（例如 `/api/keys`）不在此面板路由下暴露；给终端用户下发 Key 由管理员在「用户管理」里建号自动下发，或结合模块底层接口进一步扩展。
- **两套存储独立**：基座账号与网关用量在 `accounts/`、`usage/`（与上游一致），模块用户/套餐/订单在 `./portal-data/portal.db`。备份时请分别备份（模块页有 SQLite 备份管理接口 `/api/admin/backups` 可用）。

---

## 🔗 上游同步与许可证

- 基座上游：`https://github.com/niyouqianma/workbuddy2api-hub`（commit `680b7031442a3c7b1e5cca764486390d1fd4bf1a`，v2.9.7，MIT；上游 README 注明为 `ardeyouxipianyi/workbuddy2api-hub` 原作者维护版本）。上游 LICENSE 与 README 存于 `docs/upstream/`。
- 模块业务来源：`https://github.com/superarmor998/Workbuddy2API-Hub-Portal`（v0.1.0 业务模块 `wbportal`，MIT）。
- 同步上游网关的步骤与三方 diff 清单见 [docs/UPSTREAM_SYNC.md](docs/UPSTREAM_SYNC.md)。
- 本仓库以 [MIT](LICENSE) 开源；第三方声明见 [NOTICE](NOTICE) 与 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## ⚠️ 免责声明

本软件仅供个人学习、协议研究与本人合法处置范围内的环境使用。非官方客户端接口存在风控与封禁风险，请勿使用主账号、勿共享或转售。支付对接代码接入真实资金前请自行评估合规与安全。因使用产生的后果由使用者自行承担。
