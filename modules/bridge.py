"""把用户功能模块直接集成到上游 WorkBuddy2API-Hub 网关基座里（无跳转页、无第二套界面）。

集成方式：
1. 前端集成：上游原版 frontend/dashboard.html 的左侧导航里新增「用户与运营」原生分组，
   加载 /module-assets/panel-ext.js 与 panel-ext.css（同源自托管脚本）。
   新页签在上游 dashboard 的 <section class="main-page"> 内容区里渲染，使用上游面板自身的样式类与配色。
2. 后端集成：模块路由只暴露 /api/admin/*（上游网关自身不使用该前缀），且必须携带基座原生的
   X-Panel-Token 通过基座 _panel_ok() 校验。校验通过后直接在 Python 进程内调用模块 wbportal.Api
   的对应路由方法返回 JSON——不套第二层 HTTP Handler，不存在浅实例分帧/双写问题，也无需二次登录。
3. 其它一切路径（`/` 首页、`/v1/*` 数据面、`/settings`、`/accounts`、`/panel/*`、`/health` 等）
   100% 走基座原生 Handler，模块不做任何跳转或 HTML 注入。
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

LOG = logging.getLogger("wb-modules.bridge")

MODULE_DIR = Path(__file__).resolve().parent
STATIC_DIR = (MODULE_DIR / "static").resolve()

_STATIC_TYPES = {
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
}

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

_STATE_LOCK = threading.RLock()
_READY = threading.Event()
_PORT_EVENT = threading.Event()
_BOUND_PORT = int(os.environ.get("PORT") or "8788")

_API_OBJ = None
_PORTAL_OBJ = None
_STORE_OBJ = None
_BOOT_ERROR = ""
_BOOT_THREAD_STARTED = False
_ADMIN_CACHE = None


def _module_data_dir() -> Path:
    env = (os.environ.get("WB_MODULE_DATA_DIR") or "").strip()
    if env:
        return Path(env).expanduser().resolve()
    if Path("/app/modules").is_dir():
        return Path("/app/modules-data")
    return (MODULE_DIR.parent / "portal-data").resolve()


def _send_json(handler, status, payload, extra_headers=None):
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    for name, value in (extra_headers or []):
        handler.send_header(str(name), str(value))
    if status >= 500:
        handler.send_header("Connection", "close")
        handler.close_connection = True
    handler.end_headers()
    try:
        if getattr(handler, "command", "") != "HEAD":
            handler.wfile.write(body)
            handler.wfile.flush()
    except OSError:
        handler.close_connection = True


def _serve_static(handler, path):
    rel = path[len("/module-assets/"):]
    if "/" in rel or "\\" in rel or rel.startswith(".") or not rel:
        _send_json(handler, 404, {"ok": False, "message": "not found"})
        return
    ext = os.path.splitext(rel)[1].lower()
    if ext not in _STATIC_TYPES:
        _send_json(handler, 404, {"ok": False, "message": "not found"})
        return
    full = (STATIC_DIR / rel).resolve()
    if STATIC_DIR not in full.parents or not full.is_file():
        _send_json(handler, 404, {"ok": False, "message": "not found"})
        return
    data = full.read_bytes()
    handler.send_response(200)
    handler.send_header("Content-Type", _STATIC_TYPES[ext])
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "public, max-age=60")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    if getattr(handler, "command", "") != "HEAD":
        handler.wfile.write(data)
    handler.wfile.flush()


def _read_json_body(handler):
    try:
        length = int(handler.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        length = 0
    if length < 0 or length > 4 * 1024 * 1024:
        raise ValueError("请求体过大")
    raw = handler.rfile.read(length) if length else b""
    if not raw:
        return {}
    return json.loads(raw.decode("utf-8"))


def _admin_user():
    global _ADMIN_CACHE
    with _STATE_LOCK:
        if _ADMIN_CACHE is not None:
            u = dict(_ADMIN_CACHE)
            u["must_change_password"] = 0
            return u
        store = _STORE_OBJ
    rows = store.query("SELECT * FROM users WHERE role='admin' ORDER BY id LIMIT 1")
    if not rows:
        raise RuntimeError("模块管理员尚未初始化完成")
    u = dict(rows[0])
    with _STATE_LOCK:
        _ADMIN_CACHE = dict(u)
    u["must_change_password"] = 0
    return u


def _dispatch_admin_api(handler, method, path):
    # 通过上游基座自身的面板令牌校验（X-Panel-Token）
    if not handler._panel_ok():
        _send_json(handler, 401, {"ok": False, "error": "unauthorized",
                                  "message": "请先登录基座面板"})
        return
    if not _READY.wait(timeout=20):
        _send_json(handler, 503, {
            "ok": False, "error": "modules_starting",
            "message": ("功能模块初始化失败：" + _BOOT_ERROR) if _BOOT_ERROR
                       else "功能模块正在启动，请稍后重试"})
        return

    try:
        payload = _read_json_body(handler)
        if not isinstance(payload, dict):
            payload = {"value": payload}
    except Exception as exc:
        _send_json(handler, 400, {"ok": False, "message": "请求体不是合法 JSON：%s" % exc})
        return

    from wbportal.api import ROUTES, PortalError
    from wbportal.gateway import GatewayError

    match = None
    for route_method, pattern, handler_name, auth in ROUTES:
        if route_method != method:
            continue
        found = pattern.match(path)
        if found:
            match = (handler_name, auth, found.groupdict())
            break
    if match is None:
        _send_json(handler, 404, {"ok": False, "error": "not_found", "message": "模块接口不存在"})
        return
    handler_name, auth, groups = match
    if auth != "admin":
        _send_json(handler, 403, {"ok": False, "error": "forbidden",
                                  "message": "面板会话仅开放管理模块接口"})
        return

    # 路径参数做基础 URL 解码
    clean_groups = {k: urllib.parse.unquote(str(v)) for k, v in groups.items()}
    user = _admin_user()
    peer = str((handler.client_address or ("",))[0] or "")
    ctx = {
        "payload": payload,
        "query": urllib.parse.parse_qs(urllib.parse.urlsplit(handler.path or "").query),
        "user": user,
        "token": "",
        "token_digest": "",
        "session": {},
        "csrf": "",
        "ip": peer,
        "ua": str(handler.headers.get("User-Agent") or "")[:200],
        "headers": handler.headers,
        "panel_authenticated": True,  # 服务端内部标记：已通过基座 _panel_ok()
    }

    api_obj = _API_OBJ
    try:
        result = getattr(api_obj, handler_name)(ctx, **clean_groups)
        if not isinstance(result, tuple) or len(result) < 2:
            _send_json(handler, 500, {"ok": False, "message": "模块接口返回非 JSON 内容"})
            return
        status, body = result[0], result[1]
        extra_headers = result[2] if len(result) >= 3 and isinstance(result[2], list) else []
        if isinstance(body, (bytes, bytearray)) or not isinstance(body, (dict, list)):
            _send_json(handler, 400, {"ok": False, "message": "该接口不支持面板内嵌调用"})
            return
        extra_headers = [(n, v) for n, v in extra_headers
                         if str(n).lower() not in ("content-type", "content-length", "set-cookie", "connection")]
        _send_json(handler, int(status), body, extra_headers=extra_headers)
    except PortalError as exc:
        body = {"ok": False, "error": getattr(exc, "code", "bad_request"),
                "message": getattr(exc, "message", str(exc))}
        body.update(getattr(exc, "extra", None) or {})
        _send_json(handler, int(getattr(exc, "status", 400) or 400), body)
    except GatewayError as exc:
        _send_json(handler, int(getattr(exc, "status", 502) or 502),
                   {"ok": False, "error": "gateway_error", "message": str(exc)})
    except Exception as exc:
        import traceback
        LOG.warning("模块接口异常 %s %s：%s", method, path, exc)
        _send_json(handler, 500, {"ok": False, "error": "internal_error",
                                  "message": str(exc)[:300]})


def _module_data_dir_cfg(port, data_dir):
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
            "panel_password": "",
            "panel_password_env": "WB_MODULE_INTERNAL_PANEL_PW",
            "service_key_name": "portal-service（门户自动创建）",
            "timeout_seconds": 30,
            "verify_tls": True,
            "public_base_url": "",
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
            "allow_any_host": True,
            "admin_totp_required": False,
        },
        "models": {"new_models_visible": True, "enforce_visibility": True},
        "quota": {"enforce": True, "sync_seconds": 60, "default_concurrency": 2},
        "usage": {"source": "http", "usage_dir": str(data_dir), "poll_seconds": 60},
        "bootstrap": {
            "admin_email": admin_email,
            "admin_password": "",
            "admin_password_env": "WB_MODULE_INTERNAL_ADMIN_PW",
        },
    }

    cfg_file = data_dir / "portal.config.json"
    tmp_file = data_dir / "portal.config.json.tmp"
    tmp_file.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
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


def _bootstrap_modules():
    global _API_OBJ, _PORTAL_OBJ, _STORE_OBJ, _BOOT_ERROR
    try:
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
            time.sleep(0.8)
        if not healthy:
            raise RuntimeError("基座网关 90 秒内未就绪（端口 %d）" % base_port)

        data_dir = _module_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        cfg = _module_data_dir_cfg(base_port, data_dir)

        modules_path = str(MODULE_DIR)
        if modules_path not in sys.path:
            sys.path.insert(0, modules_path)
        from wbportal.api import Api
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

        # 先安装 Api / BackupManager 门禁，再启动模块后台循环与初始化
        api_obj = Api(cfg, portal, log=portal_log)
        portal.bootstrap()
        portal.start_background()

        with _STATE_LOCK:
            _STORE_OBJ = store
            _PORTAL_OBJ = portal
            _API_OBJ = api_obj
        _READY.set()
    except Exception as exc:
        import traceback
        _BOOT_ERROR = str(exc)
        LOG.error("功能模块初始化失败：%s\n%s", exc, traceback.format_exc())
        sys.stderr.write("[modules] 初始化失败：%s\n" % exc)
        sys.stderr.flush()
        _READY.clear()


def _start_bootstrap_once():
    global _BOOT_THREAD_STARTED
    with _STATE_LOCK:
        if _BOOT_THREAD_STARTED:
            return
        _BOOT_THREAD_STARTED = True
    threading.Thread(target=_bootstrap_modules, name="wb-module-bootstrap", daemon=True).start()


def _note_port(server):
    try:
        port = int(server.server_address[1])
    except Exception:
        return
    global _BOUND_PORT
    with _STATE_LOCK:
        _BOUND_PORT = port


def install_handler(base_handler_cls):
    """包装基座 Handler：仅挂载 /module-assets/* 与 /api/admin/*，其余路径完全走基座。"""
    if os.environ.get("WB_GO_PARENT") == "1" or os.environ.get("WB_RESIDENT_WORKER") == "1":
        return base_handler_cls

    _start_bootstrap_once()

    class ModuleGatewayHandler(base_handler_cls):
        def _handle_module(self):
            _note_port(self.server)
            path = urllib.parse.urlsplit(self.path or "").path
            method = self.command or "GET"
            if path.startswith("/module-assets/") and method in ("GET", "HEAD"):
                _serve_static(self, path)
                return True
            # 只接管模块管理 API 前缀；基座自身的 /api/external/* 等完全不受影响
            if path.startswith("/api/admin/") or path == "/api/admin":
                _dispatch_admin_api(self, "GET" if method == "HEAD" else method, path)
                return True
            return False

        def do_GET(self):
            if self._handle_module():
                return
            return super(ModuleGatewayHandler, self).do_GET()

        def do_HEAD(self):
            if self._handle_module():
                return
            return super(ModuleGatewayHandler, self).do_HEAD()

        def do_POST(self):
            if self._handle_module():
                return
            return super(ModuleGatewayHandler, self).do_POST()

        def do_PATCH(self):
            if self._handle_module():
                return
            return super(ModuleGatewayHandler, self).do_PATCH()

        def do_PUT(self):
            if self._handle_module():
                return
            return super(ModuleGatewayHandler, self).do_PUT()

        def do_DELETE(self):
            if self._handle_module():
                return
            return super(ModuleGatewayHandler, self).do_DELETE()

        def do_OPTIONS(self):
            if self._handle_module():
                return
            return super(ModuleGatewayHandler, self).do_OPTIONS()

    ModuleGatewayHandler.__name__ = "Handler"
    ModuleGatewayHandler.__qualname__ = "Handler"
    return ModuleGatewayHandler
