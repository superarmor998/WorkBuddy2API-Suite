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
import hmac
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


def _serve_user_page(handler):
    full = (STATIC_DIR / "user.html").resolve()
    if STATIC_DIR not in full.parents or not full.is_file():
        _send_json(handler, 404, {"ok": False, "message": "not found"})
        return
    data = full.read_bytes()
    handler.send_response(200)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-cache")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("X-Frame-Options", "DENY")
    handler.send_header(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'")
    handler.end_headers()
    if handler.command != "HEAD":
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


def _find_module_route(method, path):
    from wbportal.api import ROUTES
    for route_method, pattern, handler_name, auth in ROUTES:
        if route_method != method:
            continue
        found = pattern.match(path)
        if found:
            return (handler_name, auth, found.groupdict())
    return None


def is_module_api_path(method, path):
    if path == "/api/admin" or path.startswith("/api/admin/"):
        return True
    if not path.startswith("/api/") or path.startswith("/api/external"):
        return False
    found = _find_module_route("GET" if method == "HEAD" else method, path)
    return bool(found and found[1] != "admin")


def _cookie_value(headers, name):
    raw = str(headers.get("Cookie") or "")
    for part in raw.split(";"):
        k, _, v = part.strip().partition("=")
        if k == name:
            return v.strip()
    return ""


def _csrf_ok(headers, session):
    supplied = str(headers.get("X-CSRF-Token") or "")
    expected = str((session or {}).get("csrf") or "")
    if not supplied or not expected:
        return False
    try:
        return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))
    except (UnicodeError, TypeError):
        return False


def _origin_ok(headers, origin):
    supplied = str(headers.get("Origin") or "").strip()
    if not supplied:
        site = str(headers.get("Sec-Fetch-Site") or "").strip().lower()
        return site in ("", "same-origin", "none")
    return supplied.rstrip("/") == (origin or "").rstrip("/")


def _emit_result(handler, method, result):
    """把模块路由方法返回的 (status, body[, headers]) 写成一次标准 HTTP 响应。"""
    if not isinstance(result, tuple) or len(result) < 2:
        _send_json(handler, 500, {"ok": False, "message": "模块接口返回非 JSON 内容"})
        return
    status, body = int(result[0]), result[1]
    extra_headers = result[2] if len(result) >= 3 and isinstance(result[2], list) else []
    clean_headers = []
    location = None
    for n, v in extra_headers:
        ln = str(n).lower()
        if ln in ("content-type", "content-length", "connection"):
            continue
        if ln == "location":
            location = str(v)
            continue
        clean_headers.append((n, v))
    # 302/303 跳转（如支付回跳）
    if 300 <= status < 400 and location:
        handler.send_response(status)
        handler.send_header("Location", location)
        handler.send_header("Content-Length", "0")
        handler.send_header("Cache-Control", "no-store")
        for n, v in clean_headers:
            handler.send_header(str(n), str(v))
        handler.end_headers()
        handler.wfile.flush()
        return
    if isinstance(body, (bytes, bytearray)) or not isinstance(body, (dict, list)):
        _send_json(handler, 400, {"ok": False, "message": "该接口不支持页面内调用"})
        return
    # HEAD 与 GET 同路径但少写 body
    body_bytes = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body_bytes)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    if status >= 500:
        handler.send_header("Connection", "close")
        handler.close_connection = True
    for n, v in clean_headers:
        handler.send_header(str(n), str(v))
    handler.end_headers()
    try:
        if method != "HEAD" and handler.command != "HEAD":
            handler.wfile.write(body_bytes)
            handler.wfile.flush()
    except OSError:
        handler.close_connection = True


def _call_module_handler(handler, method, path, handler_name, groups, ctx):
    from wbportal.api import PortalError
    from wbportal.gateway import GatewayError
    clean_groups = {k: urllib.parse.unquote(str(v)) for k, v in groups.items()}
    idem = str(handler.headers.get("Idempotency-Key") or "").strip()
    if idem and isinstance(ctx["payload"], dict) and not ctx["payload"].get("idempotency_key"):
        ctx["payload"]["idempotency_key"] = idem
    try:
        result = getattr(_API_OBJ, handler_name)(ctx, **clean_groups)
        _emit_result(handler, method, result)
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
        LOG.debug("traceback:\n%s", traceback.format_exc())
        _send_json(handler, 500, {"ok": False, "error": "internal_error",
                                  "message": str(exc)[:300]})


