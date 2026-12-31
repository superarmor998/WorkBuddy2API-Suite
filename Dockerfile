# WorkBuddy2API-Suite · All-in-One 镜像
# 内含：WorkBuddy2API-Hub 网关（Python / Go 双引擎 + TLS 指纹桥）+ 门户（控制面 + 前台 + 自计量代理）
# 由 suite/entrypoint.py 作为 PID 1 统一编排两个进程。

# Stage 1: Go/uTLS ClientHello bridge（与上游 Dockerfile.gateway 一致）
FROM golang:1.24-alpine AS tls-bridge
ARG GOPROXY=https://proxy.golang.org,direct
ENV GOPROXY=${GOPROXY}
WORKDIR /src
COPY tools/wb-tls-bridge/go.mod tools/wb-tls-bridge/go.sum* tools/wb-tls-bridge/main.go ./
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /wb-tls-bridge .

# Stage 2: Go gateway engine + managed panel
FROM golang:1.24-alpine AS gateway
ARG GOPROXY=https://proxy.golang.org,direct
ENV GOPROXY=${GOPROXY}
ARG TARGETOS=linux
ARG TARGETARCH=
WORKDIR /src
COPY gateway/go.mod gateway/go.sum ./
COPY gateway/internal/ ./internal/
COPY gateway/cmd/wb-gateway/*.go ./cmd/wb-gateway/
RUN CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build \
    -trimpath -ldflags="-s -w" -o /wb-gateway ./cmd/wb-gateway

# Stage 3: Runtime（Python 3.12 Alpine，网关纯标准库 + PyYAML 供订阅桥可选功能）
FROM python:3.12-alpine

ENV TZ=Asia/Shanghai \
    PYTHONUTF8=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8788 \
    WB_GATEWAY_ENGINE=python \
    SUITE_DATA_DIR=/data \
    SUITE_PORTAL_HOST=0.0.0.0 \
    SUITE_PORTAL_PORT=8090 \
    SUITE_GATEWAY_HOST=0.0.0.0 \
    SUITE_GATEWAY_PORT=8788

WORKDIR /app

RUN apk add --no-cache tzdata ca-certificates && \
    cp /usr/share/zoneinfo/${TZ} /etc/localtime && \
    echo "${TZ}" > /etc/timezone && \
    pip install --no-cache-dir PyYAML==6.0.3

# --- 网关（上游目录结构） ---
COPY backend/wb_*.py frontend/dashboard.html ./
COPY frontend/web/ ./web/
COPY backend/wb_webgateway/ ./wb_webgateway/
COPY --from=gateway /wb-gateway /app/bin/wb-gateway
COPY --from=tls-bridge /wb-tls-bridge /app/bin/wb-tls-bridge
COPY tools/wb-tls-bridge/README.md /app/licenses/wb-tls-bridge/README.md
COPY tools/wb-tls-bridge/licenses/ /app/licenses/wb-tls-bridge/

# --- 门户（wbportal 包 + run.py） ---
COPY portal/run.py portal/VERSION portal/config.example.json /app/portal/
COPY portal/wbportal/ /app/portal/wbportal/

# --- Suite 融合编排层 ---
COPY suite/ /app/suite/
COPY config/suite.example.json /app/config/suite.example.json
COPY VERSION /app/SUITE_VERSION

RUN mkdir -p /data /app/accounts /app/usage /app/subbridge-data && chmod 700 /data

# 注意：刻意不设置 WB_DOCKER_UPGRADE=1。
# 一体化镜像的版本升级通过重建/拉取镜像完成，不做容器内自更新覆盖单进程文件树。
VOLUME ["/data"]

EXPOSE 8090 8788

HEALTHCHECK --interval=15s --timeout=5s --start-period=45s --retries=5 \
  CMD ["python", "-m", "suite.healthcheck"]

ENTRYPOINT ["python", "-X", "utf8", "-u", "-m", "suite.entrypoint"]
