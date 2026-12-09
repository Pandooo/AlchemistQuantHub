#!/usr/bin/env bash
# init_state_db.sh — 统一状态库 (PostgreSQL) 一次性初始化 (兼容 macOS Homebrew 与 Linux)
# 用法: bin/init_state_db.sh [dbname]
# 流程: 确认/启动 PG 服务 → createdb → state_index rebuild (建表 + 实体扫描)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"
DB="${1:-aqh_state}"

PG_PREFIX=""
if ! command -v pg_isready >/dev/null 2>&1; then
  for base in /opt/homebrew/opt /usr/local/opt; do
    for v in postgresql@17 postgresql@16 postgresql; do
      if [ -d "$base/$v/bin" ]; then
        PG_PREFIX="$base/$v"
        export PATH="$PG_PREFIX/bin:$PATH"
        break 2
      fi
    done
  done
fi
command -v pg_isready >/dev/null 2>&1 || { echo "✗ 未找到 PostgreSQL (macOS: brew install postgresql@17; Linux: apt/yum install postgresql)" >&2; exit 1; }

if ! pg_isready -q; then
  if [ -n "$PG_PREFIX" ] && command -v brew >/dev/null 2>&1; then
    echo "── 启动 PostgreSQL 服务 ($PG_PREFIX)"
    brew services start "$(basename "$PG_PREFIX")" >/dev/null 2>&1 || true
  elif command -v systemctl >/dev/null 2>&1; then
    echo "── 启动 PostgreSQL 服务 (systemd)"
    systemctl start postgresql >/dev/null 2>&1 || true
  fi
  for _ in $(seq 1 30); do
    pg_isready -q && break
    sleep 1
  done
fi
pg_isready -q || { echo "✗ PG 未就绪，请先手工启动 PostgreSQL 服务" >&2; exit 1; }
echo "  ✓ PG 就绪"

if ! psql -lqt | cut -d'|' -f1 | grep -qw "$DB"; then
  createdb "$DB"
  echo "  ✓ createdb $DB"
else
  echo "  → 库 $DB 已存在"
fi

echo "── state_index rebuild (建表 + 实体快照全量扫描)"
.venv/bin/python -m quant_core.state_index rebuild

echo "── summary"
.venv/bin/python -m quant_core.state_index summary

echo "✅ 统一状态库初始化完成 (settings state_db.url → postgresql+psycopg://localhost/$DB)"
echo "   如需导入历史注册声明，请运行: .venv/bin/python -m quant_core.state_index registry-import {raw|matrix} <yaml>"
