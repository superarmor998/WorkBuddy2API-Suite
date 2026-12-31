#!/bin/sh
# WorkBuddy2API-Suite 本地直跑（无需 Docker）
# 用法：./start-suite.sh [--config suite.json] [--data-dir ./runtime]
cd "$(dirname "$0")" || exit 1
exec python3 -X utf8 -m suite.entrypoint "$@"
