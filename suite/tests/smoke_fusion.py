#!/usr/bin/env python3
"""端到端融合冒烟测试（纯标准库，无第三方依赖）。

在临时目录中真实启动上游网关（wb_upgrade.py）+ 门户（run.py），验证：
  1. 编排层预设的网关面板口令可直接换 token；网关补丁（account_pool /accounts）生效；
  2. 门户自动连上网关（服务 Key 自动创建），管理员经邮箱 OTP 登录拿到会话 Cookie 与 CSRF；
  3. 门户代理把用户 sk-wb- Key 的 /v1/models 请求正确转发到网关，错误 Key 返回上游 401；
  4. Supervisor 能同时优雅回收网关进程树与门户进程（不残留占用端口）。
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import re
import socket
import sys
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite.bootstrap import prepare_runtime  # noqa: E402
from suite.config import load_config  # noqa: E402
from suite.supervisor import Supervisor  # noqa: E402

PANEL_PW = "SuitePanel#2026Smoke!"
ADMIN_EMAIL = "admin@portal.local"
ADMIN_PW = "TestOnly#Pass2026"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_json(port, method, path, body=None, headers=None, timeout=20):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    hdrs = dict(headers or {})
    payload = None
    if body is not None:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    conn.request(method, path, body=payload, headers=hdrs)
    resp = conn.getresponse()
    raw = resp.read()
    status = resp.status
    all_headers = resp.getheaders()
    conn.close()
    text = raw.decode("utf-8", "replace")
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        data = {"_raw": text[:500]}
    return status, data, all_headers


def snapshot_outbox(outbox_dir: Path) -> set:
    return {p.name for p in outbox_dir.glob("*.txt")}


def latest_outbox_code(outbox_dir: Path, before_names: set) -> str:
    deadline = time.time() + 15
    while time.time() < deadline:
        files = [p for p in outbox_dir.glob("*.txt") if p.name not in before_names]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for p in files:
            txt = p.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"(\d{6})", txt)
            if m:
                return m.group(1)
        time.sleep(0.4)
    raise RuntimeError("未能在 outbox 读到新验证码（before=%d）" % len(before_names))


def check(cond, label):
    if not cond:
        raise AssertionError("FAIL: " + label)
    print("PASS: " + label, flush=True)


def main():
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    gw_port = free_port()
    portal_port = free_port()
    while portal_port == gw_port:
        portal_port = free_port()

    with tempfile.TemporaryDirectory(prefix="wb-suite-smoke-") as tmp:
        data_dir = Path(tmp)
        cfg = load_config(data_dir=str(data_dir))
        cfg["portal_host"] = "127.0.0.1"
        cfg["portal_port"] = portal_port
        cfg["gateway_host"] = "127.0.0.1"
        cfg["gateway_port"] = gw_port
        cfg["usage_mode"] = "portal"
        cfg["smtp"]["backend"] = "file"
        cfg["admin"]["email"] = ADMIN_EMAIL
        cfg["admin"]["password"] = ADMIN_PW
        cfg["gateway"]["panel_password"] = PANEL_PW

        layout, envs, portal_cfg_path = prepare_runtime(cfg)
        envs["portal"]["WB_ADMIN_PASSWORD"] = ADMIN_PW
        envs["portal"]["WB_PANEL_PASSWORD"] = PANEL_PW

        sup = Supervisor(cfg, layout, envs, portal_cfg_path)
        thread = threading.Thread(target=sup.run, daemon=True)
        thread.start()

        try:
            # 1. 双进程健康
            deadline = time.time() + 60
            portal_ok = False
            while time.time() < deadline:
                try:
                    st, _, _ = http_json(portal_port, "GET", "/api/health", timeout=3)
                    if st == 200:
                        portal_ok = True
                        break
                except Exception:
                    pass
                time.sleep(1)
            check(portal_ok, "门户 /api/health 就绪")
            st, _, _ = http_json(gw_port, "GET", "/health")
            check(st == 200, "网关 /health 返回 200")

            # 2. 网关面板口令与融合补丁
            st, login, _ = http_json(gw_port, "POST", "/panel/login",
                                     {"password": PANEL_PW})
            check(st == 200 and login.get("token"), "预设面板口令换取 X-Panel-Token 成功")
            ptok = {"X-Panel-Token": login["token"]}

            st, body, _ = http_json(gw_port, "POST", "/settings/save",
                                    {"api_keys": [], "deleted_api_key_ids": [],
                                     "account_pool": True}, headers=ptok)
            check(st == 200 and body.get("account_pool") is True
                  and body.get("pool_separation_enabled") is True,
                  "account_pool 兼容字段写入并读回为 True")
            http_json(gw_port, "POST", "/settings/save",
                      {"api_keys": [], "deleted_api_key_ids": [], "account_pool": False},
                      headers=ptok)

            st, accounts, _ = http_json(gw_port, "GET", "/accounts", headers=ptok)
            check(st == 200 and isinstance(accounts.get("accounts"), list)
                  and "realm" in accounts and "models" in accounts,
                  "/accounts 仅凭面板令牌访问成功且包含 realm/models")

            # 3. 门户公开配置（单端口 /v1 自计量地址）
            st, pub, _ = http_json(portal_port, "GET", "/api/public/config")
            gw_base_shown = str(pub.get("gateway_base_url") or
                                (pub.get("data") or {}).get("gateway_base_url") or "")
            check(st == 200 and gw_base_shown.endswith("/v1"),
                  "门户公开展示 API 地址为门户 /v1 前缀：%s" % gw_base_shown)

            # 4. 管理员 OTP 登录
            before_login = snapshot_outbox(layout["outbox"])
            st, start_res, _ = http_json(portal_port, "POST", "/api/auth/login", {
                "email": ADMIN_EMAIL, "password": ADMIN_PW,
                "fingerprint": "suite-smoke-fp"})
            check(st == 200 and start_res.get("ok"), "登录第一步提交成功")
            sdata = start_res.get("data") or {}
            cookie = None
            csrf = ""
            if sdata.get("authenticated"):
                raise AssertionError("管理员未走邮箱 OTP，与预期不符")
            challenge_id = sdata.get("id") or sdata.get("challenge_id")
            check(bool(challenge_id), "拿到邮箱 OTP challenge id")
            code = latest_outbox_code(layout["outbox"], before_login)
            st, ver, hdrs = http_json(portal_port, "POST", "/api/auth/login/verify", {
                "id": challenge_id, "challenge_id": challenge_id,
                "email": ADMIN_EMAIL, "code": code,
                "fingerprint": "suite-smoke-fp"})
            set_cookies = [v for k, v in hdrs if k.lower() == "set-cookie"]
            check(st == 200 and ver.get("ok") and set_cookies,
                  "邮箱 OTP 验证通过并签发会话 Cookie")
            cookie = set_cookies[0].split(";", 1)[0]

            st, me, _ = http_json(portal_port, "GET", "/api/me",
                                  headers={"Cookie": cookie})
            check(st == 200 and me.get("ok"), "携带 Cookie 访问 /api/me 成功")
            csrf = ((me.get("data") or {}).get("csrf")) or ""
            check(bool(csrf), "从 /api/me 获取 CSRF 令牌")

            auth = {"Cookie": cookie, "X-CSRF-Token": csrf}

            # 5. 门户 Key → 门户 /v1 代理 → 网关
            st, keys_res, _ = http_json(portal_port, "GET", "/api/keys", headers=auth)
            keys = ((keys_res.get("data") or {}).get("keys")) or []
            check(st == 200, "查询 Key 列表成功（当前 %d 把）" % len(keys))

            before_step = snapshot_outbox(layout["outbox"])
            st, su, _ = http_json(portal_port, "POST", "/api/auth/step-up/start",
                                  {"action": "key_create"}, headers=auth)
            check(st == 200 and su.get("ok"), "Key 创建触发 step-up 挑战成功")
            su_data = su.get("data") or {}
            su_id = su_data.get("id") or su_data.get("challenge_id")
            su_code = latest_outbox_code(layout["outbox"], before_step)
            st, created, _ = http_json(portal_port, "POST", "/api/keys/create", {
                "name": "smoke-key",
                "step_up_challenge_id": su_id,
                "step_up_code": su_code,
                "idempotency_key": "smoke-key-%d" % int(time.time()),
            }, headers=auth)
            cdata = created.get("data") or {}
            plain_key = cdata.get("api_key") if isinstance(cdata.get("api_key"), str) else ""
            if not (st == 200 and plain_key.startswith("sk-wb-")):
                print("CREATE RESP:", st, json.dumps(created, ensure_ascii=False)[:800])
            check(st == 200 and plain_key.startswith("sk-wb-"),
                  "step-up 验证后创建用户 Key 成功（%s…）" % plain_key[:10])

            st, models, _ = http_json(portal_port, "GET", "/v1/models",
                                      headers={"Authorization": "Bearer " + plain_key},
                                      timeout=45)
            check(st == 200 and isinstance(models.get("data"), list),
                  "用户 Key 经门户自计量代理访问 /v1/models 返回 200（%d 个模型）"
                  % len(models.get("data") or []))

            st, _, _ = http_json(portal_port, "GET", "/v1/models",
                                 headers={"Authorization": "Bearer sk-wb-wrong-key"},
                                 timeout=45)
            check(st == 401, "伪造 Key 经门户代理被网关拒绝并透传 401")
        except Exception as exc:
            print("\n=== PORTAL LOG TAIL ===")
            print((layout["logs"] / "portal.log").read_text(encoding="utf-8", errors="replace")[-5000:])
            print("\n=== GATEWAY LOG TAIL ===")
            print((layout["logs"] / "gateway.log").read_text(encoding="utf-8", errors="replace")[-5000:])
            raise
        finally:
            sup.stop_requested = True
            sup.shutdown()
            thread.join(timeout=35)
        check(not thread.is_alive(), "Supervisor 线程正常退出")
        time.sleep(1.0)
        gw_gone = not _port_listening(gw_port)
        portal_gone = not _port_listening(portal_port)
        check(gw_gone and portal_gone, "网关与门户监听端口均已释放，无孤儿进程残留")
    print("\nSMOKE ALL PASS")


def _port_listening(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


if __name__ == "__main__":
    main()
