"""WorkBuddy2API-Suite 统一配置：单进程、单端口、单配置文件。

优先级：命令行参数 > 环境变量 > suite.json > 内置默认值。
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

SUITE_ROOT = Path(__file__).resolve().parent.parent

DEFAULTS: Dict[str, Any] = {
    "host": "0.0.0.0",
    "port": 8090,
    "data_dir": "",
    "site_name": "WorkBuddy2API-Suite",
    "site_tagline": "一个 Key，连接你的模型工作流",
    "public_url": "",
    "allowed_hosts": [],
    "local_dev_open_host": True,

    # 网关内嵌在本进程内运行（不监听独立端口）
    "gateway_dir": "",
    "portal_dir": "",

    "admin": {
        "email": "admin@portal.local",
        "password": "",
    },
    "gateway": {
        "panel_password": "",
        "timeout_seconds": 30,
        "realm": "",
    },
    "smtp": {
        "backend": "file",
        "host": "",
        "port": 465,
        "tls": "ssl",
        "username": "",
        "from_address": "",
        "from_name": "",
    },
    "registration": {
        "enabled": True,
        "invite_code_required": False,
        "default_monthly_tokens": 500000,
    },
    "quota": {
        "enforce": True,
        "default_concurrency": 2,
    },
    "models": {
        "new_models_visible": True,
        "enforce_visibility": True,
    },
    "security": {
        "admin_totp_required": False,
        "cookie_secure": "auto",
    },
}


class SuiteConfigError(ValueError):
    pass


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def default_data_dir() -> Path:
    env = (os.environ.get("SUITE_DATA_DIR") or "").strip()
    if env:
        return Path(env).expanduser().resolve()
    root_data = Path("/data")
    if root_data.is_dir() and os.access(str(root_data), os.W_OK):
        return root_data
    return (SUITE_ROOT / "runtime").resolve()


def default_gateway_dir() -> Path:
    env = (os.environ.get("SUITE_GATEWAY_DIR") or "").strip()
    if env:
        return Path(env).expanduser().resolve()
    if Path("/app/backend/wb_proxy.py").is_file():
        return Path("/app/backend")
    return (SUITE_ROOT / "backend").resolve()


def default_portal_dir() -> Path:
    env = (os.environ.get("SUITE_PORTAL_DIR") or "").strip()
    if env:
        return Path(env).expanduser().resolve()
    if Path("/app/portal/run.py").is_file():
        return Path("/app/portal")
    return (SUITE_ROOT / "portal").resolve()


def _env_bool(name: str) -> Optional[bool]:
    raw = os.environ.get(name)
    if raw is None:
        return None
    text = raw.strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    raise SuiteConfigError("%s 必须是 true/false" % name)


def load_config(config_path: Optional[str] = None,
                data_dir: Optional[str] = None) -> Dict[str, Any]:
    chosen_path = config_path or (os.environ.get("SUITE_CONFIG") or "").strip()
    if not chosen_path:
        for candidate in (SUITE_ROOT / "suite.json", Path("/app/suite.json")):
            if candidate.is_file():
                chosen_path = str(candidate)
                break

    raw: Dict[str, Any] = {}
    base_dir = Path.cwd()
    if chosen_path:
        path = Path(chosen_path).expanduser().resolve()
        base_dir = path.parent
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise SuiteConfigError("找不到配置文件：%s" % path) from exc
        except ValueError as exc:
            raise SuiteConfigError("配置文件不是合法 JSON：%s" % exc) from exc
        if not isinstance(raw, dict):
            raise SuiteConfigError("配置文件顶层必须是 JSON 对象")

    cfg = deep_merge(DEFAULTS, raw)

    # 兼容旧的 SUITE_PORTAL_PORT / SUITE_PUBLISH_PORT 环境变量
    for env_name in ("SUITE_PORT", "SUITE_PORTAL_PORT", "SUITE_PUBLISH_PORT"):
        val = (os.environ.get(env_name) or "").strip()
        if val:
            try:
                cfg["port"] = int(val)
            except ValueError as exc:
                raise SuiteConfigError("%s 必须是整数" % env_name) from exc
            break
    if (os.environ.get("SUITE_HOST") or "").strip():
        cfg["host"] = os.environ["SUITE_HOST"].strip()
    if (os.environ.get("SUITE_PUBLIC_URL") or "").strip():
        cfg["public_url"] = os.environ["SUITE_PUBLIC_URL"].strip()
    if (os.environ.get("SUITE_SITE_NAME") or "").strip():
        cfg["site_name"] = os.environ["SUITE_SITE_NAME"].strip()
    if (os.environ.get("SUITE_ADMIN_EMAIL") or "").strip():
        cfg["admin"]["email"] = os.environ["SUITE_ADMIN_EMAIL"].strip()
    if (os.environ.get("SUITE_SMTP_BACKEND") or "").strip():
        cfg["smtp"]["backend"] = os.environ["SUITE_SMTP_BACKEND"].strip().lower()

    allowed_env = (os.environ.get("SUITE_ALLOWED_HOSTS") or "").strip()
    if allowed_env:
        cfg["allowed_hosts"] = [h.strip() for h in allowed_env.split(",") if h.strip()]
    open_host = _env_bool("SUITE_OPEN_HOST")
    if open_host is not None:
        cfg["local_dev_open_host"] = open_host

    if data_dir:
        resolved_data = Path(data_dir).expanduser().resolve()
    elif str(cfg.get("data_dir") or "").strip():
        raw_data = Path(str(cfg["data_dir"]).strip()).expanduser()
        resolved_data = (raw_data if raw_data.is_absolute()
                         else base_dir / raw_data).resolve()
    else:
        resolved_data = default_data_dir()

    cfg["data_dir"] = str(resolved_data)
    cfg["gateway_dir"] = str(Path(cfg["gateway_dir"]).expanduser().resolve()
                             if cfg.get("gateway_dir") else default_gateway_dir())
    cfg["portal_dir"] = str(Path(cfg["portal_dir"]).expanduser().resolve()
                            if cfg.get("portal_dir") else default_portal_dir())

    _validate(cfg)
    return cfg


def _validate(cfg: Dict[str, Any]) -> None:
    value = cfg.get("port")
    if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= 65535):
        raise SuiteConfigError("port 必须是 1-65535 的整数")
    email = str((cfg.get("admin") or {}).get("email") or "").strip()
    if not email or "@" not in email:
        raise SuiteConfigError("admin.email 必须是有效邮箱地址")
    smtp_backend = str((cfg.get("smtp") or {}).get("backend") or "").strip().lower()
    if smtp_backend not in ("file", "smtp", "console"):
        raise SuiteConfigError("smtp.backend 只能是 file / smtp / console")
    cfg["smtp"]["backend"] = smtp_backend
    text = str(cfg.get("public_url") or "").strip().rstrip("/")
    if text and not (text.startswith("http://") or text.startswith("https://")):
        raise SuiteConfigError("public_url 必须以 http:// 或 https:// 开头")
    cfg["public_url"] = text