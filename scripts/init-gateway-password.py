#!/usr/bin/env python3
"""为一体化/双容器部署预写网关面板口令（调用网关官方 wb_settings.set_panel_password）。

用法：
  python scripts/init-gateway-password.py --accounts-dir ./runtime/gateway/accounts --password '<强密码>'
  SUITE_PANEL_PASSWORD='<强密码>' python scripts/init-gateway-password.py --accounts-dir ./runtime/gateway/accounts
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="初始化网关面板口令哈希")
    parser.add_argument("--accounts-dir", required=True, help="网关 accounts 目录")
    parser.add_argument("--password", default=os.environ.get("SUITE_PANEL_PASSWORD") or "",
                        help="面板口令（也可用环境变量 SUITE_PANEL_PASSWORD）")
    args = parser.parse_args(argv)

    if not args.password or len(args.password) < 8:
        print("口令长度至少 8 位", file=sys.stderr)
        return 2

    accounts = Path(args.accounts_dir).expanduser().resolve()
    accounts.mkdir(parents=True, exist_ok=True)

    import wb_settings  # noqa: E402
    wb_settings.set_panel_password(str(accounts), args.password)
    ok = wb_settings.verify_panel_password(str(accounts), args.password)
    print("OK" if ok else "FAILED", str(accounts / "settings.json"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
