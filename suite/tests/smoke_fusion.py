#!/usr/bin/env python3
"""端到端单进程融合冒烟测试（纯标准库）。

以独立子进程运行唯一入口 `run.py`，验证：
  1. 只启动一个进程、只监听一个端口，同一端口上同时响应门户接口与网关原生接口；
  2. 运营内嵌网关面板页 /dashboard、/health、/settings、/accounts 在同一端口正常工作；
  3. 门户 OTP 登录、step-up 建 Key、用户 /v1 代理在同一端口闭环（不发生代理死循环）；
  4. 伪造内部跳转头无法绕过门户鉴权；
  5. 发送停机信号后单进程以退出码 0 干净退出，端口完全释放。
"""

from __future__ import annotations

import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

PANEL_PW = "SuitePanel#2026Smoke!"
ADMIN_EMAIL = "admin@portal.local"
ADMIN_PW = "TestOnly#Pass2026"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_req(port, method, path, body=None, headers=None, timeout=20):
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
    content_type = resp.getheader("Content-Type") or ""
    conn.close()
    text = raw.decode("utf-8", "replace")
    data = None
    if "json" in content_type or text.lstrip().startswith("{"):
        try:
            data = json.loads(text)
        except ValueError:
            data = None
    return status, data, all_headers, text


def snapshot_outbox(outbox_dir: Path):
    return {p.name for p in outbox_dir.glob("*.txt")}


def latest_outbox_code(outbox_dir: Path, before_names) -> str:
    deadline = time.time() + 15
    while time.time() < deadline:
        files = [p for p in outbox_dir.glob("*.txt") if p.name not in before_names]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for p in files:
            txt = p.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"(\d{6})", txt)
            if m:
                return m.group(1)
        time.sleep(0.3)
    raise RuntimeError("未能在 outbox 读到新验证码")


def check(cond, label):
    if not cond:
        raise AssertionError("FAIL: " + label)
    print("PASS: " + label, flush=True)


