#!/usr/bin/env python3
"""WorkBuddy2API-Suite 唯一启动入口（单进程：网关 + 门户 + 统一 Web 入口）。

用法：
  python run.py                       # 启动（默认 http://0.0.0.0:8090）
  python run.py --config suite.json   # 指定配置文件
  python run.py --port 18090          # 指定唯一监听端口
  python run.py --check               # 只检查配置与目录
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
