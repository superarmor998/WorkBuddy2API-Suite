"""容器 HEALTHCHECK：同时探测网关与门户两个进程的真实 HTTP 健康端点。"""

from __future__ import annotations

import os
import sys
import urllib.error
import urllib.request

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _ok(url: str, allow_degraded: bool = False) -> bool:
    try:
        with _OPENER.open(url, timeout=3) as resp:
            return int(getattr(resp, "status", 200)) == 200
    except urllib.error.HTTPError as exc:
        return allow_degraded and int(exc.code or 0) == 503
    except Exception:
        return False


def main() -> int:
    gw_port = int(os.environ.get("SUITE_GATEWAY_PORT") or "8788")
    portal_port = int(os.environ.get("SUITE_PORTAL_PORT") or "8090")
    checks = (
        ("gateway", "http://127.0.0.1:%d/health" % gw_port),
        ("portal", "http://127.0.0.1:%d/api/health" % portal_port),
    )
    failed = []
    for name, url in checks:
        if not _ok(url, allow_degraded=(name == "gateway")):
            failed.append(name)
    if failed:
        print("unhealthy: " + ", ".join(failed))
        return 1
    print("healthy")
    return 0


if __name__ == "__main__":
    sys.exit(main())
