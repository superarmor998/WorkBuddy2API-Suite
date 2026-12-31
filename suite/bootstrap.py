"""一体化首次启动装配：目录、密钥持久化、网关面板口令、门户配置生成。

安全取舍：
* 网关面板口令与 TOTP 密钥若未通过环境变量/配置显式给出，首次生成强随机值并
  落盘到 <data_dir>/secrets/（0600），容器重建后仍然一致，无需人工抄录。
* 门户 config.json 里绝不写面板口令明文和 TOTP 密钥，统一走环境变量
  （WB_PANEL_PASSWORD / WB_PORTAL_TOTP_KEY）传递。
* 管理员初始密码留空时交给门户自身的 _bootstrap_admin：自动生成随机口令写入
  <data_dir>/portal/bootstrap-admin.txt，并强制首次登录后修改。
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Tuple
from urllib.parse import urlsplit

LOG = logging.getLogger("wb-suite.bootstrap")

_SUBPROCESS_TIMEOUT = 60


def ensure_layout(cfg: Dict[str, Any]) -> Dict[str, Path]:
    base = Path(cfg["data_dir"])
    layout = {
        "base": base,
        "accounts": base / "accounts",
        "usage": base / "usage",
        "catalog": base / "catalog",
        "portal": base / "portal",
        "outbox": base / "outbox",
        "secrets": base / "secrets",
        "subbridge": base / "subbridge-data",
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


def client_loopback_host(gateway_host: str) -> str:
    host = str(gateway_host or "127.0.0.1").strip()
    if host in ("0.0.0.0", "::", "", "[::]"):
        return "127.0.0.1"
    return host


def build_portal_config(cfg: Dict[str, Any], layout: Dict[str, Path]) -> Dict[str, Any]:
    gw_cfg = cfg.get("gateway") or {}
    sec_cfg = cfg.get("security") or {}
    smtp_cfg = dict(cfg.get("smtp") or {})
    public_url = str(cfg.get("public_url") or "").strip().rstrip("/")

    allowed_hosts = [str(h).strip().lower() for h in (cfg.get("allowed_hosts") or [])
                     if str(h).strip()]
    if not allowed_hosts and public_url:
        host = (urlsplit(public_url).hostname or "").lower()
        allowed_hosts = [h for h in (host, "127.0.0.1", "localhost") if h]

    usage_mode = cfg["usage_mode"]
    if usage_mode == "portal":
        gateway_public_base = str(gw_cfg.get("public_base_url") or "").strip()
    else:
        gateway_public_base = str(gw_cfg.get("public_base_url") or "").strip()

    allow_any_host = bool(cfg.get("local_dev_open_host")
                          and not public_url
                          and not (cfg.get("allowed_hosts") or []))

    smtp_backend = cfg["smtp"]["backend"]
    from_address = smtp_cfg.get("from_address") or "noreply@portal.local"
    from_name = smtp_cfg.get("from_name") or cfg.get("site_name") or "WorkBuddy2API-Suite"

    portal_cfg: Dict[str, Any] = {
        "site_name": cfg.get("site_name") or "WorkBuddy2API-Suite",
        "site_tagline": cfg.get("site_tagline") or "",
        "listen_host": cfg["portal_host"],
        "listen_port": int(cfg["portal_port"]),
        "public_url": public_url,
        "allowed_hosts": allowed_hosts,
        "trusted_proxies": [
            "127.0.0.1", "::1",
            "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
        ],
        "database": str(layout["portal"] / "portal.db"),
        "gateway": {
            "base_url": "http://%s:%d" % (
                client_loopback_host(cfg["gateway_host"]), int(cfg["gateway_port"])),
            "panel_password_env": "WB_PANEL_PASSWORD",
            "service_key_name": "portal-service（门户自动创建）",
            "timeout_seconds": int(gw_cfg.get("timeout_seconds") or 30),
            "verify_tls": True,
            "public_base_url": gateway_public_base,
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
            "from_address": from_address,
            "from_name": from_name,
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
            "source": usage_mode,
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
    if usage_mode == "portal" and not allow_any_host and not public_url and not allowed_hosts:
        raise ValueError("未配置 public_url 或 allowed_hosts 时不能关闭 Host 门禁")
    return portal_cfg


def _validate_admin_password(cfg: Dict[str, Any], portal_dir: Path,
                             admin_password: str) -> None:
    """复用门户自身的口令强度规则做启动前预检，避免门户起来后反复退出。"""
    if not admin_password:
        return
    sys.path.insert(0, str(portal_dir))
    try:
        from wbportal import security as portal_security
        problem = portal_security.password_problem(
            admin_password, cfg["admin"]["email"], 8)
    finally:
        try:
            sys.path.remove(str(portal_dir))
        except ValueError:
            pass
    if problem:
        raise ValueError("管理员初始密码（SUITE_ADMIN_PASSWORD）强度不足：%s" % problem)


def sync_gateway_panel_password(gateway_dir: Path, accounts_dir: Path,
                                panel_password: str) -> None:
    """在网关进程启动前把面板口令写进 accounts/settings.json 并验证。"""
    snippet = (
        "import sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import wb_settings\n"
        "accounts, password = sys.argv[2], sys.argv[3]\n"
        "ok = wb_settings.verify_panel_password(accounts, password)\n"
        "if not ok:\n"
        "    wb_settings.set_panel_password(accounts, password)\n"
        "    ok = wb_settings.verify_panel_password(accounts, password)\n"
        "sys.exit(0 if ok else 3)\n"
    )
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", snippet,
         str(gateway_dir), str(accounts_dir), panel_password],
        cwd=str(gateway_dir), env=env, timeout=_SUBPROCESS_TIMEOUT,
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            "设置网关面板口令失败（exit=%d）：%s%s"
            % (proc.returncode, (proc.stdout or "")[-400:], (proc.stderr or "")[-800:]))


def prepare_runtime(cfg: Dict[str, Any]) -> Tuple[Dict[str, Path], Dict[str, str], Path]:
    layout = ensure_layout(cfg)
    gateway_dir = Path(cfg["gateway_dir"])
    portal_dir = Path(cfg["portal_dir"])

    if not (gateway_dir / "wb_upgrade.py").is_file():
        raise FileNotFoundError("网关目录缺少 wb_upgrade.py：%s" % gateway_dir)
    if not (portal_dir / "run.py").is_file():
        raise FileNotFoundError("门户目录缺少 run.py：%s" % portal_dir)

    panel_password = resolve_panel_password(cfg, layout["secrets"])
    totp_key = resolve_totp_key(layout["secrets"])
    admin_password = resolve_admin_password(cfg)
    _validate_admin_password(cfg, portal_dir, admin_password)

    portal_config = build_portal_config(cfg, layout)
    portal_config_path = layout["portal"] / "portal.config.json"
    _atomic_write(portal_config_path,
                  json.dumps(portal_config, ensure_ascii=False, indent=2) + "\n",
                  mode_600=True)

    sync_gateway_panel_password(gateway_dir, layout["accounts"], panel_password)

    gateway_env = dict(os.environ)
    gateway_env.update({
        "PYTHONUTF8": "1",
        "PYTHONUNBUFFERED": "1",
        "PYTHONIOENCODING": "utf-8",
        "WB_GATEWAY_ENGINE": cfg["gateway_engine"],
        "ACCOUNTS_DIR": str(layout["accounts"]),
        "WB_PROXY_USAGE_DIR": str(layout["usage"]),
        "PORT": str(int(cfg["gateway_port"])),
        "HOST": str(cfg["gateway_host"]),
    })

    portal_env = dict(os.environ)
    portal_env.update({
        "PYTHONUTF8": "1",
        "PYTHONUNBUFFERED": "1",
        "PYTHONIOENCODING": "utf-8",
        "WB_PANEL_PASSWORD": panel_password,
        "WB_PORTAL_TOTP_KEY": totp_key,
    })
    if admin_password:
        portal_env["WB_ADMIN_PASSWORD"] = admin_password
    else:
        portal_env.pop("WB_ADMIN_PASSWORD", None)
    portal_env.pop("WB_PANEL_PASSWORD_IN_CONFIG", None)

    LOG.info("一体化装配完成：data=%s gateway=%s portal=%s usage_mode=%s",
             layout["base"], cfg["gateway_port"], cfg["portal_port"], cfg["usage_mode"])
    if allow_open_host_warning(portal_config):
        LOG.warning("当前未固定 public_url，Host 校验处于自托管宽松模式；"
                    "公网部署请设置 SUITE_PUBLIC_URL 或 SUITE_ALLOWED_HOSTS")
    if not admin_password:
        bootstrap_file = layout["portal"] / "bootstrap-admin.txt"
        LOG.info("未指定管理员初始密码：若首次创建管理员，初始口令见 %s", bootstrap_file)
    return layout, {"gateway": gateway_env, "portal": portal_env}, portal_config_path


def allow_open_host_warning(portal_config: Dict[str, Any]) -> bool:
    return bool(portal_config["security"].get("allow_any_host"))
