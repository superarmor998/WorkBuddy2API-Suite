"""运营后台原生「网关控制台」桥接：通过门户后端调用内嵌网关管理接口。

设计要点：
* 浏览器只和门户 /api/admin/gateway/* 同源交互（Cookie + CSRF + 门户 admin 权限），
  网关的 X-Panel-Token 只在后端内存里使用，绝不返回给前端。
* 返回结果统一走 _clean 过滤白名单字段并转 JSON 安全类型，不回显 api_keys 明文或敏感配置。
* 在「模型勾选」里保存网关模型清单后，立即调用 portal.sync_models 同步到门户模型管理/模型广场。
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

from wbportal.service import PortalError

_REALM_VALUES = ("intl", "cn", "codearts", "raccoon")
_ACCOUNT_ACTIONS = ("enable", "disable", "test", "group", "weight", "delete")
_SETTINGS_BOOL_KEYS = (
    "models_only_available", "pool_separation_enabled", "account_pool",
    "unified_models_enabled", "enable_anthropic_messages", "realm_fallback_enabled",
)

_SETTINGS_VIEW_KEYS = (
    "version", "models_only_available", "pool_separation_enabled", "account_pool",
    "unified_models_enabled", "enable_anthropic_messages", "realm_fallback_enabled",
    "realm_fallback_chain", "pricing_enabled", "model_aliases_enabled",
    "filter_models_by_key", "auth_required", "gateway_runtime_engine",
)


def _clean(obj):
    return json.loads(json.dumps(obj, ensure_ascii=False, default=str))


def _audit(portal, ctx, action, target="", detail=""):
    user = ctx.get("user") or {}
    try:
        portal.store.audit(user.get("id"), user.get("email") or "", action,
                           target=str(target or "")[:200], ip=str(ctx.get("ip") or ""),
                           detail=str(detail or "")[:1000])
    except Exception:
        pass


def _gw(portal):
    gw = portal.gateway
    if gw is None:
        raise PortalError("内嵌网关客户端未初始化", status=503, code="gateway_unavailable")
    return gw


def _account_brief(raw: Dict[str, Any]) -> Dict[str, Any]:
    meta = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
    return {
        "uid": str(raw.get("uid") or ""),
        "nickname": str(raw.get("nickname") or raw.get("uid") or "")[:80],
        "group_name": str(raw.get("group_name") or "")[:60],
        "weight": int(raw.get("weight") or 1),
        "enabled": raw.get("enabled", True) is not False,
        "scope": str(raw.get("scope") or "text"),
        "health": str(raw.get("health") or "unknown"),
        "consecutive_failures": int(raw.get("consecutive_failures") or 0),
        "realm": str(raw.get("realm") or ""),
        "last_error": str(meta.get("last_error") or "")[:240],
    }


def list_accounts(portal, ctx=None, provider="workbuddy") -> Dict[str, Any]:
    provider = str(provider or "workbuddy").strip().lower()
    if provider not in ("workbuddy", "codearts", "raccoon"):
        raise PortalError("不支持的渠道", status=400, code="bad_provider")
    snap = _gw(portal).channel_accounts(provider)
    accounts = [_account_brief(a) for a in (snap.get("accounts") or [])
                if isinstance(a, dict)]
    enabled = sum(1 for a in accounts if a["enabled"])
    return _clean({
        "provider": provider,
        "realm": snap.get("realm") or "",
        "total": len(accounts),
        "enabled": enabled,
        "models": snap.get("models") or [],
        "accounts": accounts,
    })


def settings_view(portal, ctx=None) -> Dict[str, Any]:
    raw = _gw(portal)._panel_call("GET", "/settings")
    out = {k: raw.get(k) for k in _SETTINGS_VIEW_KEYS if k in raw}
    out["account_pool"] = raw.get(
        "account_pool", raw.get("pool_separation_enabled", False))
    return _clean(out)


def overview(portal, ctx=None) -> Dict[str, Any]:
    gw = _gw(portal)
    try:
        health = gw.health()
        health_summary = {
            "ok": health.get("ok", True),
            "version": health.get("version") or "",
            "accounts": health.get("accounts"),
            "accounts_ready": health.get("accounts_ready"),
            "accounts_ready_current_realm": health.get("accounts_ready_current_realm"),
            "realm": health.get("realm") or "",
            "crypto_ok": health.get("crypto_ok", True),
        }
    except Exception as exc:
        health_summary = {"ok": False, "error": str(exc)[:200]}

    try:
        realm_info = gw._panel_call("GET", "/realm")
    except Exception as exc:
        realm_info = {"current": health_summary.get("realm") or "", "error": str(exc)[:200]}

    settings = settings_view(portal)
    accts = list_accounts(portal, provider="workbuddy")
    return _clean({
        "health": health_summary,
        "realm": realm_info,
        "settings": settings,
        "accounts": {
            "total": accts["total"], "enabled": accts["enabled"], "realm": accts["realm"],
        },
    })


def switch_realm(portal, ctx, payload: Dict[str, Any]) -> Dict[str, Any]:
    realm = str((payload or {}).get("realm") or "").strip().lower()
    if realm not in _REALM_VALUES:
        raise PortalError("出口只能是 intl / cn / codearts / raccoon", status=400,
                          code="bad_realm")
    res = _gw(portal)._panel_call("POST", "/realm", {"realm": realm})
    _audit(portal, ctx, "gateway_realm_switch", target=realm)
    return _clean(res)


def account_action(portal, ctx, payload: Dict[str, Any]) -> Dict[str, Any]:
    payload = payload or {}
    provider = str(payload.get("provider") or "workbuddy").strip().lower()
    action = str(payload.get("action") or "").strip().lower()
    if provider not in ("workbuddy", "codearts", "raccoon"):
        raise PortalError("不支持的渠道", status=400, code="bad_provider")
    if action not in _ACCOUNT_ACTIONS:
        raise PortalError("不支持的账号操作", status=400, code="bad_action")
    uid = str(payload.get("uid") or "").strip()
    if not uid:
        raise PortalError("缺少账号 uid", status=400, code="missing_uid")
    call_payload: Dict[str, Any] = {"uid": uid}
    if action in ("group", "weight"):
        call_payload["group_name"] = str(payload.get("group") or payload.get("group_name") or "")
        if action == "weight":
            call_payload["weight"] = payload.get("weight")
    res = _gw(portal).channel_account_action(provider, action, call_payload)
    _audit(portal, ctx, "gateway_account_%s" % action, target=uid,
           detail="provider=%s group=%s weight=%s" % (
               provider, call_payload.get("group_name") or "", call_payload.get("weight") or ""))
    return _clean({"ok": True, "result": res})


def model_selection(portal, ctx=None) -> Dict[str, Any]:
    gw = _gw(portal)
    configured, selected = gw.selected_models()
    # 带面板令牌请求 /v1/models 时网关旁路勾选过滤，拿到完整候选目录供勾选。
    raw = gw._panel_call("GET", "/v1/models?realm=all")
    catalog = []
    seen = set()
    for item in (raw.get("data") or []) if isinstance(raw, dict) else []:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or "").strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        catalog.append({
            "id": mid,
            "name": str(item.get("name") or mid)[:120],
            "owned_by": str(item.get("owned_by") or "")[:60],
        })
    # 已勾选但当前目录未返回的模型也保留在列表里，避免误取消
    for mid in selected:
        if mid not in seen:
            catalog.append({"id": mid, "name": mid, "owned_by": "custom"})
            seen.add(mid)
    return _clean({
        "configured": bool(configured),
        "selected_models": list(selected),
        "catalog": catalog,
    })


def save_model_selection(portal, ctx, payload: Dict[str, Any]) -> Dict[str, Any]:
    raw_models = (payload or {}).get("models")
    if not isinstance(raw_models, list):
        raise PortalError("models 必须是字符串数组", status=400, code="bad_models")
    clean_models: List[str] = []
    seen = set()
    for item in raw_models:
        mid = str(item or "").strip()
        if mid and mid not in seen:
            seen.add(mid)
            clean_models.append(mid[:120])
        if len(clean_models) >= 200:
            break
    gw = _gw(portal)
    res = gw._panel_call("POST", "/agents/model-selection", {"models": clean_models})
    sync_result = None
    sync_error = ""
    try:
        sync_count = portal.sync_models(force=True)
        sync_result = {"count": int(sync_count or 0)}
    except Exception as exc:
        sync_error = str(exc)[:240]
    _audit(portal, ctx, "gateway_model_selection_save",
           target="count:%d" % len(clean_models),
           detail=json.dumps(clean_models[:20], ensure_ascii=False))
    return _clean({
        "ok": True,
        "configured": res.get("configured", True) if isinstance(res, dict) else True,
        "selected_models": res.get("selected_models", clean_models) if isinstance(res, dict) else clean_models,
        "portal_sync": sync_result,
        "portal_sync_error": sync_error,
    })


def save_settings(portal, ctx, payload: Dict[str, Any]) -> Dict[str, Any]:
    raw = (payload or {}).get("settings")
    if not isinstance(raw, dict):
        raise PortalError("settings 必须是对象", status=400, code="bad_settings")
    clean = {}
    for key in _SETTINGS_BOOL_KEYS:
        if key in raw:
            if not isinstance(raw[key], bool):
                raise PortalError("%s 必须是布尔值" % key, status=400, code="bad_settings")
            clean[key] = raw[key]
    # account_pool 与 pool_separation_enabled 保持同源
    if "account_pool" in clean and "pool_separation_enabled" not in clean:
        clean["pool_separation_enabled"] = clean["account_pool"]
    elif "pool_separation_enabled" in clean and "account_pool" not in clean:
        clean["account_pool"] = clean["pool_separation_enabled"]
    if not clean:
        raise PortalError("没有可更新的配置字段", status=400, code="empty_settings")
    res = _gw(portal)._save_channel_settings(clean)
    _audit(portal, ctx, "gateway_settings_save", target=",".join(sorted(clean)))
    out = {k: res.get(k) for k in _SETTINGS_VIEW_KEYS if isinstance(res, dict) and k in res}
    return _clean({"ok": True, "settings": out or settings_view(portal)})
