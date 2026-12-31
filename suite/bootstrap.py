"""一体化单进程启动前装配：目录、密钥持久化、门户内存配置生成。

安全约定：
* 面板口令、TOTP 密钥只走环境变量注入门户进程上下文，不写进配置文件明文。
* 内部回环跳转令牌 WB_SUITE_HOP_TOKEN 仅在当前进程内存/环境变量中存在（每次启动随机生成），
  用于区分「外部用户直接打 /v1」与「门户代理内部转发到同端口网关 Handler」，绝不落盘。
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Tuple
from urllib.parse import urlsplit

LOG = logging.getLogger("wb-suite.bootstrap")


def ensure_layout(cfg: Dict[str, Any]) -> Dict[str, Path]:
    base = Path(cfg["data_dir"])
    layout = {
        "base": base,
        "accounts": base / "accounts",
        "usage": base / "usage",
        "portal": base / "portal",
        "outbox": base / "outbox",
        "secrets": base / "secrets",
        "logs": base / "logs",
    }
    for name, path in layout.items():
        path.mkdir(parents=True, exist_ok=True)
        if name == "secrets":
            try:
                os.chmod(str(path), 0o700)
            except OSError:
                pass
    return layout


def _chmod_600(path: Path) -> None:
    try:
        os.chmod(str(path), stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def _atomic_write(path: Path, text: str, mode_600: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp",
                                    dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        if mode_600:
            _chmod_600(Path(tmp_name))
        os.replace(tmp_name, str(path))
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass
    if mode_600:
        _chmod_600(path)


def _read_secret_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def resolve_panel_password(cfg: Dict[str, Any], secrets_dir: Path) -> str:
    for key in ("SUITE_PANEL_PASSWORD", "WB_PANEL_PASSWORD"):
        val = str(os.environ.get(key) or "").strip()
        if val:
            return val
    val = str((cfg.get("gateway") or {}).get("panel_password") or "").strip()
    if val:
        return val
    path = secrets_dir / "panel_password"
    existing = _read_secret_file(path)
    if existing:
        return existing
    generated = secrets.token_urlsafe(24)
    _atomic_write(path, generated + "\n", mode_600=True)
    LOG.info("已生成网关面板口令并持久化到 %s", path)
    return generated


def resolve_totp_key(secrets_dir: Path) -> str:
    val = str(os.environ.get("WB_PORTAL_TOTP_KEY") or "").strip()
    if val:
        return val
    path = secrets_dir / "totp.key"
    existing = _read_secret_file(path)
    if existing:
        return existing
    generated = secrets.token_hex(32)
    _atomic_write(path, generated + "\n", mode_600=True)
    LOG.info("已生成 TOTP 加密密钥并持久化到 %s", path)
    return generated


def resolve_admin_password(cfg: Dict[str, Any]) -> str:
    for key in ("SUITE_ADMIN_PASSWORD", "WB_ADMIN_PASSWORD"):
        val = str(os.environ.get(key) or "").strip()
        if val:
            return val
    return str((cfg.get("admin") or {}).get("password") or "").strip()


def _validate_admin_password(portal_dir: Path, admin_password: str,
                             admin_email: str) -> None:
    if not admin_password:
        return
    sys.path.insert(0, str(portal_dir))
    try:
        from wbportal import security as portal_security
        problem = portal_security.password_problem(admin_password, admin_email, 8)
    finally:
        try:
            sys.path.remove(str(portal_dir))
        except ValueError:
            pass
    if problem:
        raise ValueError("管理员初始密码（SUITE_ADMIN_PASSWORD）强度不足：%s" % problem)


def build_portal_config(cfg: Dict[str, Any], layout: Dict[str, Path]) -> Dict[str, Any]:
    """门户配置：gateway.base_url 指向同一个监听端口（经内部跳转令牌直连网关 Handler）。"""
    gw_cfg = cfg.get("gateway") or {}
    sec_cfg = cfg.get("security") or {}
    smtp_cfg = dict(cfg.get("smtp") or {})
    public_url = str(cfg.get("public_url") or "").strip().rstrip("/")
    port = int(cfg["port"])

    allowed_hosts = [str(h).strip().lower() for h in (cfg.get("allowed_hosts") or [])
                     if str(h).strip()]
    if not allowed_hosts and public_url:
        host = (urlsplit(public_url).hostname or "").lower()
        allowed_hosts = [h for h in (host, "127.0.0.1", "localhost") if h]

    allow_any_host = bool(cfg.get("local_dev_open_host")
                          and not public_url
                          and not (cfg.get("allowed_hosts") or []))
    smtp_backend = cfg["smtp"]["backend"]

    return {
        "site_name": cfg.get("site_name") or "WorkBuddy2API-Suite",
        "site_tagline": cfg.get("site_tagline") or "",
        "listen_host": cfg["host"],
        "listen_port": port,
        "public_url": public_url,
        "allowed_hosts": allowed_hosts,
        "trusted_proxies": [
            "127.0.0.1", "::1",
            "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
        ],
        "database": str(layout["portal"] / "portal.db"),
        "gateway": {
            # 同一个端口：外部客户端请求 /v1 走门户自计量代理，内部请求带跳转令牌直达网关 Handler
            "base_url": "http://127.0.0.1:%d" % port,
            "panel_password_env": "WB_PANEL_PASSWORD",
            "service_key_name": "portal-service（门户自动创建）",
            "timeout_seconds": int(gw_cfg.get("timeout_seconds") or 30),
            "verify_tls": True,
            "public_base_url": "",
            "realm": str(gw_cfg.get("realm") or ""),
        },
        "public_gateway_path": "/v1",
        "smtp": {
            "backend": smtp_backend,
            "host": smtp_cfg.get("host") or "",
            "port": int(smtp_cfg.get("port") or 465),
            "tls": smtp_cfg.get("tls") or "ssl",
            "username": smtp_cfg.get("username") or "",
            "password_env": "WB_PORTAL_SMTP_PASSWORD",
            "from_address": smtp_cfg.get("from_address") or "noreply@portal.local",
            "from_name": smtp_cfg.get("from_name") or cfg.get("site_name") or "WorkBuddy2API-Suite",
            "timeout_seconds": 20,
            "outbox_dir": str(layout["outbox"]),
        },
        "registration": dict(cfg.get("registration") or {}),
        "quota": dict(cfg.get("quota") or {}),
        "models": dict(cfg.get("models") or {}),
        "security": {
            "password_min_length": 10,
            "session_ttl_hours": 168,
            "session_idle_minutes": 120,
            "cookie_secure": sec_cfg.get("cookie_secure") or "auto",
            "admin_totp_required": bool(sec_cfg.get("admin_totp_required", False)),
            "allow_console_otp": smtp_backend != "smtp",
            "allow_insecure_smtp": False,
            "allow_any_host": allow_any_host,
            "allow_private_targets": True,
        },
        "usage": {
            "source": "portal",
            "usage_dir": str(layout["usage"]),
            "usage_log": "usage.jsonl",
            "poll_seconds": 60,
        },
        "bootstrap": {
            "admin_email": cfg["admin"]["email"],
            "admin_password": "",
            "admin_password_env": "WB_ADMIN_PASSWORD",
        },
    }


def prepare_runtime(cfg: Dict[str, Any]) -> Tuple[Dict[str, Path], Dict[str, str], Path]:
    layout = ensure_layout(cfg)
    portal_dir = Path(cfg["portal_dir"])
    if not (portal_dir / "run.py").is_file():
        raise FileNotFoundError("门户目录缺少 run.py：%s" % portal_dir)

    panel_password = resolve_panel_password(cfg, layout["secrets"])
    totp_key = resolve_totp_key(layout["secrets"])
    admin_password = resolve_admin_password(cfg)
    _validate_admin_password(portal_dir, admin_password, cfg["admin"]["email"])

    hop_token = secrets.token_urlsafe(32)
    portal_config = build_portal_config(cfg, layout)

    # 落盘副本不含 TOTP 密钥、不含面板口令、不含内部跳转令牌
    portal_config_path = layout["portal"] / "portal.config.json"
    _atomic_write(portal_config_path,
                  json.dumps(portal_config, ensure_ascii=False, indent=2) + "\n",
                  mode_600=True)

    portal_env = dict(os.environ)
    portal_env.update({
        "PYTHONUTF8": "1",
        "PYTHONUNBUFFERED": "1",
        "PYTHONIOENCODING": "utf-8",
        "WB_PANEL_PASSWORD": panel_password,
        "WB_PORTAL_TOTP_KEY": totp_key,
        "WB_SUITE_HOP_TOKEN": hop_token,
    })
    if admin_password:
        portal_env["WB_ADMIN_PASSWORD"] = admin_password
    else:
        portal_env.pop("WB_ADMIN_PASSWORD", None)

    for key, value in portal_env.items():
        os.environ[key] = value

    return layout, {"portal": portal_env, "panel_password": panel_password}, portal_config_path