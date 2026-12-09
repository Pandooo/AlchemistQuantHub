#!/usr/bin/env bash
# backup_state_db.sh — 统一状态库 (PG) 每日备份: pg_dump (原子写) + registry-export 快照
# 注册文件退役后 PG 是 raw_registry/matrix_contract 唯一事实源, 本脚本是灾备兜底。
# 建议 cron: 0 23 * * * <AQH_ROOT>/bin/backup_state_db.sh
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"
DB="${1:-aqh_state}"
OUT="$ROOT/.data/_registry"
mkdir -p "$OUT"

if ! command -v pg_dump >/dev/null 2>&1; then
  for base in /opt/homebrew/opt /usr/local/opt; do
    for v in postgresql@17 postgresql@16 postgresql; do
      if [ -x "$base/$v/bin/pg_dump" ]; then
        export PATH="$base/$v/bin:$PATH"
        break 2
      fi
    done
  done
fi
command -v pg_dump >/dev/null 2>&1 || { echo "✗ 未找到 pg_dump，请确认 PostgreSQL 客户端已安装" >&2; exit 1; }

STAMP="$(date +%Y%m%d)"
TARGET="$OUT/aqh_state_${STAMP}.sql.gz"
TMP="${TARGET}.tmp.$$"
trap 'rm -f "$TMP"' EXIT

pg_dump "$DB" | gzip > "$TMP"
mv -f "$TMP" "$TARGET"
ls -t "$OUT"/aqh_state_*.sql.gz | tail -n +8 | xargs rm -f 2>/dev/null || true  # 保留 7 天

# 分发/审计快照 (研究员 aqh data pull --registry 的同步源) — 与 pg_dump 同收 _registry/
.venv/bin/python -m quant_core.state_index registry-export --out .data/_registry/export

echo "✅ 状态库备份: $TARGET + .data/_registry/export/ 快照"
