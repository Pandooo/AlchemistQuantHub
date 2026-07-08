#!/usr/bin/env bash
# AQH 标准因子每日维护链 (deterministic cron 入口, 无需 LLM)
#
# 前置: raw 已由各源 skill/人工按自身节奏更新 (本脚本不拉 raw, 边界同
#       agent/plugins/common/auto-data/commands/data.md §血缘更新流程)。
#       例外: [0] remote seed 刷新属于外部交付消化 (五家券商 score 池),
#       涉及远端库增量拉取 — 每因子 300s 超时兜底, 单点不拖死整链。
# 链路: [0] remote seed 增量刷新 (REMOTE_* 外部交付消化)
#       → [1] matrix 巡检+重建 (仅 auto_ready 契约) → [2] 因子拓扑增量 (轻量水位计划)
#       → [3] 全池水位/缺口校验 → [4] StateIndex 摘要
# 产物: logs/runs/factor_daily_maintenance_<ts>.log + watermark JSON
# 调度: crontab 示例 (周一~周五 21:00, 与 StateIndex 因子 schedule 声明一致):
#       30 21 * * 1-5 /Users/panyue/Projects/AlchemistQuantHub/bin/factor_daily_maintenance.sh
# 失败语义: 任一阶段失败继续后续阶段 (尽量推进水位), 最终 exit code 反映是否有失败;
#       blocked/lagging 因子在 watermark JSON 中列明, 由晨间人工/agent 会话分诊。
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PY="$ROOT/.venv/bin/python3"
STAMP="$(date +%Y%m%d_%H%M%S)"
LOG_DIR="$ROOT/logs/runs"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/factor_daily_maintenance_${STAMP}.log"
WATERMARK_JSON="$LOG_DIR/factor_watermark_${STAMP}.json"
JOBS="${AQH_FACTOR_MAINT_JOBS:-1}"
RC=0

log() { printf '%s %s\n' "$(date '+%F %T')" "$*" | tee -a "$LOG"; }

log "=== AQH 因子每日维护链 start (jobs=$JOBS) ==="

log "[0/4] remote seed 增量刷新 (五家券商 REMOTE_* 外部交付消化)"
"$PY" - >> "$LOG" 2>&1 <<'PYEOF' || { log "WARN: remote seed 刷新存在失败 (见日志)"; RC=1; }
import sys
sys.path.insert(0, ".")
from data.pipeline.sources.remote_factor.fetcher import refresh_standard_seeds
r = refresh_standard_seeds()
print(f"remote seeds: done={len(r['done'])} no_new={len(r['no_new'])} failed={len(r['failed'])}")
for code, err in r["failed"].items():
    print(f"  FAIL {code}: {err}")
if r["failed"]:
    raise SystemExit(1)
PYEOF

log "[1/4] matrix 巡检 + auto_ready 重建"
"$PY" agent/plugins/common/auto-data/scripts/run_matrix_updates.py \
  --execute --json >> "$LOG" 2>&1 || { log "WARN: matrix 更新阶段存在失败 (见日志)"; RC=1; }

log "[2/4] 标准因子拓扑增量更新 (skip-backtest)"
if [ "$JOBS" -gt 1 ]; then
  "$PY" -m data.pipeline.sources.factor_standard.cli update-all \
    --skip-backtest -j "$JOBS" >> "$LOG" 2>&1 || { log "WARN: 因子增量阶段存在失败"; RC=1; }
else
  "$PY" -m data.pipeline.sources.factor_standard.cli update-all \
    --skip-backtest >> "$LOG" 2>&1 || { log "WARN: 因子增量阶段存在失败"; RC=1; }
fi

log "[3/4] 全池水位 + 连续性校验"
"$PY" -m data.pipeline.sources.factor_standard.cli watermark --json \
  > "$WATERMARK_JSON" 2>> "$LOG" || { log "WARN: watermark 校验失败"; RC=1; }
if [ -s "$WATERMARK_JSON" ]; then
  "$PY" - "$WATERMARK_JSON" <<'EOF' | tee -a "$LOG"
import json, sys
report = json.load(open(sys.argv[1]))
print(f"watermark: calendar_end={report.get('calendar_end')} summary={report.get('summary')}")
bad = [r for r in report.get("factors", []) if r["status"] in {"lagging", "blocked", "no_cache", "stale_seed"} or r["recent_gaps"]]
for r in bad[:40]:
    print(f"  [{r['status']}] {r['factor_code']} score_end={r['score_end']} dep_end={r['dependency_end']} gaps={r['recent_gaps'][:3]}")
if len(bad) > 40:
    print(f"  ... 共 {len(bad)} 项异常, 全量见 JSON")
EOF
fi

log "[4/4] StateIndex 摘要"
"$PY" -m quant_core.state_index summary >> "$LOG" 2>&1 || log "WARN: StateIndex 摘要失败"

log "=== 维护链 done (rc=$RC) — log: $LOG watermark: $WATERMARK_JSON ==="
exit "$RC"
