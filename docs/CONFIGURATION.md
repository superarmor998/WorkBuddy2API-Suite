# 配置与环境变量参考（CONFIGURATION）

一体化单进程模式只有**一个配置入口**：根目录 `suite.json`（可选）+ 环境变量。
门户自己的 `portal.config.json` 由 `suite/bootstrap.py` 每次启动自动生成到 `<data_dir>/portal/portal.config.json`（0600），
手工修改它会在下次重启被覆盖——请改 `suite.json` 或环境变量。

## 1. 最常用环境变量（`.env`）

| 变量 | 默认值 | 说明 |
|---|---|---|
| `SUITE_PUBLISH_PORT` | `8090` | **Docker Compose 映射到宿主机的唯一对外端口**（如改为 `18091`） |
| `SUITE_PORT` | `8090` | **程序监听端口**（默认本地和容器内都是 8090；本地直跑改端口用这个） |
| `SUITE_PUBLIC_URL` | 空 | 对外完整访问地址，例如 `http://192.168.1.10:8090` 或 `https://api.example.com`。设置后 Host/Origin/CSRF 严格按它校验 |
| `SUITE_ALLOWED_HOSTS` | 空 | 逗号分隔的 Host 白名单；留空且已填 `public_url` 时按 `public_url` 主机名 + `127.0.0.1`/`localhost` 自动推导 |
| `SUITE_OPEN_HOST` | `true` | 未填 `public_url` 和 `allowed_hosts` 时是否允许任意 Host 访问（内网开箱方便；公网建议填 `public_url`） |
| `SUITE_SITE_NAME` | `WorkBuddy2API-Suite` | 门户左上角与页面标题显示的站点名 |
| `SUITE_ADMIN_EMAIL` | `admin@portal.local` | 首次启动创建的管理员邮箱 |
| `SUITE_ADMIN_PASSWORD` / `WB_ADMIN_PASSWORD` | 空 | 管理员初始密码。留空则自动生成并写入 `runtime/portal/bootstrap-admin.txt`（强制首登改密）。不能与邮箱账号部分（如 `admin`）相同 |
| `SUITE_PANEL_PASSWORD` / `WB_PANEL_PASSWORD` | 空 | 网关原生面板口令。用于门户「运营后台 → 网关控制台」登录。留空自动生成并持久化到 `runtime/secrets/panel_password`，重启不变，门户自动使用 |
| `SUITE_SMTP_BACKEND` | `file` | `file`（默认，邮件写入 `runtime/outbox/*.txt`）/ `smtp` / `console` |
| `WB_PORTAL_SMTP_PASSWORD` | 空 | SMTP 授权码（`backend=smtp` 时） |
| `WB_PORTAL_TOTP_KEY` | 空 | TOTP 加密密钥，留空自动生成并持久化到 `runtime/secrets/totp.key` |
| `SUITE_DATA_DIR` | 容器 `/data`、本地 `./runtime` | 全部持久化数据的根目录 |
| `SUITE_CONFIG` | 自动探测 | 指定 `suite.json` 路径（也可挂载到 `/app/suite.json`） |

## 2. `suite.json` 字段

模板见 [config/suite.example.json](../config/suite.example.json)。

| 字段 | 默认值 | 说明 |
|---|---|---|
| `host` / `port` | `"0.0.0.0"` / `8090` | **唯一的监听地址与端口**（没有第二个网关端口） |
| `data_dir` | `""`（自动） | 数据目录，相对路径相对 `suite.json` 所在目录解析 |
| `site_name` / `site_tagline` | `"WorkBuddy2API-Suite"` / 标语 | 站点名与副标题 |
| `public_url` / `allowed_hosts` / `local_dev_open_host` | `""` / `[]` / `true` | Host 与 Origin 门禁 |
| `gateway_dir` / `portal_dir` | `""`（自动） | 源码目录，本地默认 `<repo>/backend` 与 `<repo>/portal`，容器 `/app/backend` 与 `/app/portal` |
| `admin.email` / `admin.password` | `"admin@portal.local"` / `""` | 管理员初始配置（密码推荐环境变量传入） |
| `gateway.panel_password` / `gateway.timeout_seconds` / `gateway.realm` | `""` / `30` / `""` | 网关面板口令（推荐环境变量）、超时、默认出口 realm（`""`/`intl`/`cn`/`codearts`/`raccoon`） |
| `smtp.*` | `backend=file` | SMTP 主机/端口/加密方式/账号/发件地址/发件名 |
| `registration.*` | 开放注册、默认 500000 月度内部额度 | 同门户原配置 |
| `models.new_models_visible` / `enforce_visibility` | `true` / `true` | 新同步模型默认直接上架模型广场；改 `false` 则每次要管理员在「模型管理」手动上架 |
| `quota.*` | `enforce=true`、`default_concurrency=2` | 配额同步与 Key 默认并发 |
| `security.*` | `admin_totp_required=false`、`cookie_secure="auto"` | 管理后台强制 TOTP 与 Cookie 策略 |

## 3. 用量与计费口径（单进程固定自计量）

在单进程一体化模式下，外部客户端访问 `/v1/*` 一律由门户 `proxy.py` 自计量代理处理：
- 校验用户 `sk-wb-` Key 摘要、套餐并发、RPM/TPM/TPD；
- 转发给同端口内嵌网关并解析响应 `usage`，写入门户 SQLite；
- 用户在「总览 / 用量洞察」看到的数字就是门户记账口径。

网关原生面板自身的统计（在「网关控制台」或 `/dashboard` 里看到的「网关调用量」）来自网关自己的账本，两套账本互不改写。

## 4. 邮件与验证码读取

- 内网/本地默认（`file` 后端）：验证码写入 `runtime/outbox/<时间戳>.txt`。
  ```bash
  ls -t runtime/outbox/ | head -1 | xargs -I{} cat runtime/outbox/{}
  ```
- 公网 SMTP：在 `suite.json` 的 `smtp` 填 `host`、`port`、`username`、`tls`（`ssl` 或 `starttls`）、`from_address`，
  并用环境变量提供 `WB_PORTAL_SMTP_PASSWORD`；设置 `SUITE_SMTP_BACKEND=smtp`。
