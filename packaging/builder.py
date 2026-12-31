#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本项目自研发布包打包器（不依赖上游 release/release_tools.py）。

直接按运行时真实目录结构扫描文件（backend/ frontend/ modules/），
因此新增模块文件会自动进入安装包，不存在静态清单漏登风险。

子命令：
  windows   生成 Windows x64 自包含绿色包（自带精简 Python + 自研 exe 启动器 + 二进制）
  portable  生成跨平台便携包（仓库式代码布局 + 5 平台预编译桥/网关二进制 + Docker 文件）
  docker    生成精简 Docker 一键部署包
"""
import argparse
import hashlib
import json
import os
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 固定打包时间戳保证同代码重复打包字节级可复现（可用 SOURCE_DATE_EPOCH 覆盖）
EPOCH = int(os.environ.get("SOURCE_DATE_EPOCH") or "1767225600")
ZIP_DATE = time.gmtime(EPOCH)[:6]


def _skip(rel: Path) -> bool:
    parts = rel.parts
    if any(p in ("__pycache__", ".git", ".pytest_cache", "portal-data", "accounts", "usage") for p in parts):
        return True
    if rel.name in (".env", ".env.local") or rel.suffix in (".pyc", ".pyo", ".log", ".db"):
        return True
    return False


def collect_code(root: Path, include_docker: bool = True, include_readme: bool = True):
    """返回 [(zip内相对路径, 本地绝对路径)]，统一正斜杠路径。"""
    out = {}
    for p in sorted((root / "backend").glob("*.py")):
        out[f"backend/{p.name}"] = p
    for sub in ("frontend", "modules"):
        for p in sorted((root / sub).rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(root)
            if _skip(rel):
                continue
            if sub == "modules" and rel.parts[1] == "tests":
                continue
            out[rel.as_posix()] = p
    if include_docker:
        for name in ("Dockerfile", "docker-compose.yml", "docker-entrypoint.sh", ".dockerignore", ".env.example"):
            f = root / name
            if f.is_file():
                out[name] = f
    if include_readme:
        for name in ("README.md", "README_EN.md", "LICENSE", "UPSTREAM_BASE.md"):
            f = root / name
            if f.is_file():
                out[name] = f
        doc = root / "docs" / "SCHEDULER.md"
        if doc.is_file():
            out["docs/SCHEDULER.md"] = doc
    return sorted(out.items(), key=lambda kv: kv[0])


def collect_bins(bins_dir: Path):
    out = []
    if not bins_dir or not bins_dir.is_dir():
        return out
    for p in sorted(bins_dir.iterdir()):
        if p.is_file() and (p.name.startswith("wb-tls-bridge-") or p.name.startswith("wb-gateway-")):
            out.append((f"bin/{p.name}", p))
    return out


def _writestr(z: zipfile.ZipFile, arcname: str, data: bytes, exec_bit=False):
    zi = zipfile.ZipInfo(arcname, date_time=ZIP_DATE)
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = ((0o755 if exec_bit else 0o644) << 16)
    z.writestr(zi, data)


def _write_file(z: zipfile.ZipFile, arc: str, path: Path):
    exec_bit = arc.endswith(".sh") or arc.startswith("bin/")
    zi = zipfile.ZipInfo(arc, date_time=ZIP_DATE)
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = ((0o755 if exec_bit else 0o644) << 16)
    z.writestr(zi, path.read_bytes())


BAT_LAUNCHER = r"""@echo off
setlocal
cd /d "%~dp0"
if "%WB_PORT%"=="" set WB_PORT=8788
set PY=%CD%\python\python.exe
if not exist "%PY%" set PY=python
echo 正在启动 WorkBuddy2API-Suite ...
start "" "http://127.0.0.1:%WB_PORT%/"
"%PY%" -X utf8 -u backend\wb_proxy.py --host 127.0.0.1 --port %WB_PORT% --accounts-dir "%CD%\data\accounts" --usage-dir "%CD%\data\usage" --gateway-engine python
"""

SH_LAUNCHER = """#!/usr/bin/env sh
set -eu
HERE="$(CDPATH= cd -- "$(dirname "$0")" && pwd)"
cd "$HERE"
PORT="${WB_PORT:-8788}"
PY="python3"
if [ -x "$HERE/python/python.exe" ]; then PY="$HERE/python/python.exe"; fi
if [ -x "$HERE/python/bin/python3" ]; then PY="$HERE/python/bin/python3"; fi
echo "启动 WorkBuddy2API-Suite: http://127.0.0.1:${PORT}/ (用户端 /user)"
exec "$PY" -X utf8 -u backend/wb_proxy.py --host "${HOST:-0.0.0.0}" --port "$PORT" \
  --accounts-dir "$HERE/data/accounts" --usage-dir "$HERE/data/usage" --gateway-engine python
