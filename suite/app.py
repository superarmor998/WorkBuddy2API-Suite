"""WorkBuddy2API-Suite 单进程应用：一个进程、一个 HTTP 监听端口、一套 Web 入口。

* 内嵌网关运行时（wb_embedded.EmbeddedGatewayRuntime）只初始化网关运行时与后台任务，不开 socket。
* UnifiedHTTPServer 是唯一 HTTP 服务：
    - 门户页面静态资源、/api/*（除 /api/external）、外部客户端的 /v1/* → 门户 Handler
      （/v1/* 走门户自计量代理：鉴权、限流、usage 记账后再转发网关）。
    - 其余路径（网关原生面板 /dashboard、/panel/*、/settings、/accounts、/usage/*、/health、/realm 等）
      以及带正确内部跳转令牌 X-Suite-Internal-Hop 的门户回源请求 → 网关 wb_proxy.Handler。
* 外部用户直接请求 /v1/* 时绝不会绕过门户自计量，因为：
    - proxy.py 转发前白名单过滤客户端请求头，客户端自带的 X-Suite-Internal-Hop 不会透传；
    - 跳转令牌是每次启动随机生成的 32 字节秘密，只存在于本进程环境变量中，永不写盘或回显。
"""

from __future__ import annotations

import io
import logging
import os
import signal
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from suite.bootstrap import prepare_runtime

LOG = logging.getLogger("wb-suite.app")

# 完全由门户处理的精确路径（其余门户 API/静态前缀按前缀匹配）
_PORTAL_EXACT_PATHS = {
    "", "/", "/index.html", "/app.js", "/app.css",
    "/gateway-admin.js", "/favicon.svg",
}
_HOP_HEADER = "X-Suite-Internal-Hop"


def _no_proxy_opener():
    import urllib.request
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _json_response(handler, status, payload):
    import json
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Connection", "close")
    handler.end_headers()
    try:
        handler.wfile.write(body)
        handler.wfile.flush()
    except OSError:
        pass
    handler.close_connection = True


class UnifiedHandler:
    """路由分发混入：继承 wbportal.api.Handler，由子类注入 api 与 gateway_handler_cls。"""

    gateway_handler_cls = None

    def _should_use_portal(self, path: str, method: str) -> bool:
        hop = os.environ.get("WB_SUITE_HOP_TOKEN") or ""
        if hop and (self.headers.get(_HOP_HEADER) or "") == hop:
            return False
        if path in _PORTAL_EXACT_PATHS or path.startswith("/assets/"):
            return True
        if path.startswith("/api/"):
            return not path.startswith("/api/external")
        if path == "/v1" or path.startswith("/v1/"):
            # 网关原生面板（/dashboard）调 /v1/models 等接口时带 X-Panel-Token，
            # 必须直达网关 Handler（由网关校验令牌真伪）；外部用户 Key 走门户自计量代理。
            if (self.headers.get("X-Panel-Token") or "").strip():
                return False
            return True
        return False

    def _dispatch(self, method, head=False):
        path = urlparse(self.path or "").path
        if self._should_use_portal(path, method):
            is_static = (path in _PORTAL_EXACT_PATHS or path.startswith("/assets/"))
            if not is_static and not getattr(self.server, "bootstrap_done", False):
                _json_response(self, 503, {
                    "ok": False, "error": "bootstrapping",
                    "message": "门户初始化中，请稍后重试"})
                return
            return super()._dispatch(method, head=head)
        return self._dispatch_to_gateway(method, head=head)

    def do_OPTIONS(self):
        # 非网关路径走门户 OPTIONS；网关路径交给网关 do_OPTIONS
        path = urlparse(self.path or "").path
        if self._should_use_portal(path, "OPTIONS"):
            return super().do_OPTIONS()
        return self._dispatch_to_gateway("OPTIONS", head=False)

    def _dispatch_to_gateway(self, method, head=False):
        gw_cls = self.gateway_handler_cls
        if gw_cls is None:
            _json_response(self, 503, {"error": {"message": "gateway runtime not ready"}})
            return

        inst = gw_cls.__new__(gw_cls)
        inst.__dict__.update(self.__dict__)
        # 与网关 handle_one_request 完全一致的每请求状态重置（跨 keep-alive 不串状态）
        inst.key_entry = None
        inst._hybrid_verified = False
        inst._json_etag = None
        inst._json_extra_headers = None
        inst._body_consumed = False

        method_name = "do_GET" if head else ("do_" + method)
        fn = getattr(inst, method_name, None)
        if fn is None:
            _json_response(self, 501, {"error": {"message": "Unsupported method"}})
            return

        if head:
            buf = io.BytesIO()
            inst.wfile = _BufferWriter(buf)
            try:
                fn()
            finally:
                raw = buf.getvalue()
                idx = raw.find(b"\r\n\r\n")
                head_bytes = raw[:idx + 4] if idx >= 0 else raw
                try:
                    self.wfile.write(head_bytes)
                    self.wfile.flush()
                except OSError:
                    self.close_connection = True
        else:
            inst.wfile = self.wfile
            try:
                fn()
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True
            except Exception as exc:
                LOG.warning("网关请求处理异常 %s %s：%s", method, self.path, exc)
                self.close_connection = True
            finally:
                self.close_connection = inst.close_connection
                try:
                    self.wfile.flush()
                except OSError:
                    self.close_connection = True

        self.close_connection = inst.close_connection


