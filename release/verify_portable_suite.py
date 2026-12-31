#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""冒烟验证绿色便携包：用包内自带 Python 与 uTLS 桥真实启动并请求管理页与用户页。"""
import http.client
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def pick_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def http(port, path):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("GET", path)
    r = c.getresponse()
    b = r.read()
    c.close()
    return r.status, b


def main():
    root = Path(sys.argv[1]).resolve()
    py = root / "python" / "python.exe"
    if not py.is_file():
        py = Path(sys.executable)
    port = pick_port()
    with tempfile.TemporaryDirectory() as tmp:
        outp = os.path.join(tmp, "stdout.log")
        errp = os.path.join(tmp, "stderr.log")
        cmd = [str(py), "-X", "utf8", "-u", "wb_proxy.py",
               "--host", "127.0.0.1", "--port", str(port),
               "--gateway-engine", "python",
               "--accounts-dir", str(Path(tmp) / "accounts"),
               "--usage-dir", str(Path(tmp) / "usage")]
        fo = open(outp, "wb")
        fe = open(errp, "wb")
        proc = subprocess.Popen(cmd, cwd=str(root), stdout=fo, stderr=fe, stdin=subprocess.DEVNULL)
        error = None
        try:
            deadline = time.time() + 75
            ready = False
            while time.time() < deadline:
                try:
                    st, _ = http(port, "/health")
                    if st == 200:
                        ready = True
                        break
                except Exception:
                    pass
                if proc.poll() is not None:
                    error = "packaged wb_proxy.py exited early rc=%s" % proc.returncode
                    break
                time.sleep(0.5)
            if not ready and error is None:
                error = "packaged gateway not ready after 75s on port %d" % port
            if error is None:
                st, b = http(port, "/")
                html = b.decode("utf-8", "replace")
                if not (st == 200 and 'id="modNavGroup"' in html and "/module-assets/user-ext.js" not in html):
                    error = f"admin home check failed st={st} hasModNav={'modNavGroup' in html}"
                st, u = http(port, "/user")
                if not (st == 200 and b"userLoginView" in u and b"panelPwdInput" not in u):
                    error = f"/user page check failed st={st}"
                st, _ = http(port, "/module-assets/user-ext.js")
                if st != 200:
                    error = f"user-ext.js missing st={st}"
                st, _ = http(port, "/module-assets/panel-ext.js")
                if st != 200:
                    error = f"panel-ext.js missing st={st}"
        finally:
            if proc.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
                else:
                    try:
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                    except Exception:
                        proc.kill()
            fo.close()
            fe.close()
        out_txt = Path(outp).read_text(encoding="utf-8", errors="replace")
        err_txt = Path(errp).read_text(encoding="utf-8", errors="replace")
        if error:
            print("OUT LOG:\n" + out_txt[-3000:])
            print("ERR LOG:\n" + err_txt[-3000:])
            raise SystemExit(error)
        print("PACKAGED PORTABLE SMOKE PASS: /health, / (admin tabs), /user, module-assets all OK on port", port)


if __name__ == "__main__":
    main()
