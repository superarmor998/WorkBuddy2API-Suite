# 配置与环境变量参考（CONFIGURATION）

一体化模式下只需管一套配置：`suite.json` 或环境变量。门户自己的 `portal.config.json` 由
`suite/bootstrap.py` 每次启动自动生成到 `<data_dir>/portal/portal.config.json`（0600），
手工改这个自动文件会在下次重启被覆盖——请改 `suite.json` 或环境变量。

## 1. 环境变量（最常用，适合 Compose）

| 变量 | 默认值 | 说明 |
|---|---|---|
| `SUITE_PUBLIC_URL` | 空 | 对外访问地址，如 `http://192.168.1.10:8090` 或 `https://api.example.com`。设置后 Host/Origin 校验严格按它执行 |
| `SUITE_ALLOWED_HOSTS` | 空 | 逗号分隔的 Host 白名单；未设 `public_url` 但设了它则严格按白名单 |
| `SUITE_OPEN_HOST` | `true` | 未填 `public_url` 和 `allowed_hosts` 时是否允许任意 Host（自托管内网方便开箱；公网建议设 `public_url`） |
| `SUITE_PORTAL_PORT` / `SUITE_PUBLISH_PORT` | `8090` | 前者是容器内监听端口，后者是 Compose 映射到宿主机的端口（`SUITE_PUBLISH_PORT` 改对外端口即可） |
| `SUITE_GATEWAY_PORT` | `8788` | 容器内网关端口 |
| `SUITE_GATEWAY_HOST` | `127.0.0.1`（镜像内 `0.0.0.0`） | 网关绑定地址；Compose 默认设 `0.0.0.0` 以配合宿主机端口映射 |
| `SUITE_GATEWAY_BIND` | `127.0.0.1:8788` | Compose 宿主机侧网关绑定，默认仅本机回环；改 `8788` 则局域网可直连网关面板 |
| `WB_GATEWAY_ENGINE` / `SUITE_GATEWAY_ENGINE` | `python` | `python` / `go` / `hybrid` |
| `SUITE_USAGE_MODE` | `portal` | `portal`（自计量代理，推荐）/ `file` / `sqlite` / `http` |
| `SUITE_ADMIN_EMAIL` | `admin@portal.local` | 首次启动创建的管理员邮箱 |
| `SUITE_ADMIN_PASSWORD` / `WB_ADMIN_PASSWORD` | 空 | 管理员初始密码；留空自动生成并写入 `runtime/portal/bootstrap-admin.txt`（强制首登改密）。密码不能与邮箱 `admin` 前缀相同且至少 8-10 位（按门户强度规则） |
| `SUITE_PANEL_PASSWORD` / `WB_PANEL_PASSWORD` | 空 | 网关面板口令；留空自动生成并持久化到 `runtime/secrets/panel_password`，重启不变，门户自动使用 |
| `SUITE_SMTP_BACKEND` | `file` | `file`（邮件落盘到 `runtime/outbox/*.txt`，内网开箱默认）/ `smtp` / `console` |
| `WB_PORTAL_SMTP_PASSWORD` | 空 | SMTP 授权码（`backend=smtp` 时） |
| `WB_PORTAL_TOTP_KEY` | 空 | TOTP 加密密钥；留空自动生成并持久化到 `runtime/secrets/totp.key` |
| `SUITE_DATA_DIR` | `/data`（容器）或 `./runtime`（本地） | 持久化数据根目录 |
| `SUITE_CONFIG` | 自动探测 | 指定 `suite.json` 路径（也可挂载到 `/app/suite.json`） |
| `GOPROXY` | `https://proxy.golang.org,direct` | 构建镜像时 Go 模块代理，国内可设 `https://goproxy.cn,direct` |

## 2. `suite.json` 字段

模板见 [config/suite.example.json](../config/suite.example.json)。完整字段与默认值：

| 字段 | 类型/默认 | 说明 |
|---|---|---|
| `site_name` / `site_tagline` | `"WorkBuddy2API-Suite"` | 门户站点名与标语 |
| `data_dir` | `""` | 留空按环境变量/默认目录；相对路径相对 `suite.json` 所在目录 |
| `public_url` / `allowed_hosts` / `local_dev_open_host` | `""` / `[]` / `true` | Host 与 Origin 门禁 |
| `portal_host` / `portal_port` | `"0.0.0.0"` / `8090` | 门户监听 |
| `gateway_host` / `gateway_port` / `gateway_engine` | `"127.0.0.1"` / `8788` / `"python"` | 网关监听与引擎 |
| `gateway_dir` / `portal_dir` | `""` | 源码目录覆盖，一般留空自动探测（本地 `<repo>/backend`、`<repo>/portal`，镜像 `/app`、`/app/portal`） |
| `usage_mode` | `"portal"` | 见上表 |
| `admin.email` / `admin.password` | `"admin@portal.local"` / `""` | 管理员初始配置；`password` 建议用环境变量传入 |
| `gateway.panel_password` / `gateway.timeout_seconds` / `gateway.public_base_url` / `gateway.realm` | `""` / `30` / `""` / `""` | 网关面板与目录参数；`realm` 允许 `""` / `intl` / `cn` / `codearts` / `raccoon` |
| `smtp.backend` / `host` / `port` / `tls` / `username` / `from_address` / `from_name` | `"file"` / `""` / `465` / `"ssl"` / … | 邮件配置 |
| `registration.*` | 开放注册、默认 500000 月度内部单位 | 同门户原配置 |
| `models.new_models_visible` / `enforce_visibility` | `true` / `true` | 一体化默认新同步模型直接上架广场；改 `false` 则每次都要管理员手动上架 |
| `quota.*` | `enforce: true`、`default_concurrency: 2` | 配额同步与默认并发 |
| `security.*` | `admin_totp_required: false`、`cookie_secure: "auto"` | 管理后台强制 TOTP 与 Cookie Secure 策略 |

## 3. 邮件后端选择

- 内网试用 / 本地开发（默认 `file`）：验证码邮件写入 `runtime/outbox/<时间戳>.txt`，
  用 `cat runtime/outbox/<最新文件>.txt` 即可读到 6 位验证码。也可在门户 `console` 后端下看容器日志。
- 公网运营（`backend=smtp`）：配置 SMTP 主机、端口、账号与 `WB_PORTAL_SMTP_PASSWORD`，
  此时门户自动把 `security.allow_console_otp` 关闭，防止验证码泄到日志或文件。
