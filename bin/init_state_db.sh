#!/usr/bin/env bash
# init_state_db.sh — 统一状态库 (PostgreSQL) 一次性初始化
# 用法: bin/init_state_db.sh [dbname]
# 流程: 起 PG 服务 → createdb → state_index rebuild (建表+实体扫描) → registry-sync (注册声明导入)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"
DB="${1:-aqh_state}"

PG_PREFIX=""
for v in postgresql@17 postgresql@16 postgresql; do
  if [ -d "/opt/homebrew/opt/$v" ]; then PG_PREFIX="/opt/homebrew/opt/$v"; break; fi
done
[ -n "$PG_PREFIX" ] || { echo "✗ 未找到 PostgreSQL (brew install postgresql@17)"; exit 1; }
export PATH="$PG_PREFIX/bin:$PATH"

echo "── 启动 PostgreSQL 服务 ($PG_PREFIX)"
brew services start "$(basename "$PG_PREFIX")" >/dev/null 2>&1 || true
for i in $(seq 1 30); do
  pg_isready -q && break
  sleep 1
done
pg_isready -q || { echo "✗ PG 未就绪"; exit 1; }
echo "  ✓ PG 就绪"

if ! psql -lqt | cut -d'|' -f1 | grep -qw "$DB"; then
  createdb "$DB"
  echo "  ✓ createdb $DB"
else
  echo "  → 库 $DB 已存在"
fi

echo "── state_index rebuild (建表 + 四类快照全量扫描 + registry-sync)"
.venv/bin/python -m quant_core.state_index rebuild

echo "── summary"
.venv/bin/python -m quant_core.state_index summary

echo "✅ 统一状态库初始化完成 (settings state_db.url → postgresql+psycopg://localhost/$DB)"
echo "   旧 .data/state_index.sqlite 可归档删除 (状态库可随时从文件系统重建)"
