# 配置参考（CONFIGURATION）

本方案以 **WorkBuddy2API-Hub 网关**为基座：基座配置与启动完全按上游方式（`accounts/settings.json`、原生面板「设置」、网关启动参数与环境变量）。你的功能模块作为附加模块，只通过 `WB_MODULE_*` 环境变量或模块目录内的 `portal.config.json` 补充配置。

## 1. Docker Compose 环境变量

模板见根目录 `.env.example`（复制为 `.env` 后 `docker compose up -d` 生效）。

| 变量 | 默认值 | 归属 | 说明 |
|---|---|---|---|
| `PUBLISH_PORT` | `8788` | 基座 | 宿主机映射端口，容器内部固定是基座 8788 |
| `WB_GATEWAY_ENGINE` | `python` | 基座 | 基座网关引擎。`python` 时模块挂载生效；`go` 原生引擎由 Go 二进制对外服务、进程内 Python 模块不挂载 |
| `WB_PANEL_PASSWORD` | 空（模块按 `admin` 兜底） | 模块→基座连接 | 网关面板口令。**必须与基座面板口令一致**（基座默认 `admin`；在基座原生面板改过口令后把新口令填到这里重启） |
| `WB_MODULE_DATA_DIR` | 容器 `/app/modules-data` | 模块 | 模块 SQLite、outbox、备份目录。Compose 挂载宿主机 `./portal-data` 到此处 |
| `WB_MODULE_SITE_NAME` | `WorkBuddy2API-Hub` | 模块 | `/portal` 页面标题与站点名 |
| `WB_MODULE_PUBLIC_URL` | 空 | 模块 | 留空时模块按每次请求 Host 自动推导对外地址（IP 直连与域名访问都兼容，推荐）；填固定域名时模块 Host/Origin 校验按它执行 |
| `WB_MODULE_ADMIN_EMAIL` | `admin@portal.local` | 模块 | 模块首次启动创建的管理员邮箱（与基座原生面板账号互不影响） |
| `WB_MODULE_ADMIN_PASSWORD` | 空（自动生成） | 模块 | 模块管理员初始密码，留空自动生成并写入 `<模块数据目录>/bootstrap-admin.txt`（强制首登改密）。不能与邮箱账号部分（如 `admin`）相同 |
| `WB_MODULE_SMTP_BACKEND` | `file` | 模块 | `file`（邮件写入 `portal-data/outbox/*.txt`）/ `smtp` / `console` |
| `WB_MODULE_SMTP_HOST` / `_PORT` / `_TLS` / `_USER` / `_FROM` | 空 / `465` / `ssl` / 空 / `noreply@portal.local` | 模块 | 选 `smtp` 时配置邮件服务器参数 |
| `WB_PORTAL_SMTP_PASSWORD` | 空 | 模块 | SMTP 授权码 |
| `WB_PORTAL_TOTP_KEY` | 自动 | 模块 | TOTP 密钥；留空时模块自动持久化密钥文件 |
| `GOPROXY` | `https://proxy.golang.org,direct` | 构建 | 国内构建可设 `https://goproxy.cn,direct`（Dockerfile 的 Go 编译阶段支持 `ARG GOPROXY`） |

## 2. 基座网关自身的配置与账号

以下全部在**基座原生面板**（默认 `http://127.0.0.1:8788/`）里管理，与纯上游完全一致：

- 登录原生面板、导入/登录模型账号（OAuth / 凭证导入）、管理号池与账号权重；
- 调整出口 realm（国际版 / 国内版）、模型白名单、代理槽、TLS 指纹、签到任务；
- 查看网关原生用量与运行日志。

模块后台的「模型管理 / 网关配置 / 渠道」等管理页通过基座管理面接口读取与下发（所以上面说的 `WB_PANEL_PASSWORD` 一致很重要）。如果改了基座面板口令却没改 `WB_PANEL_PASSWORD`，模块页面本身仍可访问，但模块同步 Key/模型到基座会因基座返回 401 而失败。

## 3. 本地源码直跑时的模块环境变量

本地直接跑上游启动脚本（`start-wb-proxy.bat` / `start-wb-proxy.sh` / `python backend/wb_upgrade.py`）会自动加载 `modules/` 挂钩。默认模块数据目录为仓库下 `portal-data/`，可用环境变量覆盖：

| 变量 | 说明 |
|---|---|
| `WB_MODULE_DATA_DIR` | 覆盖模块数据目录（默认 `<repo>/portal-data`） |
| `WB_SUITE_SKIP_MODULES=1` | 临时禁用模块挂载，纯运行原生网关（调试用） |
