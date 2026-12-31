#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成开箱即用的 Docker 部署压缩包（解压后 docker compose up -d --build 即可）。"""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def wanted(rel: Path) -> bool:
    parts = rel.parts
    if any(p in ("__pycache__", ".git", ".pytest_cache", "tests", "portal-data", "accounts", "usage") for p in parts):
        return False
    if rel.name in (".env", ".env.local") or rel.suffix in (".pyc", ".pyo", ".log", ".db"):
        return False
    if parts[0] == "modules":
        return True
    if parts[0] in ("backend", "frontend", "gateway"):
        return True
    if parts[0] == "tools" and "wb-tls-bridge" in parts:
        return True
    if len(parts) == 1 and rel.name in (
        "Dockerfile", "docker-compose.yml", "docker-entrypoint.sh", ".dockerignore",
        ".env.example", "README.md", "README_EN.md", "LICENSE", "UPSTREAM_BASE.md",
        "start-wb-proxy.sh", "start-wb-proxy.bat",
    ):
        return True
    return False


def main():
    tag = sys.argv[1]
    out = Path(sys.argv[2])
    out.parent.mkdir(parents=True, exist_ok=True)
    base_dir = f"WorkBuddy2API-Suite-{tag}"
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(ROOT.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(ROOT)
            if wanted(rel):
                z.write(p, f"{base_dir}/{rel.as_posix()}")
                count += 1
    print(f"docker zip: {out} ({count} files, {out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
