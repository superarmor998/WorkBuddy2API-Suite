#!/usr/bin/env python3
"""基座 + 模块挂载端到端冒烟测试（启动的是上游原生 wb_upgrade.py，不启动任何自定义服务）。

验证：
1. 基座 `/` 原生面板 HTML 原样可用，并带注入的 `/portal` 模块入口按钮；`/health` 与 `/v1` 归基座；
2. 同端口 `/portal` 加载模块 UI（静态资源在 `/portal-assets/`），`/api/*` 返回模块 JSON；
3. 模块管理员 OTP 登录、step-up 创建的 `sk-wb-` Key 直接写进基座 `api_keys`，可直连基座原生 `/v1/models`；
4. 基座自身 `/api/external/*` 不被模块抢占；
5. 停机后基座进程组退出、测试端口释放。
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
sys.path.insert(0, str(ROOT / "backend"))

PANEL_PW = "TestOnly#PanelLocal1"
ADMIN_EMAIL = "admin@portal.local"
ADMIN_PW = "TestOnly#Pass2026"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_req(port, method, path, body=None, headers=None, timeout=25):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        hdrs["Content-Type"] = "application/json"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    conn.request(method, path, body=data, headers=hdrs)
    resp = conn.getresponse()
    raw = resp.read()
    status = resp.status
    all_headers = resp.getheaders()
    ctype = resp.getheader("Content-Type") or ""
    conn.close()
    text = raw.decode("utf-8", "replace")
    data_obj = None
    if "json" in ctype or text.lstrip().startswith("{"):
        try:
            data_obj = json.loads(text)
        except ValueError:
            data_obj = None
    return status, data_obj, all_headers, text


def check(cond, label):
    if not cond:
        raise AssertionError("FAIL: " + label)
    print("PASS: " + label, flush=True)


def snapshot_files(d: Path):
    return {p.name for p in d.glob("*.txt")}


def latest_code(d: Path, before):
    for _ in range(30):
        files = [p for p in d.glob("*.txt") if p.name not in before]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for p in files:
            txt = p.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"验证码(?:是)?[：:\s]+(\d{6})", txt) or re.search(r"(?<!\d)(\d{6})(?!\d)", txt)
            if m:
                return m.group(1)
        time.sleep(0.4)
    raise RuntimeError("outbox 未找到验证码")


def _port_listening(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def main():
    import wb_settings

    port = free_port()
    tmp = Path(tempfile.mkdtemp(prefix="wb-base-mod-"))
    accounts = tmp / "accounts"
    usage = tmp / "usage"
    mod_data = tmp / "mod-data"
    accounts.mkdir()
    usage.mkdir()
    wb_settings.set_panel_password(str(accounts), PANEL_PW)

    env = dict(os.environ)
    env.update({
        "PYTHONUTF8": "1",
        "WB_GATEWAY_ENGINE": "python",
        "WB_PANEL_PASSWORD": PANEL_PW,
        "WB_MODULE_DATA_DIR": str(mod_data),
        "WB_MODULE_ADMIN_EMAIL": ADMIN_EMAIL,
        "WB_MODULE_ADMIN_PASSWORD": ADMIN_PW,
        "WB_MODULE_SMTP_BACKEND": "file",
        "PORT": str(port),
        "WB_SUITE_SKIP_MODULES": "",
    })
    env.pop("HTTP_PROXY", None)
    env.pop("HTTPS_PROXY", None)

    log_path = tmp / "base.log"
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True

    # 启动上游原版启动器 wb_upgrade.py —— 基座就是 workbuddy2api-hub 自己
    with open(log_path, "wb") as logf:
        proc = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-u",
             str(ROOT / "backend" / "wb_upgrade.py"),
             "--port", str(port),
             "--accounts-dir", str(accounts),
             "--usage-dir", str(usage)],
            cwd=str(ROOT / "backend"), env=env,
            stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kwargs)
        try:
            deadline = time.time() + 60
            base_ready = False
            while time.time() < deadline:
                try:
                    st, data, _, _ = http_req(port, "GET", "/health", timeout=3)
                    if st == 200 and isinstance(data, dict) and "realm" in data:
                        base_ready = True
                        break
                except Exception:
                    pass
                time.sleep(0.5)
            check(base_ready, "上游基座 wb_upgrade.py 启动并就绪（单端口 %d）" % port)

            # 基座首页直接是上游原生 dashboard.html（集成侧栏分组与扩展脚本），无任何跳转按钮或二次页面
            st, _, hdrs, html = http_req(port, "GET", "/")
            check(st == 200 and "panelPwdInput" in html and 'id="modNavGroup"' in html
                  and 'data-next-tab="modUsers"' in html and "/module-assets/panel-ext.js" in html
                  and 'id="modPanelLogoutBtn"' in html and "/module-assets/user-ext.js" not in html
                  and 'usrGateOpenBtn' not in html and 'href="/portal"' not in html,
                  "基座管理员首页仅含管理页签与退出按钮，完全无用户登录混入")

            st, _, uhdrs, uhtml = http_req(port, "GET", "/user")
            check(st == 200 and "userLoginView" in uhtml and "/module-assets/user-ext.js" in uhtml
                  and "panelPwdInput" not in uhtml and "panelGate" not in uhtml
                  and any(k.lower() == "content-security-policy" and "script-src 'self' 'unsafe-inline'" in v for k, v in uhdrs),
                  "用户端专属路径 /user 返回独立用户页（无面板密码框，与管理后台彻底分开）")

            st, _, ch, js = http_req(port, "GET", "/module-assets/panel-ext.js")
            check(st == 200 and "modUsers" in js and "nextGo" in js
                  and any(k.lower() == "content-type" and "javascript" in v.lower() for k, v in ch),
                  "原生集成脚本 /module-assets/panel-ext.js 正常返回")

            st, ext_res, _, _ = http_req(port, "GET", "/api/external/keys")
            check(isinstance(ext_res, dict) and isinstance(ext_res.get("error"), dict),
                  "基座自身 /api/external/* 未被模块抢占（返回网关原生错误结构）")

            # 鉴权：未带面板令牌 401；带基座面板 X-Panel-Token 直接调模块管理接口（零二次登录）
            st, _, _, _ = http_req(port, "GET", "/api/admin/users")
            check(st == 401, "未带基座面板令牌访问模块管理接口返回 401")
            ptok = {"X-Panel-Token": _panel_token(port)}
            st, users_res, _, _ = http_req(port, "GET", "/api/admin/users", headers=ptok)
            check(st == 200 and users_res.get("ok") and isinstance(users_res.get("data"), dict),
                  "仅凭基座 X-Panel-Token 直接调模块 /api/admin/users 返回 200（免二次登录）")

            new_email = "nativeuser%d@test.local" % int(time.time())
            st, created_u, _, _ = http_req(port, "POST", "/api/admin/users/create", {
                "email": new_email, "password": "TestOnly#Pass2026", "plan": "plus",
            }, headers=ptok)
            cdata = (created_u or {}).get("data") or {}
            uid = cdata.get("user_id")
            check(st == 200 and uid and cdata.get("key_provisioned"),
                  "模块管理接口新建用户并自动下发 sk-wb- Key 到基座")

            st, patched, _, _ = http_req(port, "PATCH", "/api/admin/users/%d" % uid,
                                         {"plan": "pro"}, headers=ptok)
            check(st == 200 and (patched or {}).get("ok"),
                  "仅凭基座面板令牌 PATCH 修改用户套餐（内部面板授权标记生效）")

            st, bset, _, _ = http_req(port, "GET", "/settings",
                                      headers={"X-Panel-Token": _panel_token(port)}, timeout=20)
            check(st == 200 and any(k.get("name", "").startswith("portal:") for k in (bset.get("api_keys") or [])),
                  "模块签发的 Key 已真实写入基座网关 api_keys 列表")

            # 同一 keep-alive 连接连续拉模块管理接口（带面板令牌），验证响应帧严格对齐
            kc = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
            ka_ok = True
            for path in ("/api/admin/users", "/api/admin/stats", "/api/admin/models", "/api/admin/users",
                         "/api/admin/stats", "/api/admin/plans", "/api/admin/stats", "/api/admin/users"):
                kc.request("GET", path, headers=ptok)
                r = kc.getresponse()
                raw = r.read()
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                    if r.status != 200 or not isinstance(parsed, dict):
                        ka_ok = False
                        break
                except Exception:
                    ka_ok = False
                    break
            kc.close()
            check(ka_ok, "单条 keep-alive 连接连续 8 个模块 API 请求响应帧全部完整合法")

            # ============ 用户端自助链路（Cookie 会话，不走管理员面板令牌） ============
            # 定时任务状态与手动立即触发（管理员面板令牌）
            st, sch1, _, _ = http_req(port, "GET", "/api/admin/scheduler", headers=ptok)
            sjobs = ((sch1 or {}).get("data") or {}).get("jobs") or []
            cleanup_before = next((j.get("run_count", 0) for j in sjobs if j.get("name") == "cleanup"), 0)
            check(st == 200 and len(sjobs) >= 7, "定时任务状态接口 /api/admin/scheduler 返回全部周期任务")
            st, trig, _, _ = http_req(port, "POST", "/api/admin/scheduler/trigger",
                                      {"job": "cleanup"}, headers=ptok)
            check(st == 200 and ((trig or {}).get("data") or {}).get("accepted"),
                  "定时任务手动立即触发接口 /api/admin/scheduler/trigger 受理")
            bumped = False
            for _ in range(20):
                _, s2, _, _ = http_req(port, "GET", "/api/admin/scheduler", headers=ptok)
                for j in ((s2 or {}).get("data") or {}).get("jobs") or []:
                    if j.get("name") == "cleanup" and j.get("run_count", 0) > cleanup_before:
                        bumped = True
                        break
                if bumped:
                    break
                time.sleep(0.3)
            check(bumped, "手动触发的定时任务由独立 worker 实际执行完成（run_count 递增）")

            u_email = "enduser%d@test.local" % int(time.time())
            u_pw = "TestOnly#EndUser2026"
            bef_reg = snapshot_files(mod_data / "outbox")
            st, rstart, _, _ = http_req(port, "POST", "/api/auth/register/start",
                                        {"email": u_email, "password": u_pw})
            check(st == 200 and (rstart or {}).get("ok"),
                  "用户端公开接口 /api/auth/register/start 发注册验证码成功")
            reg_code = latest_code(mod_data / "outbox", bef_reg)
            st, rver, rvh, _ = http_req(port, "POST", "/api/auth/register/verify",
                                        {"email": u_email, "code": reg_code})
            u_cookies = [v for k, v in rvh if k.lower() == "set-cookie" and "wb_portal_sid=" in v]
            check(st == 200 and (rver or {}).get("ok") and u_cookies,
                  "用户端邮箱验证码注册成功并下发 HttpOnly 用户会话 Cookie" +
                  ("" if st == 200 and (rver or {}).get("ok") else " detail=" + json.dumps({"st": st, "body": rver, "code": reg_code}, ensure_ascii=False)))
            u_cookie = u_cookies[0].split(";", 1)[0]
            st, ume, _, _ = http_req(port, "GET", "/api/me", headers={"Cookie": u_cookie})
            ucsf = ((ume or {}).get("data") or {}).get("csrf") or ""
            check(st == 200 and bool(ucsf), "用户端仅凭会话 Cookie 访问 /api/me 成功")

            # CSRF / Origin 安全断言：缺 CSRF 拒绝写操作，跨站 Origin 拒绝
            st, _, _, _ = http_req(port, "POST", "/api/keys/toggle", {"id": 1, "enabled": False},
                                   headers={"Cookie": u_cookie})
            check(st == 403, "用户端缺少 X-CSRF-Token 的写请求被安全拒绝（403）")
            st, _, _, _ = http_req(port, "POST", "/api/keys/toggle", {"id": 1, "enabled": False},
                                   headers={"Cookie": u_cookie, "X-CSRF-Token": ucsf,
                                            "Origin": "http://evil.invalid"})
            check(st == 403, "用户端跨站 Origin 的写请求被拒绝（403）")

            # step-up 邮箱验证后自助建第二个 Key，直接调基座原生 /v1
            bef_su = snapshot_files(mod_data / "outbox")
            st, us_u, _, _ = http_req(port, "POST", "/api/auth/step-up/start",
                                      {"action": "key_create"},
                                      headers={"Cookie": u_cookie, "X-CSRF-Token": ucsf})
            su_id = ((us_u or {}).get("data") or {}).get("id")
            su_code = latest_code(mod_data / "outbox", bef_su)
            st, kc_res, _, _ = http_req(port, "POST", "/api/keys/create", {
                "name": "enduser-self-key",
                "step_up_challenge_id": su_id, "step_up_code": su_code,
                "idempotency_key": "ukey-%d" % int(time.time()),
            }, headers={"Cookie": u_cookie, "X-CSRF-Token": ucsf})
            u_key = ((kc_res or {}).get("data") or {}).get("api_key") or ""
            check(st == 200 and u_key.startswith("sk-wb-"),
                  "用户端自助创建 sk-wb- Key 成功" + ("" if st == 200 and u_key else " detail=" + json.dumps({"st": st, "su_id": su_id, "su_start": us_u, "body": kc_res}, ensure_ascii=False)))
            st, um, _, _ = http_req(port, "GET", "/v1/models",
                                    headers={"Authorization": "Bearer " + u_key}, timeout=40)
            check(st == 200 and isinstance(um.get("data"), list),
                  "用户端自己创建的 Key 直连基座原生 /v1/models 返回 200")
            st, umod, _, _ = http_req(port, "GET", "/api/models", headers={"Cookie": u_cookie})
            check(st == 200 and (umod or {}).get("ok"), "用户端模型广场接口 /api/models 返回正常")
            st, ul, _, _ = http_req(port, "POST", "/api/auth/logout", {},
                                    headers={"Cookie": u_cookie, "X-CSRF-Token": ucsf})
            st2, _, _, _ = http_req(port, "GET", "/api/me", headers={"Cookie": u_cookie})
            check(st == 200 and st2 == 401, "用户退出登录后原会话立即失效")
        except Exception:
            print("=== BASE LOG TAIL ===")
            print(log_path.read_text(encoding="utf-8", errors="replace")[-3500:])
            raise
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
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                pass
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                               capture_output=True, timeout=15)
            time.sleep(1.0)

    log_text = log_path.read_text(encoding="utf-8", errors="replace")
    check("closed database" not in log_text, "基座与模块全部运行日志无 closed database 异常")
    check(not _port_listening(port), "停机后基座端口 %d 已释放（无孤儿监听进程）" % port)
    print("\nBASE + MODULE SMOKE ALL PASS")


def _panel_token(port):
    st, data, _, _ = http_req(port, "POST", "/panel/login", {"password": PANEL_PW})
    return (data or {}).get("token") or ""


if __name__ == "__main__":
    main()
