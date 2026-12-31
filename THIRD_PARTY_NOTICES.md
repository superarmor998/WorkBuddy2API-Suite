# 第三方组件与许可证说明

本仓库自身以 [MIT](LICENSE) 许可开源。融合的一体化镜像中编译或包含了以下第三方组件，
其各自许可证继续适用：

## 1. Go/uTLS ClientHello 桥（`tools/wb-tls-bridge/`）

- 桥源码本身为 MIT，版权归属见 `tools/wb-tls-bridge/README.md`（含 Sliverkiss、
  linguo2625469、misakano7545）以及 `docs/upstream/` 备份。
- 运行时镜像内保留完整许可证文本：`/app/licenses/wb-tls-bridge/`（由
  `Dockerfile` 从 `tools/wb-tls-bridge/README.md` 和 `tools/wb-tls-bridge/licenses/` 拷贝），
  其中包括 `utls.txt`、`brotli.txt`、`compress.txt`、`x-crypto.txt`、`x-sys.txt`。

## 2. Go 网关（`gateway/`）

`gateway/go.mod` 声明的 Go 依赖及其上游仓库（许可证文本见各模块源码根目录的 LICENSE）：

| Go 模块 | 版本 | 上游仓库 |
|---|---|---|
| `modernc.org/sqlite` | v1.34.5 | https://gitlab.com/cznic/sqlite |
| `modernc.org/libc` | v1.55.3 | https://gitlab.com/cznic/libc |
| `modernc.org/mathutil` | v1.6.0 | https://gitlab.com/cznic/mathutil |
| `modernc.org/memory` | v1.8.0 | https://gitlab.com/cznic/memory |
| `golang.org/x/sys` | v0.22.0 | https://cs.opensource.google/go/x/sys |
| `github.com/dustin/go-humanize` | v1.0.1 | https://github.com/dustin/go-humanize |
| `github.com/google/uuid` | v1.6.0 | https://github.com/google/uuid |
| `github.com/mattn/go-isatty` | v0.0.20 | https://github.com/mattn/go-isatty |
| `github.com/ncruces/go-strftime` | v0.1.9 | https://github.com/ncruces/go-strftime |
| `github.com/remyoudompheng/bigfft` | v0.0.0-20230129092748-24d4a6f8daec | https://github.com/remyoudompheng/bigfft |

## 3. Python 依赖

网关与门户运行时本体仅依赖 Python 标准库；镜像中为订阅桥可选功能安装 `PyYAML==6.0.3`
（MIT，https://github.com/yaml/pyyaml）。
