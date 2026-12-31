"""Suite 统一配置：一个 JSON + 一组环境变量，同时驱动网关与门户。

优先级：命令行覆盖 > 环境变量 > suite.json > 内置默认值。
所有相对路径（data_dir 等）相对配置文件所在目录解析，与启动 cwd 无关。
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

SUITE_ROOT = Path(__file__).resolve().parent.parent

USAGE_MODES = ("portal", "file", "sqlite", "http")
GATEWAY_ENGINES = ("python", "go", "hybrid")

DEFAULTS: Dict[str, Any] = {
    "data_dir": "",                 # 空 → SUITE_DATA_DIR 或 /data（可写时）或 <repo>/runtime
    "site_name": "WorkBuddy2API-Suite",
    "site_tagline": "网关 + 门户一体化：一个 Key，连接你的模型工作流",
    "public_url": "",               # 例如 http://192.168.1.10:8090 或 https://api.example.com
    "allowed_hosts": [],            # 空且未设 public_url 时，local_dev_open_host 决定是否放宽 Host 校验
    "local_dev_open_host": True,    # 开源自托管默认允许任意 Host 访问；公网建议填 public_url

    "portal_host": "0.0.0.0",
    "portal_port": 8090,
    "gateway_host": "127.0.0.1",    # Docker compose 默认用 SUITE_GATEWAY_HOST=0.0.0.0 以支持端口映射
    "gateway_port": 8788,
    "gateway_engine": "python",     # python | go | hybrid
    "gateway_dir": "",              # 空 → 自动探测 /app 或 <repo>/backend
    "portal_dir": "",               # 空 → 自动探测 /app/portal 或 <repo>/portal

    "usage_mode": "portal",         # portal（门户自计量代理，推荐）| file | sqlite | http

    "admin": {
        "email": "admin@portal.local",
        "password": "",             # 建议用环境变量 SUITE_ADMIN_PASSWORD / WB_ADMIN_PASSWORD
    },
    "gateway": {
        # 网关面板口令；建议用环境变量 SUITE_PANEL_PASSWORD / WB_PANEL_PASSWORD。
        # 留空时首次启动自动生成并持久化到 <data_dir>/secrets/panel_password。
        "panel_password": "",
        "timeout_seconds": 30,
        "public_base_url": "",      # 非 portal 模式下展示给用户的网关直连地址（如 http://ip:8788/v1）
        "realm": "",
    },
    "smtp": {
        "backend": "file",          # file（写本地 outbox，开箱可用）| smtp | console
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
        "new_models_visible": True,  # 一体化默认把网关已开放模型直接展示到模型广场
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
    if Path("/app/wb_upgrade.py").is_file():
        return Path("/app")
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
    raise SuiteConfigError("%s 必须是 true/false，当前是 %r" % (name, raw))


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

    # 环境变量覆盖
    env_map = (
        ("SUITE_PORTAL_HOST", "portal_host", str),
        ("SUITE_GATEWAY_HOST", "gateway_host", str),
        ("SUITE_PORTAL_PORT", "portal_port", int),
        ("SUITE_GATEWAY_PORT", "gateway_port", int),
        ("SUITE_PUBLIC_URL", "public_url", str),
        ("SUITE_SITE_NAME", "site_name", str),
        ("SUITE_USAGE_MODE", "usage_mode", str),
        ("SUITE_GATEWAY_ENGINE", "gateway_engine", str),
    )
    for env_name, key, caster in env_map:
        val = os.environ.get(env_name)
        if val is not None and str(val).strip() != "" and key is not None:
            try:
                cfg[key] = caster(str(val).strip()) if caster else val.strip()
            except (TypeError, ValueError) as exc:
                raise SuiteConfigError("%s 格式错误：%s" % (env_name, exc)) from exc

    if not (os.environ.get("SUITE_GATEWAY_ENGINE") or "").strip():
        wb_engine = (os.environ.get("WB_GATEWAY_ENGINE") or "").strip().lower()
        if wb_engine:
            cfg["gateway_engine"] = wb_engine

    admin_env_email = (os.environ.get("SUITE_ADMIN_EMAIL") or "").strip()
    if admin_env_email:
        cfg["admin"]["email"] = admin_env_email
    smtp_backend = (os.environ.get("SUITE_SMTP_BACKEND") or "").strip().lower()
    if smtp_backend:
        cfg["smtp"]["backend"] = smtp_backend

    open_host = _env_bool("SUITE_OPEN_HOST")
    if open_host is not None:
        cfg["local_dev_open_host"] = open_host

    allowed_env = (os.environ.get("SUITE_ALLOWED_HOSTS") or "").strip()
    if allowed_env:
        cfg["allowed_hosts"] = [h.strip() for h in allowed_env.split(",") if h.strip()]

    # 路径解析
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
    cfg["_config_path"] = str(Path(chosen_path).resolve()) if chosen_path else ""
    cfg["_config_dir"] = str(base_dir)

    _validate(cfg)
    return cfg


def _validate(cfg: Dict[str, Any]) -> None:
    for field in ("portal_port", "gateway_port"):
        value = cfg[field]
        if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= 65535):
            raise SuiteConfigError("%s 必须是 1-65535 的整数" % field)
    if cfg["portal_port"] == cfg["gateway_port"]:
        raise SuiteConfigError("门户端口与网关端口不能相同")
    cfg["usage_mode"] = str(cfg.get("usage_mode") or "portal").strip().lower()
    if cfg["usage_mode"] not in USAGE_MODES:
        raise SuiteConfigError("usage_mode 只能是 %s" % " / ".join(USAGE_MODES))
    cfg["gateway_engine"] = str(cfg.get("gateway_engine") or "python").strip().lower()
    if cfg["gateway_engine"] not in GATEWAY_ENGINES:
        raise SuiteConfigError("gateway_engine 只能是 %s" % " / ".join(GATEWAY_ENGINES))
    email = str((cfg.get("admin") or {}).get("email") or "").strip()
    if not email or "@" not in email:
        raise SuiteConfigError("admin.email 必须是有效邮箱地址")
    smtp_backend = str((cfg.get("smtp") or {}).get("backend") or "").strip().lower()
    if smtp_backend not in ("file", "smtp", "console"):
        raise SuiteConfigError("smtp.backend 只能是 file / smtp / console")
    cfg["smtp"]["backend"] = smtp_backend
    for key in ("public_url",):
        text = str(cfg.get(key) or "").strip().rstrip("/")
        if text and not (text.startswith("http://") or text.startswith("https://")):
            raise SuiteConfigError("%s 必须以 http:// 或 https:// 开头" % key)
        cfg[key] = text