class _BufferWriter:
    def __init__(self, buf):
        self._buf = buf

    def write(self, data):
        self._buf.write(data)
        return len(data)

    def flush(self):
        return None


def make_unified_handler(portal_handler_cls, api_obj, gateway_handler_cls):
    return type("SuiteUnifiedHandler", (UnifiedHandler, portal_handler_cls), {
        "api": api_obj,
        "gateway_handler_cls": gateway_handler_cls,
        "__module__": "wbportal.api",
    })


class UnifiedHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    request_queue_size = 128
    daemon_threads = True


def build_portal_and_server(cfg, layout, gw_runtime):
    portal_dir = str(cfg["portal_dir"])
    if portal_dir not in sys.path:
        sys.path.insert(0, portal_dir)

    from wbportal import config as config_mod
    from wbportal.api import Api, Handler as PortalHandler
    from wbportal.gateway import GatewayClient
    from wbportal.mailer import Mailer
    from wbportal.service import Portal
    from wbportal.store import Store

    cfg_path = layout["portal"] / "portal.config.json"
    portal_cfg = config_mod.load(str(cfg_path))
    # load() 只补内部键；把进程内运行需要的原生配置保留（没有写盘秘密）
    portal_cfg["database"] = str(layout["portal"] / "portal.db")

    log = logging.getLogger("wbportal")

    def portal_log(message, level="INFO"):
        lvl = getattr(logging, str(level).upper(), logging.INFO)
        log.log(lvl, "%s", message)

    store = Store(portal_cfg["database"])
    mailer = Mailer(portal_cfg, log=portal_log)
    gateway_client = GatewayClient(portal_cfg, store, log=portal_log)
    portal = Portal(portal_cfg, store, gateway_client, mailer, log=portal_log)
    api_obj = Api(portal_cfg, portal, log=portal_log)

    handler_cls = make_unified_handler(PortalHandler, api_obj, gw_runtime.handler_cls)
    httpd = UnifiedHTTPServer((str(portal_cfg["listen_host"]), int(portal_cfg["listen_port"])),
                              handler_cls)
    return httpd, portal, store


