#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打包完整性自检：确保便携清单与 Docker 部署包都包含完整的模块文件，不漏打。"""
import tempfile
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import release_tools  # noqa: E402

REQUIRED_PORTABLE = [
    "modules/bridge.py",
    "modules/static/panel-ext.js",
    "modules/static/panel-ext.css",
    "modules/static/user-ext.js",
    "modules/static/user.html",
    "modules/wbportal/scheduler.py",
    "modules/wbportal/service.py",
    "modules/wbportal/api.py",
    "dashboard.html",
]


def main():
    manifest = release_tools.read_manifest()
    missing_disk = [n for n in manifest if not Path(release_tools.source_path(str(ROOT), n)).is_file()]
    if missing_disk:
        raise SystemExit("portable.txt 引用了不存在的文件：%s" % ", ".join(missing_disk[:10]))
    not_listed = [n for n in REQUIRED_PORTABLE if n not in manifest]
    if not_listed:
        raise SystemExit("核心模块文件未登记进 release/portable.txt：%s" % ", ".join(not_listed))

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "docker-test.zip"
        import subprocess
        subprocess.run([sys.executable, str(HERE / "build_docker_zip.py"), "ci-check", str(out)], check=True)
        with zipfile.ZipFile(out) as z:
            names = set(z.namelist())
        suffix_needed = [
            "/docker-compose.yml",
            "/Dockerfile",
            "/modules/bridge.py",
            "/modules/wbportal/scheduler.py",
            "/modules/static/user.html",
            "/frontend/dashboard.html",
        ]
        for suf in suffix_needed:
            if not any(n.endswith(suf) for n in names):
                raise SystemExit("Docker 部署 zip 缺少文件：*" + suf)
    print("PACKAGING MANIFEST CHECK PASS: portable.txt (%d files) & docker zip complete" % len(manifest))


if __name__ == "__main__":
    main()
