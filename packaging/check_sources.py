#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自研打包源完整性自检：不依赖上游 portable.txt，直接验证代码收集结果和 Docker zip 内容。"""
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import builder  # noqa: E402


def main():
    pairs = builder.collect_code(builder.ROOT, include_docker=True)
    paths = {rel for rel, _ in pairs}
    required = [
        "backend/wb_proxy.py",
        "backend/wb_scheduler.py",
        "frontend/dashboard.html",
        "modules/bridge.py",
        "modules/wbportal/scheduler.py",
        "modules/wbportal/service.py",
        "modules/static/panel-ext.js",
        "modules/static/user-ext.js",
        "modules/static/user.html",
        "Dockerfile",
        "docker-compose.yml",
    ]
    missing = [r for r in required if r not in paths]
    if missing:
        raise SystemExit("代码收集遗漏核心文件：%s" % ", ".join(missing))
    # 确保 frontend/dashboard.html 没把用户端脚本混回去
    dash = (builder.ROOT / "frontend" / "dashboard.html").read_text(encoding="utf-8")
    assert "modNavGroup" in dash and "user-ext.js" not in dash, "dashboard.html 集成/隔离规则被破坏"

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "docker.zip"
        builder.cmd_docker(type("A", (), {"tag": "ci-test", "out": str(out)})())
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
        for suf in ("/Dockerfile", "/docker-compose.yml", "/modules/wbportal/scheduler.py", "/modules/static/user.html"):
            if not any(n.endswith(suf) for n in names):
                raise SystemExit(f"Docker zip 缺少文件：*{suf}")
    print(f"SELF-PACKAGE SOURCE CHECK PASS: {len(paths)} code files collected, docker zip complete")


if __name__ == "__main__":
    main()