class SingleProcessApp:
    """单进程生命周期管理：内嵌网关运行时 + 唯一 HTTP 服务器 + 门户后台同步。"""

    def __init__(self, cfg):
        self.cfg = cfg
        self.stop_event = threading.Event()
        self.httpd = None
        self.portal = None
        self.store = None
        self.gw_runtime = None
        self.server_thread = None

    def _handle_signal(self, signum, frame):
        LOG.info("收到退出信号 %s，开始停机", signum)
        self.stop_event.set()

    def serve(self) -> int:
        layout, secrets_env, _ = prepare_runtime(self.cfg)
        os.environ.update(secrets_env["portal"])

        gateway_dir = str(self.cfg["gateway_dir"])
        if gateway_dir not in sys.path:
            sys.path.insert(0, gateway_dir)

        from wb_embedded import EmbeddedGatewayRuntime

        self.gw_runtime = EmbeddedGatewayRuntime(
            gateway_dir, str(layout["accounts"]), str(layout["usage"]),
            panel_password=secrets_env["panel_password"])
        self.gw_runtime.start()

        self.httpd, self.portal, self.store = build_portal_and_server(
            self.cfg, layout, self.gw_runtime)

        self.server_thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.5},
            name="suite-http", daemon=True)
        self.server_thread.start()

        # HTTP 已在监听：此时门户 bootstrap 调用同端口网关管理接口可直接 200。
        self.portal.bootstrap()
        self.httpd.bootstrap_done = True
        self.portal.start_background()

        signal_names = ["SIGTERM", "SIGINT"]
        if hasattr(signal, "SIGBREAK"):
            signal_names.append("SIGBREAK")
        for name in signal_names:
            sig = getattr(signal, name)
            try:
                signal.signal(sig, self._handle_signal)
            except (ValueError, OSError):
                pass

        port = int(self.cfg["port"])
        LOG.info("WorkBuddy2API-Suite 单进程已就绪：唯一入口 http://%s:%d （内嵌网关同端口运行）",
                 self.cfg["host"], port)

        try:
            while not self.stop_event.wait(0.5):
                if self.server_thread and not self.server_thread.is_alive():
                    LOG.error("HTTP 服务线程异常退出")
                    return 2
            return 0
        finally:
            self.close()

    def close(self) -> None:
        self.stop_event.set()
        if self.portal is not None:
            try:
                self.portal.stop_background()
            except Exception:
                pass
            self.portal = None
        if self.httpd is not None:
            try:
                self.httpd.shutdown()
            except Exception:
                pass
            try:
                self.httpd.server_close()
            except Exception:
                pass
            self.httpd = None
        if self.store is not None:
            try:
                self.store.close()
            except Exception:
                pass
            self.store = None
        if self.gw_runtime is not None:
            try:
                self.gw_runtime.stop()
            except Exception:
                pass
            self.gw_runtime = None
        LOG.info("WorkBuddy2API-Suite 已停止")


def main(argv=None) -> int:
    import argparse
    from suite import __version__
    from suite.config import SuiteConfigError, load_config

    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")

    parser = argparse.ArgumentParser(description="WorkBuddy2API-Suite（单进程网关+门户一体化）")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--config", default=None, help="suite.json 路径")
    parser.add_argument("--data-dir", default=None, help="数据目录")
    parser.add_argument("--host", default=None, help="覆盖监听地址")
    parser.add_argument("--port", type=int, default=None, help="覆盖监听端口")
    parser.add_argument("--check", action="store_true", help="只校验配置与目录，不启动")
    args = parser.parse_args(argv)

    if args.version:
        print(__version__)
        return 0
    if args.port is not None and not (1 <= args.port <= 65535):
        print("port 必须在 1-65535", file=sys.stderr)
        return 2

    try:
        cfg = load_config(args.config, args.data_dir)
    except SuiteConfigError as exc:
        print("配置错误：%s" % exc, file=sys.stderr)
        return 2
    if args.host:
        cfg["host"] = args.host
    if args.port:
        cfg["port"] = args.port

    for label, path in (("gateway_dir", cfg["gateway_dir"]),
                        ("portal_dir", cfg["portal_dir"])):
        if not Path(path).is_dir():
            print("%s 目录不存在：%s" % (label, path), file=sys.stderr)
            return 2

    if args.check:
        print("CHECK OK")
        print("version=%s listen=%s:%s data_dir=%s (single process)" % (
            __version__, cfg["host"], cfg["port"], cfg["data_dir"]))
        return 0

    return SingleProcessApp(cfg).serve()


if __name__ == "__main__":
    sys.exit(main())
