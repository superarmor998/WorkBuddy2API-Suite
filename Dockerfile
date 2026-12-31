# WorkBuddy2API-Suite · 单进程一体化镜像
# 一个 Python 进程同时运行内嵌网关运行时与门户 HTTP 服务，只监听一个端口（默认 8090）。
FROM python:3.12-alpine

ENV TZ=Asia/Shanghai \
    PYTHONUTF8=1 \
    PYTHONUNBUFFERED=1 \
    SUITE_DATA_DIR=/data \
    SUITE_PORT=8090

WORKDIR /app

RUN apk add --no-cache tzdata ca-certificates && \
    cp /usr/share/zoneinfo/${TZ} /etc/localtime && \
    echo "${TZ}" > /etc/timezone && \
    pip install --no-cache-dir PyYAML==6.0.3

# 网关 Python 运行时（目录结构与 wb_layout.py 源码检出布局一致：backend/ + frontend/）
COPY backend/wb_*.py /app/backend/
COPY backend/wb_webgateway/ /app/backend/wb_webgateway/
COPY frontend/dashboard.html /app/frontend/dashboard.html
COPY frontend/web/ /app/frontend/web/

# uTLS 桥第三方许可证
COPY tools/wb-tls-bridge/README.md /app/licenses/wb-tls-bridge/README.md
COPY tools/wb-tls-bridge/licenses/ /app/licenses/wb-tls-bridge/

# 门户
COPY portal/run.py portal/VERSION portal/config.example.json /app/portal/
COPY portal/wbportal/ /app/portal/wbportal/

# 融合层与唯一入口
COPY suite/ /app/suite/
COPY config/suite.example.json /app/config/suite.example.json
COPY run.py VERSION /app/
COPY LICENSE NOTICE THIRD_PARTY_NOTICES.md /app/

RUN mkdir -p /data && chmod 700 /data

VOLUME ["/data"]
EXPOSE 8090

HEALTHCHECK --interval=15s --timeout=5s --start-period=45s --retries=5 \
  CMD ["python", "-m", "suite.healthcheck"]

ENTRYPOINT ["python", "-X", "utf8", "-u", "/app/run.py"]
