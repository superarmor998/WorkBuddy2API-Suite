"""把用户门户功能模块挂载到上游 WorkBuddy2API-Hub 网关的 Handler 上。

基座保持不变的部分：
* 进程与启动器：上游 wb_upgrade.py / wb_proxy.py（Docker 为上游原版 docker-entrypoint.sh）。
* 端口：只有基座自己的 HTTP 端口（默认 8788），模块不监听任何新端口。
* 首页与原生面板：`/` 仍是上游原生 dashboard.html，仅在页面右下角注入一个通往 `/portal` 的入口按钮。
* 数据面：`/v1/*` 完全交给基座原生 Handler 处理（支持 Python / Go 原生引擎的 `python` 主进程）。
* 面板管理接口：`/panel/*`、`/settings*`、`/accounts*`、`/usage/*`、`/health` 全部仍走基座原生逻辑。

模块新增的部分（只做增量，不与基座抢路由）：
* 页面：`/portal`（以及静态资源 `/portal-assets/*`），用户注册登录、自助 Key、模型广场、用量、套餐充值。
* 模块 API：`/api/*`（上游自身仅使用 `/api/external/*`，已明确排除，零路由冲突）。
* 模块与基座的内部协作：模块通过 GatewayClient 连基座回环地址 `http://127.0.0.1:<基座端口>`，
  用 upsert（deleted_api_key_ids=[]）把用户 Key 下发进基座 `api_keys`，用 `usage.source="http"`
  从基座 `/usage/recent` 读取用量记入门户用户账本。
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

LOG = logging.getLogger("wb-modules.bridge")

MODULE_DIR = Path(__file__).resolve().parent
WEB_DIR = (MODULE_DIR / "wbportal" / "web").resolve()

_STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".webmanifest": "application/manifest+json",
    ".json": "application/json; charset=utf-8",
}

_ENTRY_ANCHOR = (
    '<a href="/portal" target="_blank" rel="noopener" '
    'style="position:fixed;right:22px;bottom:22px;z-index:99999;display:inline-block;'
    'padding:12px 20px;border-radius:999px;background:#5b45e0;color:#ffffff;font-size:14px;'
    'font-weight:600;text-decoration:none;box-shadow:0 6px 20px rgba(91,69,224,.35);'
    'font-family:system-ui,-apple-system,sans-serif;">用户门户 / 运营模块 →</a>'
)

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

_STATE_LOCK = threading.RLock()
_PORT_EVENT = threading.Event()
_READY = threading.Event()
_BOUND_PORT = int(os.environ.get("PORT") or "8788")

_API_OBJ = None
_PORTAL_HANDLER_CLS = None
_PORTAL_OBJ = None
_STORE_OBJ = None
_BOOT_ERROR = ""
_BOOT_THREAD_STARTED = False


def _module_data_dir() -> Path:
    env = (os.environ.get("WB_MODULE_DATA_DIR") or "").strip()
    if env:
        return Path(env).expanduser().resolve()
    if Path("/app/modules").is_dir():
        return Path("/app/modules-data")
    return (MODULE_DIR.parent / "portal-data").resolve()


def _send_module_json(handler, status, payload):
    import json
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    if status >= 500:
        handler.send_header("Retry-After", "2")
        handler.close_connection = True
        handler.send_header("Connection", "close")
    handler.end_headers()
    try:
        if getattr(handler, "command", "") != "HEAD":
            handler.wfile.write(body)
            handler.wfile.flush()
    except OSError:
        handler.close_connection = True


def _send_bytes(handler, status, data, content_type, cache_control="no-cache"):
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", cache_control)
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("X-Frame-Options", "DENY")
    handler.end_headers()
    try:
        if getattr(handler, "command", "") != "HEAD":
            handler.wfile.write(data)
            handler.wfile.flush()
    except OSError:
        handler.close_connection = True


def _serve_module_index(handler):
    try:
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    except OSError as exc:
        _send_module_json(handler, 500, {"ok": False, "message": "模块页面缺失：%s" % exc})
        return
    html = (html.replace('href="/app.css"', 'href="/portal-assets/app.css"')
                .replace('src="/app.js"', 'src="/portal-assets/app.js"')
                .replace('src="/gateway-admin.js"', 'src="/portal-assets/gateway-admin.js"')
                .replace('href="/favicon.svg"', 'href="/portal-assets/favicon.svg"'))
    _send_bytes(handler, 200, html.encode("utf-8"), "text/html; charset=utf-8", "no-cache")


def _serve_module_asset(handler, path):
    try:
        rel = urllib.parse.unquote(path[len("/portal-assets/"):], encoding="utf-8", errors="strict")
    except Exception:
        _send_module_json(handler, 400, {"ok": False, "message": "路径编码错误"})
        return
    parts = [p for p in rel.replace("\\", "/").split("/") if p]
    if not parts or any(p.startswith(".") or p == ".." for p in parts) or "\x00" in rel:
        _send_module_json(handler, 404, {"ok": False, "message": "not found"})
        return
    web_root = os.path.realpath(str(WEB_DIR))
    full = os.path.realpath(os.path.join(web_root, *parts))
    if full != web_root and not full.startswith(web_root + os.sep):
        _send_module_json(handler, 404, {"ok": False, "message": "not found"})
        return
    if not os.path.isfile(full):
        _send_module_json(handler, 404, {"ok": False, "message": "not found"})
        return
    ext = os.path.splitext(full)[1].lower()
    ctype = _STATIC_TYPES.get(ext, "application/octet-stream")
    try:
        raw = Path(full).read_bytes()
    except OSError as exc:
        _send_module_json(handler, 500, {"ok": False, "message": str(exc)})
        return
    if ext == ".js":
        text = raw.decode("utf-8")
        text = text.replace('"/assets/', '"/portal-assets/assets/').replace("'/assets/", "'/portal-assets/assets/")
        raw = text.encode("utf-8")
    _send_bytes(handler, 200, raw, ctype, "public, max-age=60")


def _serve_base_dashboard_with_entry(handler, call_super_get):
    """调用基座原生 do_GET 生成首页，注入通往 /portal 的入口链接，不改磁盘上的 dashboard.html。"""
    buf = io.BytesIO()
    orig_wfile = handler.wfile
    # 上游 _dashboard 在客户端支持时发 gzip 压缩流；我们要在 HTML 中注入入口按钮，
    # 因此强制 identity 未压缩传输并去掉 If-None-Match，保证拿到完整明文 HTML。
    saved_ae = handler.headers.get("Accept-Encoding")
    try:
        if "Accept-Encoding" in handler.headers:
            del handler.headers["Accept-Encoding"]
        handler.headers["Accept-Encoding"] = "identity"
        if "If-None-Match" in handler.headers:
            del handler.headers["If-None-Match"]
        handler.wfile = buf
        call_super_get()
    finally:
        handler.wfile = orig_wfile
        if "Accept-Encoding" in handler.headers:
            del handler.headers["Accept-Encoding"]
        if saved_ae is not None:
            handler.headers["Accept-Encoding"] = saved_ae
    raw = buf.getvalue()
    idx = raw.find(b"\r\n\r\n")
    if idx < 0:
        orig_wfile.write(raw)
        orig_wfile.flush()
        return
    head = raw[:idx + 4].decode("iso-8859-1")
    body_bytes = raw[idx + 4:]
    content_type_match = re.search(r"(?im)^Content-Type:\s*([^\r\n]+)", head)
    is_html = content_type_match and "text/html" in content_type_match.group(1).lower()
    if is_html:
        text = body_bytes.decode("utf-8", "replace")
        anchor = _ENTRY_ANCHOR
        if "</body>" in text:
            text = text.replace("</body>", anchor + "</body>", 1)
        else:
            text += anchor
        body_bytes = text.encode("utf-8")
        head = re.sub(r"(?im)^Content-Length:\s*\d+\s*\r\n", "Content-Length: %d\r\n" % len(body_bytes), head)
        head = re.sub(r"(?im)^Transfer-Encoding:[^\r\n]*\r\n", "", head)
        head = re.sub(r"(?im)^Content-Encoding:[^\r\n]*\r\n", "", head)
        head = re.sub(r"(?im)^Connection:[^\r\n]*\r\n", "", head)
        head = head.replace("\r\n\r\n", "\r\nConnection: close\r\n\r\n", 1)
        handler.close_connection = True
    out = head.encode("iso-8859-1") + body_bytes
    handler.wfile.write(out)
    handler.wfile.flush()


def _note_port(server):
    try:
        port = int(server.server_address[1])
    except Exception:
        return
    global _BOUND_PORT
    with _STATE_LOCK:
        _BOUND_PORT = port
    _PORT_EVENT.set()


def _build_portal_config(port, data_dir):
    """生成模块配置：数据库在独立模块目录，网关指向基座回环地址，用量走 http 拉基座 /usage/recent。"""
    modules_path = str(MODULE_DIR)
    if modules_path not in sys.path:
        sys.path.insert(0, modules_path)
    from wbportal import config as config_mod
    from wbportal import security as security_mod

    smtp_backend = (os.environ.get("WB_MODULE_SMTP_BACKEND") or "file").strip().lower()
    admin_email = (os.environ.get("WB_MODULE_ADMIN_EMAIL") or "admin@portal.local").strip()
    admin_password = (os.environ.get("WB_MODULE_ADMIN_PASSWORD")
                      or os.environ.get("WB_ADMIN_PASSWORD") or "").strip()
    if admin_password:
        problem = security_mod.password_problem(admin_password, admin_email, 8)
        if problem:
            raise RuntimeError("模块管理员密码强度不足：%s" % problem)

    public_url = (os.environ.get("WB_MODULE_PUBLIC_URL") or "").strip().rstrip("/")
    allowed_hosts = []
    if public_url:
        host = (urllib.parse.urlsplit(public_url).hostname or "").lower()
        allowed_hosts = [h for h in (host, "127.0.0.1", "localhost") if h]

    panel_password = (os.environ.get("WB_PANEL_PASSWORD") or "").strip() or "admin"
    outbox = data_dir / "outbox"
    outbox.mkdir(parents=True, exist_ok=True)

    cfg = {
        "site_name": os.environ.get("WB_MODULE_SITE_NAME") or "WorkBuddy2API-Hub",
        "site_tagline": "一个 Key，连接你的模型工作流",
        "listen_host": "127.0.0.1",
        "listen_port": int(port),
        "public_url": public_url,
        "allowed_hosts": allowed_hosts,
        "trusted_proxies": ["127.0.0.1", "::1"],
        "database": str(data_dir / "portal.db"),
        "gateway": {
            "base_url": "http://127.0.0.1:%d" % int(port),
            "panel_password": panel_password,  # 明文只在内存（不写配置盘；环境变量未设时为空）
            "panel_password_env": "WB_PANEL_PASSWORD",
            "service_key_name": "portal-service（门户自动创建）",
            "timeout_seconds": 30,
            "verify_tls": True,
            "public_base_url": "",  # 留空 → 模块 UI 展示同端口基座 /v1，恰是基座真实模型接口
            "realm": "",
        },
        "public_gateway_path": "/v1",
        "smtp": {
            "backend": smtp_backend,
            "host": os.environ.get("WB_MODULE_SMTP_HOST") or "",
            "port": int(os.environ.get("WB_MODULE_SMTP_PORT") or "465"),
            "tls": os.environ.get("WB_MODULE_SMTP_TLS") or "ssl",
            "username": os.environ.get("WB_MODULE_SMTP_USER") or "",
            "password_env": "WB_PORTAL_SMTP_PASSWORD",
            "from_address": os.environ.get("WB_MODULE_SMTP_FROM") or "noreply@portal.local",
            "from_name": "WorkBuddy2API-Hub",
            "outbox_dir": str(outbox),
        },
        "registration": {"enabled": True},
        "security": {
            "cookie_secure": "auto",
            "allow_console_otp": smtp_backend != "smtp",
            "allow_private_targets": True,
            "allow_any_host": not bool(public_url or allowed_hosts),
            "admin_totp_required": False,
        },
        "models": {"new_models_visible": True, "enforce_visibility": True},
        "quota": {"enforce": True, "sync_seconds": 60, "default_concurrency": 2},
        "usage": {"source": "http", "usage_dir": str(data_dir), "poll_seconds": 60},
        "bootstrap": {
            "admin_email": admin_email,
            "admin_password_env": "WB_MODULE_ADMIN_PASSWORD",
            "admin_password": admin_password,  # 仅内存；下面统一写盘后清空内存快照里的副本
        },
    }

    # 门户 config.py 的 panel_password 与 bootstrap.admin_password 环境变量优先：
    # 为避免把明文写进 JSON，这里写入不含明文的落盘配置，再直接在内存 cfg 上注入。
    safe_cfg = json.loads(json.dumps(cfg, ensure_ascii=False))
    safe_cfg["gateway"]["panel_password"] = ""
    safe_cfg["gateway"]["panel_password_env"] = "WB_MODULE_INTERNAL_PANEL_PW"
    safe_cfg["bootstrap"]["admin_password"] = ""
    safe_cfg["bootstrap"]["admin_password_env"] = "WB_MODULE_INTERNAL_ADMIN_PW"
    cfg_file = data_dir / "portal.config.json"
    tmp_file = data_dir / "portal.config.json.tmp"
    tmp_file.write_text(json.dumps(safe_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp_file), str(cfg_file))
    try:
        os.chmod(str(cfg_file), 0o600)
    except OSError:
        pass

    os.environ["WB_MODULE_INTERNAL_PANEL_PW"] = panel_password
    os.environ["WB_MODULE_INTERNAL_ADMIN_PW"] = admin_password
    loaded = config_mod.load(str(cfg_file))
    loaded["database"] = str(data_dir / "portal.db")
    return loaded


def _bootstrap_modules(port):
    global _API_OBJ, _PORTAL_HANDLER_CLS, _PORTAL_OBJ, _STORE_OBJ, _BOOT_ERROR
    try:
        # 等基座 HTTP 服务监听就绪（最多等 90 秒）
        deadline = time.time() + 90
        base_port = _BOUND_PORT
        healthy = False
        while time.time() < deadline:
            with _STATE_LOCK:
                base_port = _BOUND_PORT
            try:
                with _NO_PROXY_OPENER.open("http://127.0.0.1:%d/health" % base_port, timeout=3) as resp:
                    if int(getattr(resp, "status", 200)) == 200:
                        healthy = True
                        break
            except Exception:
                pass
            time.sleep(1.0)
        if not healthy:
            raise RuntimeError("基座网关 90 秒内未就绪（http://127.0.0.1:%d/health）" % base_port)

        data_dir = _module_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        cfg = _build_portal_config(base_port, data_dir)

        modules_path = str(MODULE_DIR)
        if modules_path not in sys.path:
            sys.path.insert(0, modules_path)
        from wbportal.api import Api, Handler as PortalHandler
        from wbportal.gateway import GatewayClient
        from wbportal.mailer import Mailer
        from wbportal.service import Portal
        from wbportal.store import Store

        log = logging.getLogger("wb-modules.portal")

        def portal_log(message, level="INFO"):
            lvl = getattr(logging, str(level).upper(), logging.INFO)
            log.log(lvl, "%s", message)

        store = Store(cfg["database"])
        mailer = Mailer(cfg, log=portal_log)
        gateway_client = GatewayClient(cfg, store, log=portal_log)
        portal = Portal(cfg, store, gateway_client, mailer, log=portal_log)

        # 必须先创建 Api（内部 BackupManager 会安装 Store 连接门禁），
        # 再 bootstrap / start_background，避免 _loop 在跑连接中途被门禁换连接。
        api_obj = Api(cfg, portal, log=portal_log)
        handler_cls = type("ModulePortalBoundHandler", (PortalHandler,), {"api": api_obj})

        portal.bootstrap()
        portal.start_background()

        with _STATE_LOCK:
            _STORE_OBJ = store
            _PORTAL_OBJ = portal
            _API_OBJ = api_obj
            _PORTAL_HANDLER_CLS = handler_cls
        LOG.info("门户功能模块已挂载到基座网关（模块数据目录 %s，基座端口 %s）", data_dir, base_port)
        _READY.set()
    except Exception as exc:
        import traceback
        _BOOT_ERROR = str(exc)
        LOG.error("功能模块初始化失败：%s\n%s", exc, traceback.format_exc())
        _READY.clear()


def _start_bootstrap_thread_once():
    global _BOOT_THREAD_STARTED
    with _STATE_LOCK:
        if _BOOT_THREAD_STARTED:
            return
        _BOOT_THREAD_STARTED = True
    t = threading.Thread(target=_bootstrap_modules, args=(_BOUND_PORT,),
                         name="wb-module-bootstrap", daemon=True)
    t.start()


def _dispatch_portal_api(handler, method, head):
    deadline = time.time() + 20
    while time.time() < deadline and not _READY.is_set() and not _BOOT_ERROR:
        _READY.wait(timeout=0.2)
    if not _READY.is_set():
        _send_module_json(handler, 503, {
            "ok": False, "error": "modules_starting",
            "message": "门户功能模块初始化失败：" + _BOOT_ERROR if _BOOT_ERROR else "门户功能模块正在启动，请稍后刷新重试",
            "retry_after": 3,
        })
        return
    cls = _PORTAL_HANDLER_CLS
    ph = cls.__new__(cls)
    ph.__dict__.update(handler.__dict__)
    # 清除外层网关 Handler 可能残留的响应头缓冲区，保证模块 _send 从头构建自己的响应头
    ph.__dict__.pop("_headers_buffer", None)
    ph.wfile = handler.wfile
    ph.close_connection = handler.close_connection
    try:
        ph._dispatch(method, head=head)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
        ph.close_connection = True
    except Exception as exc:
        LOG.warning("模块接口未捕获异常 %s %s：%s", method, handler.path, exc)
        ph.close_connection = True
    finally:
        handler.close_connection = ph.close_connection
        # 防止 POST 提前返回未读 body 导致下一 keep-alive 请求错位：非 GET 一律关连接。
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            handler.close_connection = True


def install_handler(base_handler_cls):
    """包装基座 Handler：非模块路径全部走基座原生实现。"""
    if os.environ.get("WB_GO_PARENT") == "1" or os.environ.get("WB_RESIDENT_WORKER") == "1":
        # Go 托管 worker 进程内不挂载控制面模块，避免多进程重复打开同一模块 SQLite。
        return base_handler_cls

    _start_bootstrap_thread_once()

    class ModuleGatewayHandler(base_handler_cls):
        def _module_route(self, method, head=False):
            _note_port(self.server)
            path = urllib.parse.urlsplit(self.path or "").path

            if path in ("/portal", "/portal/", "/portal/index.html"):
                _serve_module_index(self)
                return True
            if path.startswith("/portal-assets/"):
                _serve_module_asset(self, path)
                return True
            if path.startswith("/api/") and not path.startswith("/api/external"):
                _dispatch_portal_api(self, method, head=head)
                return True
            return False

        def do_GET(self):
            if self._module_route("GET", head=False):
                return
            path = urllib.parse.urlsplit(self.path or "").path
            if path in ("", "/", "/dashboard", "/ui"):
                _serve_base_dashboard_with_entry(self, lambda: super(ModuleGatewayHandler, self).do_GET())
                return
            return super(ModuleGatewayHandler, self).do_GET()

        def do_HEAD(self):
            if self._module_route("GET", head=True):
                return
            fn = getattr(super(ModuleGatewayHandler, self), "do_HEAD", None)
            if fn is not None:
                return fn()
            return super(ModuleGatewayHandler, self).do_GET()

        def do_POST(self):
            if self._module_route("POST", head=False):
                return
            return super(ModuleGatewayHandler, self).do_POST()

        def do_PATCH(self):
            if self._module_route("PATCH", head=False):
                return
            return super(ModuleGatewayHandler, self).do_PATCH()

        def do_PUT(self):
            if self._module_route("PUT", head=False):
                return
            return super(ModuleGatewayHandler, self).do_PUT()

        def do_DELETE(self):
            if self._module_route("DELETE", head=False):
                return
            return super(ModuleGatewayHandler, self).do_DELETE()

        def do_OPTIONS(self):
            if self._module_route("OPTIONS", head=False):
                return
            fn = getattr(super(ModuleGatewayHandler, self), "do_OPTIONS", None)
            if fn is not None:
                return fn()
            self.send_response(204)
            self.end_headers()

    ModuleGatewayHandler.__name__ = "Handler"
    ModuleGatewayHandler.__qualname__ = "Handler"
    return ModuleGatewayHandler
