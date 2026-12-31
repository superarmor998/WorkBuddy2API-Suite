# 自研打包体系说明（PACKAGING）

本项目 Releases 里的全部程序包都由**本项目自研打包脚本（根目录 `packaging/` 目录）**在 GitHub Actions 中生成，**不调用上游的 `release/release_tools.py` 或 `release/windows_clean.py`**。上游 `release/` 目录保持上游原版不动，仅作同步参考。

## 1. 目录分工

| 文件 | 归属 | 职责 |
|---|---|---|
| `packaging/builder.py` | 自研 | 核心打包器（`windows` / `portable` / `docker` 三种包） |
| `packaging/prepare_python_runtime.py` | 自研 | 从 astral-sh/python-build-standalone 下载固定版本 CPython 3.12.15，强制 SHA-256 校验后裁剪精简并实测标准库可用 |
| `packaging/launcher/main.go`（含 `go.mod`） | 自研 | 用纯 Go 标准库写的桌面启动器源码，编译出 `WorkBuddy2API-Suite.exe` |
| `packaging/smoke_package.py` | 自研 | 解包后用包内自带 Python 真实启动网关，直连校验 `/health`、`/`、`/user` 和模块扩展 JS |
| `packaging/check_sources.py` | 自研 | 源码收集完整性自检与 Docker zip 打包自检（每次 CI 与每日定时维护执行） |
| `packaging/check_upstream_drift.py` | 自研 | 只读对照上游最新 Release tag 与本仓库基线 commit |

## 2. 与之前复用上游脚本方式的区别

1. **不再依赖 `release/portable.txt` 静态文件清单**：`builder.py` 每次直接扫描 `backend/*.py`、`frontend/**`、`modules/**`（排除测试与缓存）自动收集。以后新增任何模块 `.py` 或静态文件都会自动进入安装包，不会再发生漏登清单导致包内缺模块的问题。
2. **包内目录采用干净的仓库式结构**（上游 `wb_layout.py` 原生支持 `backend/` 与 `frontend/` 同级布局，`wb_proxy.py` 模块挂载器原生查找上级 `modules/`）：
   - `backend/`：全部后端 Python 源码（含上游原版逻辑与模块挂钩）；
   - `frontend/`：集成管理页签与退出按钮的 `dashboard.html` 及 `web/`；
   - `modules/`：完整的模块桥接 `bridge.py`、定时调度 `scheduler.py`、业务包 `wbportal/`、扩展前端 `static/`；
   - `bin/`：对应平台的 `wb-tls-bridge` 与 `wb-gateway` 预编译二进制；
   - Windows 包额外包含：`python/`（自研脚本裁剪的运行时）、`WorkBuddy2API-Suite.exe`（自研启动器）。
3. **自研启动器行为透明可控**（`WorkBuddy2API-Suite.exe`）：
   - 拉起 `python/python.exe -X utf8 -u backend/wb_proxy.py --host 127.0.0.1 --port <端口>`，账号与用量存放在包目录下 `data/accounts` 与 `data/usage`；
   - 后台轮询 `/health`（最长 60 秒），就绪后通过系统默认浏览器打开 `http://127.0.0.1:<端口>/`；
   - 支持 `Ctrl+C` 或窗口退出自动收尾子进程；端口可通过环境变量 `WB_PORT` 覆盖（默认 `8788`）。
4. **可复现与可追溯**：zip 内统一固定时间戳（支持 `SOURCE_DATE_EPOCH` 覆盖），并写入自研元数据文件 `suite-release.json`（记录产品名、版本、上游基座、上游作者、开发者与文件清单）。

## 3. 产物清单（GitHub Release `v3.0.0` 起）

| 文件名 | 包结构 | 启动方式 |
|---|---|---|
| `WorkBuddy2API-Suite-windows-x64-<tag>.zip` | 根目录直接是 exe 与目录（不再嵌套两层目录） | 解压双击 `WorkBuddy2API-Suite.exe` 或 `start-suite.bat` |
| `WorkBuddy2API-Suite-portable-<tag>.zip` | 顶层 `WorkBuddy2API-Suite/`，含 5 平台桥/网关二进制与 Docker 文件 | Linux/macOS 跑 `./start-suite.sh`（用系统 `python3`），或 `docker compose up -d --build` |
| `WorkBuddy2API-Suite-docker-<tag>.zip` | 顶层 `WorkBuddy2API-Suite-<tag>/`，轻量仅部署必需文件 | 解压后 `docker compose up -d --build` |
| `SHA256SUMS` | 以上 zip 的 sha256 清单 | `sha256sum -c SHA256SUMS` |

## 4. 本地手工打包验证命令

在具备 Go 1.24 与 Python 3.12 的环境下（或在 220 的 `golang:1.24-alpine` 容器内交叉编译好 `bin/` 和 exe 后）：

```bash
python packaging/prepare_python_runtime.py --dest runtime-python
python packaging/builder.py windows --tag v3.0.0 --runtime-dir runtime-python --bins bins \
  --launcher WorkBuddy2API-Suite.exe --out dist/WorkBuddy2API-Suite-windows-x64-v3.0.0.zip
python packaging/builder.py portable --tag v3.0.0 --bins bins --out dist/WorkBuddy2API-Suite-portable-v3.0.0.zip
python packaging/builder.py docker --tag v3.0.0 --out dist/WorkBuddy2API-Suite-docker-v3.0.0.zip

# 校验（需先解压到某个目录 dir）
python packaging/smoke_package.py --dir dir --python dir/python/python.exe
```
