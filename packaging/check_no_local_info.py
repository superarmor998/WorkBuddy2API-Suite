#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CI guard: reject tracked text files containing personal LAN IPs, env passwords, QQ IDs, or GitHub PATs."""
import re
import subprocess
import sys
from pathlib import Path

SELF = "packaging/check_no_local_info.py"
FORBIDDEN = [
    (re.compile(r"ghp_[A-Za-z0-9]{20,}"), "GitHub token"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), "GitHub fine-grained PAT"),
    (re.compile("192" + chr(46) + "168" + chr(46) + "11" + chr(46) + r"(?:220|222)\b"), "private LAN IP"),
    (re.compile("278" + "292" + "1971"), "personal QQ ID"),
    (re.compile("PanelBase#220" + "Test|Kq9#mZ2" + "x"), "hardcoded environment password"),
]


def main():
    root = Path(__file__).resolve().parents[1]
    files = subprocess.check_output(["git", "-C", str(root), "ls-files"], text=True, encoding="utf-8").splitlines()
    hits = []
    for rel in files:
        if rel == SELF:
            continue
        p = root / rel
        if not p.is_file() or p.suffix.lower() in (".png", ".jpg", ".jpeg", ".ico", ".exe", ".dll", ".zip", ".woff2", ".ttf"):
            continue
        raw = p.read_bytes()
        if b"\x00" in raw[:4096]:
            continue
        txt = raw.decode("utf-8", "replace")
        for pat, label in FORBIDDEN:
            if pat.search(txt):
                hits.append(f"{rel}: {label}")
    if hits:
        print("Forbidden local info/secrets found:\n" + "\n".join(hits))
        sys.exit(1)
    print(f"NO-LOCAL-INFO CHECK PASS ({len(files)} tracked files scanned)")


if __name__ == "__main__":
    main()
