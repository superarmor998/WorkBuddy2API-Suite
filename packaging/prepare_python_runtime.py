#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本项目自研的 Python 运行时准备脚本：从 python-build-standalone 下载固定版本并校验裁剪。"""
import argparse
import hashlib
import os
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path

# 固定版本输入（astral-sh/python-build-standalone 官方发布资产），带强校验 SHA-256
RUNTIME_RELEASE = "20261003"
RUNTIME_ASSET = "cpython-3.12.15+20261003-x86_64-pc-windows-msvc-install_only.tar.gz"
RUNTIME_URL = f"https://github.com/astral-sh/python-build-standalone/releases/download/{RUNTIME_RELEASE}/{RUNTIME_ASSET}"
RUNTIME_SHA256 = "4b6f0beebbb695a0f3ea237b8c3eaa5bd424f47a7bc25b2fbe3a43390c770f08"

DROP_TOP = ("Scripts", "include", "libs", "tcl")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def trim_tree(py_dir: Path):
    for name in DROP_TOP:
        target = py_dir / name
        if target.exists():
            shutil.rmtree(target)
    for name in ("multiprocessing", "test", "idlelib"):
        target = py_dir / "Lib" / name
        if target.exists():
            shutil.rmtree(target)
    # 清掉 pyc 减小体积（运行时启动会重新生成到内存或写 pycache）
    for pyc in list(py_dir.rglob("*.pyc")):
        pyc.unlink(missing_ok=True)
    for cache in sorted([p for p in py_dir.rglob("__pycache__") if p.is_dir()], reverse=True):
        shutil.rmtree(cache, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description="自研 CPython 便携运行时裁剪器")
    ap.add_argument("--tarball", help="已下载的本地 tar.gz（不传则自动下载）")
    ap.add_argument("--dest", required=True)
    args = ap.parse_args()

    dest = Path(args.dest).resolve()
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        tb = Path(args.tarball) if args.tarball else Path(tmp) / RUNTIME_ASSET
        if not args.tarball:
            print(f"下载运行时：{RUNTIME_URL}")
            req = urllib.request.Request(RUNTIME_URL, headers={"User-Agent": "wb-suite-runtime"})
            with urllib.request.urlopen(req, timeout=180) as r, tb.open("wb") as out:
                shutil.copyfileobj(r, out)
        got = sha256_file(tb)
        if got != RUNTIME_SHA256:
            raise SystemExit(f"运行时 SHA256 校验失败：期望 {RUNTIME_SHA256}，实际 {got}")
        print(f"SHA256 校验通过：{got}")

        raw = Path(tmp) / "raw"
        raw.mkdir()
        with tarfile.open(tb, "r:gz") as tf:
            tf.extractall(raw, filter="data")
        candidates = [p for p in raw.rglob("python.exe") if p.parent.name == "python"]
        if not candidates:
            raise SystemExit("压缩包内未找到 python/python.exe 目录")
        src_root = candidates[0].parent
        shutil.copytree(src_root, dest)
        trim_tree(dest)

    exe = dest / "python.exe"
    r = subprocess.run([str(exe), "-c", "import ssl, sqlite3, ctypes, json, hashlib, http.server, zipfile; print('runtime stdlib ok')"],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise SystemExit(f"裁剪后的运行时自测失败：{r.stdout}\n{r.stderr}")
    size_mb = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) / 1024 / 1024
    print(f"运行时就绪：{dest}（{size_mb:.1f} MB），标准库自测通过：{r.stdout.strip()}")


if __name__ == "__main__":
    main()