def _port_listening(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def main():
    port = free_port()
    tmp = Path(tempfile.mkdtemp(prefix="wb-suite-single-"))
    cfg_file = tmp / "suite.json"
    cfg_file.write_text(json.dumps({
        "host": "127.0.0.1",
        "port": port,
        "data_dir": str(tmp / "data"),
        "public_url": "",
        "admin": {"email": ADMIN_EMAIL, "password": ADMIN_PW},
        "gateway": {"panel_password": PANEL_PW},
        "smtp": {"backend": "file"},
    }), encoding="utf-8")

    server_log_path = tmp / "server.log"
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True

    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    # 防止测试进程继承外部系统代理干扰本地回环
    env.pop("HTTP_PROXY", None)
    env.pop("HTTPS_PROXY", None)

    with open(server_log_path, "wb") as logf:
        proc = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-u", str(ROOT / "run.py"),
             "--config", str(cfg_file), "--data-dir", str(tmp / "data")],
            cwd=str(ROOT), env=env, stdout=logf, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, **kwargs)

        try:
            deadline = time.time() + 60
            ready = False
            while time.time() < deadline:
                if proc.poll() is not None:
                    break
                try:
                    st, _, _, _ = http_req(port, "GET", "/api/health", timeout=3)
                    if st == 200:
                        ready = True
                        break
                except Exception:
                    pass
                time.sleep(0.5)
            if not ready:
                raise AssertionError("单进程未就绪，日志：\n" + server_log_path.read_text(encoding="utf-8", errors="replace")[-3000:])
            check(True, "唯一入口 run.py 子进程启动并就绪（pid=%d，单端口 %d）" % (proc.pid, port))

            # 同一端口上的网关路由与门户路由
            st, gw_h, _, _ = http_req(port, "GET", "/health")
            check(st == 200 and isinstance(gw_h, dict) and "ok" in gw_h,
                  "网关 /health 在同一端口返回 200")
            st, _, _, html = http_req(port, "GET", "/dashboard")
            check(st == 200 and ("<html" in html.lower()) and len(html) > 10000,
                  "网关原生面板 /dashboard 在同一端口返回 HTML（%d 字节）" % len(html))

            st, login, _, _ = http_req(port, "POST", "/panel/login", {"password": PANEL_PW})
            check(st == 200 and login.get("token"), "同端口 /panel/login 换令牌成功")
            panel_token = login["token"]
            ptok = {"X-Panel-Token": panel_token}

            st, gm, _, _ = http_req(port, "GET", "/v1/models?realm=all", headers=ptok, timeout=30)
            check(st == 200 and isinstance(gm.get("data"), list),
                  "原生面板带 X-Panel-Token 调 /v1/models 直达网关 200（%d 个模型）"
                  % len(gm.get("data") or []))

            st, body, _, _ = http_req(port, "POST", "/settings/save",
                                      {"api_keys": [], "deleted_api_key_ids": [],
                                       "account_pool": True}, headers=ptok)
            check(st == 200 and body.get("account_pool") is True,
                  "同端口 /settings/save account_pool 补丁生效")
            http_req(port, "POST", "/settings/save",
                     {"api_keys": [], "deleted_api_key_ids": [], "account_pool": False}, headers=ptok)

            st, acc, _, _ = http_req(port, "GET", "/accounts", headers=ptok)
            check(st == 200 and "models" in acc and "realm" in acc,
                  "同端口 /accounts 凭面板令牌 200 且含 models/realm")

            # 门户登录与 Key
            outbox = tmp / "data" / "outbox"
            before_login = snapshot_outbox(outbox)
            st, sres, _, _ = http_req(port, "POST", "/api/auth/login", {
                "email": ADMIN_EMAIL, "password": ADMIN_PW, "fingerprint": "fp-single"})
            sdata = (sres or {}).get("data") or {}
            cid = sdata.get("id") or sdata.get("challenge_id")
            check(st == 200 and bool(cid), "门户 OTP 登录第一步（同端口 /api/auth/login）")
            code = latest_outbox_code(outbox, before_login)
            st, ver, hdrs, _ = http_req(port, "POST", "/api/auth/login/verify", {
                "id": cid, "challenge_id": cid, "email": ADMIN_EMAIL,
                "code": code, "fingerprint": "fp-single"})
            cookies = [v for k, v in hdrs if k.lower() == "set-cookie"]
            check(st == 200 and cookies, "邮箱 OTP 验证并签发会话 Cookie")
            cookie = cookies[0].split(";", 1)[0]

            st, me, _, _ = http_req(port, "GET", "/api/me", headers={"Cookie": cookie})
            csrf = ((me or {}).get("data") or {}).get("csrf") or ""
            check(st == 200 and bool(csrf), "同端口 /api/me 获取会话与 CSRF")
            auth = {"Cookie": cookie, "X-CSRF-Token": csrf}

            before_su = snapshot_outbox(outbox)
            st, su, _, _ = http_req(port, "POST", "/api/auth/step-up/start",
                                    {"action": "key_create"}, headers=auth)
            su_id = ((su or {}).get("data") or {}).get("id")
            su_code = latest_outbox_code(outbox, before_su)
            st, created, _, _ = http_req(port, "POST", "/api/keys/create", {
                "name": "smoke-single", "step_up_challenge_id": su_id,
                "step_up_code": su_code,
                "idempotency_key": "smoke-single-%d" % int(time.time()),
            }, headers=auth)
            plain_key = ((created or {}).get("data") or {}).get("api_key") or ""
            check(st == 200 and plain_key.startswith("sk-wb-"),
                  "同端口 step-up 创建用户 Key 成功")

            st, models, _, _ = http_req(port, "GET", "/v1/models",
                                        headers={"Authorization": "Bearer " + plain_key}, timeout=60)
            check(st == 200 and isinstance(models.get("data"), list),
                  "用户 Key 经同端口 /v1 自计量代理访问网关成功（%d 个模型，无死循环）"
                  % len(models.get("data") or []))

            st, _, _, _ = http_req(port, "GET", "/v1/models",
                                   headers={"Authorization": "Bearer sk-wb-bad",
                                            "X-Suite-Internal-Hop": "forged"},
                                   timeout=60)
            check(st == 401, "伪造跳转头+错误 Key 仍走门户鉴权并返回 401")

            # 原生运营后台桥接接口与「网关勾选 → 门户模型」联动（同一套绿色界面后端）
            st, ov, _, _ = http_req(port, "GET", "/api/admin/gateway/overview", headers=auth)
            check(st == 200 and (ov.get("data") or {}).get("health") is not None,
                  "运营后台 /api/admin/gateway/overview 原生桥接成功（无需面板令牌到前端）")

            st, sel, _, _ = http_req(port, "GET", "/api/admin/gateway/model-selection", headers=auth)
            catalog = ((sel or {}).get("data") or {}).get("catalog") or []
            check(st == 200 and catalog, "网关模型候选目录桥接返回 %d 个模型" % len(catalog))

            three = [m["id"] for m in catalog[:3]]
            st, saved, _, _ = http_req(port, "POST", "/api/admin/gateway/model-selection",
                                       {"models": three}, headers=auth, timeout=60)
            pdata = (saved or {}).get("data") or {}
            check(st == 200 and pdata.get("selected_models") == three
                  and pdata.get("portal_sync") is not None,
                  "网关勾选保存后自动触发门户模型同步")

            st, pm, _, _ = http_req(port, "GET", "/api/admin/models", headers=auth)
            pmodels = ((pm or {}).get("data") or {}).get("models") or []
            avail_ids = {str(m.get("id")) for m in pmodels if m.get("available", True)}
            check(st == 200 and all(m in avail_ids for m in three),
                  "门户模型管理中三个勾选模型已同步生效")

            # 还原不限制，避免影响后续环境
            http_req(port, "POST", "/api/admin/gateway/model-selection",
                     {"models": []}, headers=auth, timeout=60)

        finally:
            if proc.poll() is None:
                try:
                    if os.name == "nt":
                        proc.send_signal(signal.CTRL_BREAK_EVENT)
                    else:
                        os.killpg(proc.pid, signal.SIGTERM)
                except Exception:
                    proc.terminate()

    try:
        rc = proc.wait(timeout=30)
        exited_clean = (rc == 0)
        exit_code = rc
    except subprocess.TimeoutExpired:
        proc.kill()
        exit_code = "timeout-killed"
        exited_clean = False

    check(exited_clean, "收到停机信号后单进程以退出码 0 干净退出（rc=%s）" % exit_code)
    time.sleep(0.5)
    check(not _port_listening(port), "停机后唯一端口 %d 已完全释放" % port)
    print("\nSINGLE-PROCESS SMOKE ALL PASS")
    try:
        for p in tmp.rglob("*"):
            pass
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    except Exception:
        pass


if __name__ == "__main__":
    main()
