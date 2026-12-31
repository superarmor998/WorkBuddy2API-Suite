#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只读巡检上游最新 Release tag 并与 UPSTREAM_BASE.md 记录的基线 commit 对照（不修改任何文件）。"""
import json
import os
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    base_doc = (ROOT / "UPSTREAM_BASE.md").read_text(encoding="utf-8")
    m = re.search(r"`([0-9a-f]{40})`", base_doc)
    base_commit = m.group(1) if m else ""
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        "https://api.github.com/repos/niyouqianma/workbuddy2api-hub/releases/latest",
        headers={"User-Agent": "wb-suite-maintenance"})
    latest_tag = "unknown"
    try:
        with op.open(req, timeout=20) as r:
            latest_tag = json.loads(r.read().decode("utf-8")).get("tag_name") or "unknown"
    except Exception as exc:
        latest_tag = "查询失败(%s)" % type(exc).__name__
    msg = (
        "## 定时维护巡检报告\n\n"
        "- 记录的上游基线 commit：`%s`\n"
        "- 上游最新 Release tag：`%s`（仓库 `niyouqianma/workbuddy2api-hub`）\n"
        "- 说明：仅做只读提示，由团队按 docs/UPSTREAM_SYNC.md 评估后手动跟进上游，本任务不自动覆盖代码。\n"
        % (base_commit, latest_tag)
    )
    print(msg)
    sp = os.environ.get("GITHUB_STEP_SUMMARY")
    if sp:
        with open(sp, "a", encoding="utf-8") as fh:
            fh.write(msg + "\n")


if __name__ == "__main__":
    main()
