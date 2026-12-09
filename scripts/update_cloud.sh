#!/usr/bin/env bash
set -euo pipefail

cd /opt/mindnook
tar -xzf MindNook-cloud-src.tar.gz --overwrite
if [ "${1:-}" = "--no-cache" ]; then
  docker compose build --no-cache
  docker compose up -d
else
  docker compose up -d --build
fi
docker compose ps

printf 'CST (UTC+08:00) %s\n' "$(TZ=Asia/Shanghai date '+%Y-%m-%d %H:%M:%S %z')"
printf 'UTC %s\n' "$(date -u '+%Y-%m-%d %H:%M:%S %z')"
