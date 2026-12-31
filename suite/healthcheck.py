"""容器 HEALTHCHECK：在唯一端口上探测门户 /api/health 与内嵌网关 /health。"""

from __future__ import annotations

import os
import sys
import urllib.request

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _ok(url: str) -> bool:
    try:
        with _OPENER.open(url, timeout=3) as resp:
            return int(getattr(resp, "status", 200)) == 200
    except Exception:
        return False


def main() -> int:
    port = int(os.environ.get("SUITE_PORT") or os.environ.get("SUITE_PORTAL_PORT") or "8090")
    portal_ok = _ok("http://127.0.0.1:%d/api/health" % port)
    gw_ok = _ok("http://127.0.0.1:%d/health" % port)
    if not (portal_ok and gw_ok):
        print("unhealthy portal=%s gateway=%s" % (portal_ok, gw_ok))
        return 1
    print("healthy")
    return 0


if __name__ == "__main__":
    sys.exit(main())