"""


def manifest_bytes(tag, project_ver, files):
    m = {
        "product": "WorkBuddy2API-Suite",
        "version": project_ver,
        "tag": tag,
        "upstream_base": "niyouqianma/workbuddy2api-hub v2.9.7",
        "upstream_author": "ardeyouxipianyi",
        "developer": "superarmor998",
        "built_at_epoch": EPOCH,
        "packaged_by": "packaging/builder.py (self-developed)",
        "files": sorted(files),
    }
    return json.dumps(m, ensure_ascii=False, indent=2).encode("utf-8")


def cmd_windows(args):
    project_ver = args.tag.lstrip("v")
    runtime_dir = Path(args.runtime_dir)
    pyexe = runtime_dir / "python.exe"
    if not pyexe.is_file():
        raise SystemExit(f"运行时目录缺少 python.exe：{runtime_dir}")
    code_files = collect_code(ROOT, include_docker=False, include_readme=True)
    bin_files = collect_bins(Path(args.bins) if args.bins else None)
    # Windows 包只需要放 windows 桥与网关（避免把 linux/mac 二进制塞给用户）；同时保留全平台不碍事？只放 win 减小体积。
    bin_files = [(k, v) for k, v in bin_files if "windows-amd64" in k]

    names = [k for k, _ in code_files] + [k for k, _ in bin_files] + [f"python/{n}" for n in []]
    names += ["WorkBuddy2API-Suite.exe", "start-suite.bat", "start-suite.sh", "suite-release.json", "使用说明.txt"]
    for p in runtime_dir.rglob("*"):
        if p.is_file():
            names.append("python/" + p.relative_to(runtime_dir).as_posix())

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for rel, p in code_files:
            _write_file(z, rel, p)
        for rel, p in bin_files:
            _write_file(z, rel, p)
        for p in sorted(runtime_dir.rglob("*")):
            if p.is_file():
                rel = p.relative_to(runtime_dir).as_posix()
                zi = zipfile.ZipInfo(f"python/{rel}", date_time=ZIP_DATE)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = (0o755 << 16) if p.suffix.lower() == ".exe" else (0o644 << 16)
                z.writestr(zi, p.read_bytes())
        _write_file(z, "WorkBuddy2API-Suite.exe", Path(args.launcher))
        _writestr(z, "start-suite.bat", BAT_LAUNCHER.encode("utf-8"))
        _writestr(z, "start-suite.sh", SH_LAUNCHER.encode("utf-8"), exec_bit=True)
        _writestr(z, "suite-release.json", manifest_bytes(args.tag, project_ver, names))
        guide = (
            f"WorkBuddy2API-Suite {args.tag} Windows x64 自包含绿色版\r\n\r\n"
            "1. 解压到任意非中文/无特殊权限目录（例如 D:\\WB-Suite）。\r\n"
            "2. 双击 WorkBuddy2API-Suite.exe 自动拉起服务并打开浏览器；也可双击 start-suite.bat。\r\n"
            "3. 管理员控制台：http://127.0.0.1:8788/ （初始面板密码 admin，登录后请在设置中修改）\r\n"
            "4. 用户自助门户：http://127.0.0.1:8788/user （邮箱注册/登录，自助开通 sk-wb- Key）\r\n"
            "5. 运行数据目录：data/（基座账号与用量）、portal-data/（模块数据库）。\r\n"
            "6. 如需指定端口：先设置环境变量 WB_PORT=8788 再运行 start-suite.bat。\r\n"
        )
        _writestr(z, "使用说明.txt", guide.encode("utf-8"))
    print(f"[builder] windows zip -> {out} ({out.stat().st_size} bytes)")


def cmd_portable(args):
    project_ver = args.tag.lstrip("v")
    code_files = collect_code(ROOT, include_docker=True, include_readme=True)
    bin_files = collect_bins(Path(args.bins) if args.bins else None)
    base = f"WorkBuddy2API-Suite"
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    names = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for rel, p in code_files + bin_files:
            _write_file(z, f"{base}/{rel}", p)
            names.append(rel)
        _writestr(z, f"{base}/start-suite.bat", BAT_LAUNCHER.encode("utf-8"))
        _writestr(z, f"{base}/start-suite.sh", SH_LAUNCHER.encode("utf-8"), exec_bit=True)
        _writestr(z, f"{base}/suite-release.json", manifest_bytes(args.tag, project_ver, names))
    print(f"[builder] portable zip -> {out} ({out.stat().st_size} bytes)")


def cmd_docker(args):
    project_ver = args.tag.lstrip("v")
    code_files = collect_code(ROOT, include_docker=True, include_readme=True)
    base = f"WorkBuddy2API-Suite-{args.tag}"
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for rel, p in code_files:
            _write_file(z, f"{base}/{rel}", p)
    print(f"[builder] docker zip -> {out} ({out.stat().st_size} bytes)")


def main():
    ap = argparse.ArgumentParser(description="WorkBuddy2API-Suite 自研打包器")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("windows")
    p1.add_argument("--tag", required=True)
    p1.add_argument("--runtime-dir", required=True)
    p1.add_argument("--bins", required=True)
    p1.add_argument("--launcher", required=True)
    p1.add_argument("--out", required=True)
    p2 = sub.add_parser("portable")
    p2.add_argument("--tag", required=True)
    p2.add_argument("--bins", required=True)
    p2.add_argument("--out", required=True)
    p3 = sub.add_parser("docker")
    p3.add_argument("--tag", required=True)
    p3.add_argument("--out", required=True)
    args = ap.parse_args()
    {"windows": cmd_windows, "portable": cmd_portable, "docker": cmd_docker}[args.cmd](args)


if __name__ == "__main__":
    main()
