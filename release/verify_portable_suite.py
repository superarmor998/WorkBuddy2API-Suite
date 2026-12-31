#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""冒烟验证绿色便携包：用包内自带 Python 与 uTLS 桥真实启动并请求管理页与用户页。"""
import http.client
import json
import os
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
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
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
        cmd = [str(py), "-X", "utf8", "wb_proxy.py",
               "--host", "127.0.0.1", "--port", str(port),
               "--accounts-dir", str(Path(tmp) / "accounts"),
               "--usage-dir", str(Path(tmp) / "usage")]
        proc = subprocess.Popen(cmd, cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            deadline = time.time() + 60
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
                    break
                time.sleep(0.5)
            if not ready:
                out, err = proc.communicate(timeout=5)
                raise SystemExit("packaged gateway failed to start:\n" + out.decode("utf-8", "replace")[-2000:] + "\n" + err.decode("utf-8", "replace")[-2000:])
            st, b = http(port, "/")
            html = b.decode("utf-8", "replace")
            assert st == 200 and 'id="modNavGroup"' in html and "/module-assets/user-ext.js" not in html, "admin home integration check failed"
            st, u = http(port, "/user")
            assert st == 200 and b"userLoginView" in u and b"panelPwdInput" not in u, "/user page check failed"
            st, _ = http(port, "/module-assets/user-ext.js")
            assert st == 200, "user-ext.js missing in portable package"
            st, _ = http(port, "/module-assets/panel-ext.js")
            assert st == 200, "panel-ext.js missing in portable package"
            print("PACKAGED PORTABLE SMOKE PASS: /health, / (admin tabs), /user, module-assets all OK")
        finally:
            if proc.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
                else:
                    import signal
                    try:
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                    except Exception:
                        proc.kill()


if __name__ == "__main__":
    main()
