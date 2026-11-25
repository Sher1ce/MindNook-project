#!/usr/bin/env bash
set -euo pipefail

# MindNook 云端在线备份脚本（每日定时执行：SQLite 热备份 + 上传/工作区归档）
APP_DIR="${APP_DIR:-/opt/mindnook}"
DATA_DIR="${APP_DIR}/data"
BACKUP_ROOT="${APP_DIR}/backups"
STAMP="$(date +%Y%m%d_%H%M%S)"
TARGET_DIR="${BACKUP_ROOT}/${STAMP}"

mkdir -p "${TARGET_DIR}"

if [ -f "${DATA_DIR}/study.db" ]; then
  if command -v sqlite3 >/dev/null 2>&1; then
    sqlite3 "${DATA_DIR}/study.db" ".timeout 15000" ".backup '${TARGET_DIR}/study.db'"
  else
    docker compose -f "${APP_DIR}/docker-compose.yml" exec -T app \
      sqlite3 /app/data/study.db ".timeout 15000" ".backup '/app/data/.backup_tmp.db'"
    mv "${DATA_DIR}/.backup_tmp.db" "${TARGET_DIR}/study.db"
  fi
fi

TAR_DIRS=()
[ -d "${DATA_DIR}/uploads" ] && TAR_DIRS+=("uploads")
[ -d "${DATA_DIR}/workspace" ] && TAR_DIRS+=("workspace")
if [ "${#TAR_DIRS[@]}" -gt 0 ]; then
  tar -czf "${TARGET_DIR}/files.tar.gz" -C "${DATA_DIR}" "${TAR_DIRS[@]}"
fi

[ -f "${APP_DIR}/.env" ] && cp "${APP_DIR}/.env" "${TARGET_DIR}/env.bak" && chmod 600 "${TARGET_DIR}/env.bak"
[ -f "${DATA_DIR}/.auth_secret" ] && cp "${DATA_DIR}/.auth_secret" "${TARGET_DIR}/.auth_secret" && chmod 600 "${TARGET_DIR}/.auth_secret"

# 仅保留最近 14 天备份
find "${BACKUP_ROOT}" -mindepth 1 -maxdepth 1 -type d -mtime +14 -exec rm -rf {} +

echo "MindNook backup completed: ${TARGET_DIR}"