def _dispatch_module_api(handler, method, path):
    is_admin_route = path == "/api/admin" or path.startswith("/api/admin/")
    # 管理路由必须通过基座面板令牌；用户路由用模块自身的用户会话 Cookie
    if is_admin_route and not handler._panel_ok():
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
        payload = {} if method in ("GET", "HEAD") else _read_json_body(handler)
        if not isinstance(payload, dict):
            payload = {"value": payload}
    except Exception as exc:
        _send_json(handler, 400, {"ok": False, "message": "请求体不是合法 JSON：%s" % exc})
        return

    route_method = "GET" if method == "HEAD" else method
    match = _find_module_route(route_method, path)
    if match is None:
        _send_json(handler, 404, {"ok": False, "error": "not_found", "message": "模块接口不存在"})
        return
    handler_name, auth, groups = match

    if is_admin_route or auth == "admin":
        if not handler._panel_ok():
            _send_json(handler, 401, {"ok": False, "message": "请先登录基座面板"})
            return
        user = _admin_user()
        peer = str((handler.client_address or ("",))[0] or "")
        ctx = {
            "payload": payload,
            "query": urllib.parse.parse_qs(urllib.parse.urlsplit(handler.path or "").query),
            "user": user,
            "token": "", "token_digest": "", "session": {}, "csrf": "",
            "ip": peer, "peer": peer, "origin": "",
            "ua": str(handler.headers.get("User-Agent") or "")[:200],
            "headers": handler.headers,
            "panel_authenticated": True,
        }
        _call_module_handler(handler, method, path, handler_name, groups, ctx)
        return

    # ---------------- 模块用户 / 公开接口（Cookie 会话） ----------------
    # 回调通知类接口不对浏览器页面开放（防伪造回调）
    if path.endswith("/notify"):
        _send_json(handler, 403, {"ok": False, "message": "该接口仅限支付网关回调"})
        return

    from wbportal import security as sec_mod
    peer = str((handler.client_address or ("",))[0] or "")
    cfg = _API_OBJ.cfg
    try:
        origin = sec_mod.public_origin(cfg, handler.headers, peer)
    except Exception:
        origin = ""
    try:
        client_ip = sec_mod.client_ip(peer, handler.headers.get("X-Forwarded-For"),
                                      getattr(_API_OBJ, "trusted_nets", None))
    except Exception:
        client_ip = peer

    token = _cookie_value(handler.headers, "wb_portal_sid")
    ctx = {
        "payload": payload,
        "query": urllib.parse.parse_qs(urllib.parse.urlsplit(handler.path or "").query),
        "user": None, "session": None, "csrf": "",
        "token": token, "token_digest": "",
        "ip": client_ip, "peer": peer, "origin": origin,
        "ua": str(handler.headers.get("User-Agent") or "")[:200],
        "headers": handler.headers,
    }
    if token and _PORTAL_OBJ is not None:
        try:
            resolved = _PORTAL_OBJ.session_user(token, client_ip)
            if resolved:
                ctx["user"] = resolved["user"]
                ctx["session"] = resolved["session"]
                ctx["token_digest"] = resolved.get("token_digest") or ""
                ctx["csrf"] = resolved["session"].get("csrf") or ""
        except Exception:
            pass

    if auth == "user" and ctx["user"] is None:
        _send_json(handler, 401, {"ok": False, "error": "unauthorized", "message": "请先登录"})
        return
    if ctx["user"] and ctx["user"].get("must_change_password"):
        allowed = ((route_method == "GET" and path == "/api/me")
                   or path in ("/api/auth/password", "/api/auth/logout",
                               "/api/auth/step-up/start", "/api/auth/step-up/verify"))
        if not allowed:
            _send_json(handler, 403, {"ok": False, "error": "password_change_required",
                                      "message": "请先修改临时密码"})
            return
    if route_method in ("POST", "PATCH", "PUT", "DELETE"):
        if ctx["user"] is not None and not _csrf_ok(handler.headers, ctx["session"]):
            _send_json(handler, 403, {"ok": False, "error": "csrf_failed",
                                      "message": "页面已过期，请刷新后重试"})
            return
        if not _origin_ok(handler.headers, origin):
            _send_json(handler, 403, {"ok": False, "error": "bad_origin",
                                      "message": "跨站请求被拒绝"})
            return
    _call_module_handler(handler, method, path, handler_name, groups, ctx)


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
        "registration": {
            "enabled": True,
            # 网关场景大量用户可能共享 NAT/办公出口 IP，默认放开到合理额度，可用环境变量收紧
            "max_accounts_per_ip": int(os.environ.get("WB_MODULE_REG_MAX_ACCOUNTS_PER_IP") or "50"),
            "max_accounts_per_fp": int(os.environ.get("WB_MODULE_REG_MAX_ACCOUNTS_PER_FP") or "10"),
        },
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
        "scheduler": {
            "jitter_ratio": float(os.environ.get("WB_MODULE_SCHED_JITTER") or "0.1"),
            "startup_grace_seconds": float(os.environ.get("WB_MODULE_SCHED_STARTUP_GRACE") or "5"),
            "backoff_cap_seconds": float(os.environ.get("WB_MODULE_SCHED_BACKOFF_CAP") or "1800"),
        },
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

        # 上游网关定时任务默认 checkin_jitter_minutes=0（整点 0 分准点齐发易撞突发限流）。
        # 仅在 settings.json 从未显式配置该键时补入缺省错峰值，绝不覆盖管理员已设值。
        try:
            import sys as _sys
            wb_mod = _sys.modules.get("wb_proxy")
            acc_dir = getattr(wb_mod, "ACCOUNTS_DIR", "") if wb_mod else ""
            if not acc_dir and Path("/app/accounts").is_dir():
                acc_dir = "/app/accounts"
            if acc_dir and Path(acc_dir).is_dir():
                import wb_settings as _wbs
                raw_st = _wbs.load(acc_dir)
                if "checkin_jitter_minutes" not in raw_st:
                    jit_min = int(os.environ.get("WB_SCHEDULE_JITTER_MINUTES") or "12")
                    _wbs.set_checkin_jitter_minutes(acc_dir, jit_min)
                    LOG.info("网关签到排程未显式配置抖动，已补入默认错峰 %d 分钟", jit_min)
                hours_env = (os.environ.get("WB_SCHEDULE_CHECKIN_HOURS") or "").strip()
                if hours_env:
                    hrs = [int(x) for x in hours_env.split(",") if x.strip().isdigit()]
                    if hrs and not (os.environ.get("_WB_SUITE_HOURS_APPLIED") == hours_env):
                        _wbs.set_schedule_hours(acc_dir, {"checkin": hrs})
                        os.environ["_WB_SUITE_HOURS_APPLIED"] = hours_env
        except Exception as _sched_exc:
            LOG.warning("设置网关排程错峰默认值跳过：%s", _sched_exc)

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
            # 用户端专属路径与管理员面板 / 彻底分离
            if path in ("/user", "/user/") and method in ("GET", "HEAD"):
                _serve_user_page(self)
                return True
            if path.startswith("/module-assets/") and method in ("GET", "HEAD"):
                _serve_static(self, path)
                return True
            if is_module_api_path(method, path):
                _dispatch_module_api(self, "GET" if method == "HEAD" else method, path)
                return True
            return False

        def do_GET(self):
            # 兼容旧书签：/?user=1 302 重定向到独立的用户端 /user
            parsed = urllib.parse.urlsplit(self.path or "")
            if parsed.path in ("", "/") and "user=1" in (parsed.query or ""):
                self.send_response(302)
                self.send_header("Location", "/user")
                self.send_header("Content-Length", "0")
                self.end_headers()
                self.wfile.flush()
                return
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
