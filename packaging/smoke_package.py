#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对打包产物的实机冒烟：使用解包目录中的 Python 运行时启动网关并直连（不走任何系统代理）。"""
import argparse
import http.client
import os
import signal
import socket
import subprocess
import tempfile
import time
from pathlib import Path


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def get(port, path):
    # http.client 原生不读取系统代理环境变量，天然直连回环
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        conn.request("GET", path)
        r = conn.getresponse()
        b = r.read()
        return r.status, b
    finally:
        conn.close()


def main():
    ap = argparse.ArgumentParser(description="发布包实机启动冒烟")
    ap.add_argument("--dir", required=True, help="解包后的目录（内含 backend/ 与 modules/）")
    ap.add_argument("--python", default="", help="包内 Python 可执行文件路径（默认当前解释器）")
    args = ap.parse_args()

    root = Path(args.dir).resolve()
    py = Path(args.python).resolve() if args.python else Path(os.sys.executable)
    if not py.is_file():
        raise SystemExit(f"Python 解释器不存在：{py}")

    port = free_port()
    tmp = tempfile.mkdtemp(prefix="wb-pkg-smoke-")
    outp = os.path.join(tmp, "stdout.log")
    errp = os.path.join(tmp, "stderr.log")
    cmd = [str(py), "-X", "utf8", "-u", str(root / "backend" / "wb_proxy.py"),
           "--host", "127.0.0.1", "--port", str(port),
           "--accounts-dir", os.path.join(tmp, "accounts"),
           "--usage-dir", os.path.join(tmp, "usage"),
           "--gateway-engine", "python"]
    kwargs = {"cwd": str(root), "stdin": subprocess.DEVNULL}
    if os.name != "nt":
        kwargs["start_new_session"] = True
    with open(outp, "wb") as fo, open(errp, "wb") as fe:
        proc = subprocess.Popen(cmd, stdout=fo, stderr=fe, **kwargs)
        err = ""
        try:
            deadline = time.time() + 60
            ready = False
            last_detail = ""
            while time.time() < deadline:
                if proc.poll() is not None:
                    err = f"网关子进程提前退出 rc={proc.returncode}"
                    break
                try:
                    st, body = get(port, "/health")
                    if st == 200:
                        ready = True
                        break
                    last_detail = f"HTTP {st} {body[:120]!r}"
                except Exception as exc:
                    last_detail = f"{type(exc).__name__}: {exc}"
                time.sleep(0.5)
            if not ready and not err:
                err = f"60 秒内 /health 未就绪：{last_detail}"
            if not err:
                st, html = get(port, "/")
                text = html.decode("utf-8", "replace")
                if st != 200 or 'id="modNavGroup"' not in text or "/module-assets/user-ext.js" in text:
                    err = f"管理首页校验失败 st={st} modNav={'modNavGroup' in text}"
                st, uhtml = get(port, "/user")
                utext = uhtml.decode("utf-8", "replace")
                if st != 200 or "userLoginView" not in utext or "panelPwdInput" in utext:
                    err = f"/user 页面校验失败 st={st}"
                for asset in ("/module-assets/user-ext.js", "/module-assets/panel-ext.js"):
                    st, _ = get(port, asset)
                    if st != 200:
                        err = f"静态扩展资源失败 {asset} st={st}"
        finally:
            if proc.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
                else:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except Exception:
                        proc.kill()

    out_log = Path(outp).read_text(encoding="utf-8", errors="replace")
    err_log = Path(errp).read_text(encoding="utf-8", errors="replace")
    if err:
        print("=== STDOUT ===\n" + out_log[-2000:])
        print("=== STDERR ===\n" + err_log[-2000:])
        raise SystemExit(err)
    print(f"PACKAGE SMOKE PASS ({py.name} -> port {port}): /health, /, /user, module-assets all 200 OK")


if __name__ == "__main__":
    main()
