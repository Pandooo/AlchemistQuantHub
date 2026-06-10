#!/usr/bin/env bash
# backup_state_db.sh — 统一状态库 (PG) 每日备份: pg_dump + registry-export 快照
# 注册文件退役后 PG 是 raw_registry/matrix_contract 唯一事实源, 本脚本是灾备兜底。
# 建议 cron: 0 23 * * * /path/to/bin/backup_state_db.sh
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"
DB="${1:-aqh_state}"
OUT="$ROOT/.data/_registry"
mkdir -p "$OUT"

for v in postgresql@17 postgresql@16 postgresql; do
  [ -d "/opt/homebrew/opt/$v" ] && export PATH="/opt/homebrew/opt/$v/bin:$PATH" && break
done

pg_dump "$DB" | gzip > "$OUT/aqh_state_$(date +%Y%m%d).sql.gz"
ls -t "$OUT"/aqh_state_*.sql.gz | tail -n +8 | xargs rm -f 2>/dev/null || true  # 保留 7 天

# 分发/审计快照 (研究员 aqh data pull --registry 的同步源) — 与 pg_dump 同收 _registry/
.venv/bin/python -m quant_core.state_index registry-export --out .data/_registry/export

echo "✅ 状态库备份: $OUT/aqh_state_$(date +%Y%m%d).sql.gz + .data/_registry/export/ 快照"
