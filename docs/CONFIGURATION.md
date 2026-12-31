# 配置参考（CONFIGURATION）

集成后只有**一套主程序**：上游网关基座（默认端口 8788），你的模块随基座自动加载。基座网关本身的所有配置（账号、出口、模型勾选、代理、TLS、签到任务）全部在基座原生面板里配置，与纯上游完全一致。

## 1. Docker Compose 环境变量（`.env`）

模板见根目录 `.env.example`。

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PUBLISH_PORT` | `8788` | 宿主机映射端口（容器内基座固定 8788） |
| `WB_GATEWAY_ENGINE` | `python` | 基座网关引擎。`python` 时模块挂载生效（默认）；`go` 原生对外引擎下 Python 进程内模块不挂载 |
| `WB_PANEL_PASSWORD` | 空（模块按 `admin` 连接） | **基座面板口令**。模块内部通过这个口令登录基座 `/panel/login` 来同步 Key/模型/用量。基座默认口令是 `admin`；若在基座面板改了密码，把新密码填到这里并 `docker compose up -d` |
| `WB_MODULE_DATA_DIR` | 容器 `/app/modules-data` | 模块数据库、备份与 outbox 目录（Compose 映射宿主机 `./portal-data`） |
| `WB_MODULE_SITE_NAME` | `WorkBuddy2API-Hub` | 模块在内部记录和公开展示使用的站点名 |
| `WB_MODULE_ADMIN_EMAIL` | `admin@portal.local` | 模块数据里的内部管理员账号（用于承载后台审计记录与归属；模块面板集成页本身用基座面板令牌登录，不需要单独登录它） |
| `WB_MODULE_ADMIN_PASSWORD` | 空（自动生成） | 上述模块内部管理员账号的初始密码（留空自动生成写入 `portal-data/bootstrap-admin.txt`；如果你单独用模块接口测试需要它时可查） |
| `WB_MODULE_SMTP_BACKEND` | `file` | 模块邮件后端：`file`（邮件写 `portal-data/outbox/*.txt`）/ `smtp` / `console` |
| `WB_PORTAL_SMTP_PASSWORD` | 空 | 模块 SMTP 授权码（配了真实 SMTP 后端时用于给用户发邮件验证码） |
| `WB_PORTAL_TOTP_KEY` | 自动 | 模块 TOTP 密钥（自动持久化） |
| `GOPROXY` | `https://proxy.golang.org,direct` | 构建镜像 Go 依赖代理，国内默认 `.env.example` 里给 `https://goproxy.cn,direct` |

## 2. 日常使用要关心的只有一件事

**改基座面板口令要同步给模块环境变量**：基座原生面板的登录口令存在基座 `accounts/settings.json` 里。如果你在原生面板「设置 → 修改面板密码」里把 `admin` 改成了新密码，请同步在 `.env` 设置 `WB_PANEL_PASSWORD=<新密码>` 并执行 `docker compose up -d`，否则模块后台通过 API 读写基座 Key/模型时会被基座拒绝 401（集成页「用户管理/模型广场/运营后台」里看到的基座网关连接状态也会提示异常）。

## 3. 本地直跑的环境变量

本地跑上游 `start-wb-proxy.bat` / `start-wb-proxy.sh` 时模块自动挂载：
- 模块数据目录默认 `<仓库>/portal-data/`（可用 `WB_MODULE_DATA_DIR` 覆盖）；
- 临时禁用模块：设 `WB_SUITE_SKIP_MODULES=1` 启动，即为纯上游网关。

## 4. 定时任务错峰与周期调度环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `WB_SCHEDULE_JITTER_MINUTES` | `12` | 基座签到排程整点随机错峰分钟（仅在 `settings.json` 从未配置 `checkin_jitter_minutes` 时补入，不覆盖管理员配置） |
| `WB_SCHEDULE_CHECKIN_HOURS` | 空 | 显式设置如 `8,20` 时写入基座签到小时 |
| `WB_MODULE_SCHED_JITTER` | `0.1` | 模块周期任务间隔抖动比例（0–0.5） |
| `WB_MODULE_SCHED_STARTUP_GRACE` | `5` | 模块任务启动首轮延迟附加网络宽限秒数 |
| `WB_MODULE_SCHED_BACKOFF_CAP` | `1800` | 模块任务连续失败退避重试上限秒数 |

定时任务的实时状态可在管理端「运营后台」页顶部查看并手动触发。详见 [SCHEDULER.md](SCHEDULER.md)。
