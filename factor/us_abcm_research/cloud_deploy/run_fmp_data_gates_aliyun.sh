#!/usr/bin/env bash
# US ABCM r2: ECS 上执行 FMP raw、1 calendar + 7 输入 matrix 的完整门禁。
set -euo pipefail

cd "$(dirname "$0")/../../../.."

PY=${PY_BIN:-/root/.venvs/aqh-cpu/bin/python}
CLOUD=factor/panyue/us_abcm_research/cloud_deploy
TRAINER=factor/panyue/us_abcm_research/exploration/train_r1.py
REFILTER_VALIDATOR="$CLOUD/validate_us_fmp_refilter_audit.py"
REFILTER_MANIFEST=${US_ACS_REFILTER_MANIFEST:-.data/raw/fmp/_audit/us_acs_common_filter/us_acs_refilter_20260714T020338Z/manifest.json}
SOURCE_ARCHIVE=${US_ACS_SOURCE_ARCHIVE:-/lakebase/data/raw/fmp/_archive/us_abcm_fmp_raw_2005_2026.tar.gz}
LOG_DIR=${US_ABCM_SCHEME1_GATE_LOG_DIR:-logs/us_abcm_data_gates}
REPORT_ROOT=${US_ABCM_SCHEME1_GATE_REPORT_ROOT:-logs/dq_reports}
ALIGN_REPORT_PATH="$REPORT_ROOT/align/us_abcm_required_matrices.json"
DQ_REPORT_ROOT="$REPORT_ROOT/dq"
EXITCODE="$LOG_DIR/gates.exitcode"
PID_FILE="$LOG_DIR/gates.pid"
COMPLETE="$LOG_DIR/gates.complete"
RUN_ID_FILE="$LOG_DIR/gates.run_id"

export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"

mkdir -p "$LOG_DIR" "$(dirname "$ALIGN_REPORT_PATH")" "$DQ_REPORT_ROOT"
exec 9>"$LOG_DIR/gates.lock"
flock -n 9 || { echo "[us-fmp-gates] 已有 gate master 持锁" >&2; exit 3; }

RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"

write_run_state() {
  local state=$1
  local updated_at
  updated_at=$(date -Is)
  printf '{"schema_version":1,"run_id":"%s","state":"%s","pid":%s,"updated_at":"%s"}\n' \
    "$RUN_ID" "$state" "$$" "$updated_at" > "$COMPLETE.tmp"
  mv "$COMPLETE.tmp" "$COMPLETE"
}

printf '%s\n' "$$" > "$PID_FILE.tmp"
mv "$PID_FILE.tmp" "$PID_FILE"
printf '255\n' > "$EXITCODE.tmp"
mv "$EXITCODE.tmp" "$EXITCODE"
printf '%s\n' "$RUN_ID" > "$RUN_ID_FILE.tmp"
mv "$RUN_ID_FILE.tmp" "$RUN_ID_FILE"
write_run_state RUNNING

on_exit() {
  local rc=$?
  trap - EXIT
  if [[ "$rc" -ne 0 ]]; then
    write_run_state FAILED
  fi
  printf '%s\n' "$rc" > "$EXITCODE.tmp"
  mv "$EXITCODE.tmp" "$EXITCODE"
  exit "$rc"
}
trap on_exit EXIT

[[ -x "$PY" ]] || { echo "[us-fmp-gates] Python 不可执行: $PY" >&2; exit 2; }
[[ -z "${PYTHONOPTIMIZE:-}" || "${PYTHONOPTIMIZE}" == "0" ]] || {
  echo "[us-fmp-gates] PYTHONOPTIMIZE 会禁用内嵌 assert 门禁" >&2
  exit 4
}
[[ "$(readlink -f "$PWD")" == "/lakebase/panyue/aqh" ]] || exit 4
[[ -L .data && "$(readlink .data)" == "../aqh-data" ]] || exit 4
[[ "$(findmnt -rn -t fuse.pfs -o TARGET)" == "/lakebase" ]] || exit 4
systemctl is-active --quiet lakebase-mount.service || exit 4
RESTARTS_BASE=$(systemctl show lakebase-mount.service -p NRestarts --value)
[[ "$RESTARTS_BASE" =~ ^[0-9]+$ ]] || {
  echo "[us-fmp-gates] 无法读取 Lakebase NRestarts，实际=$RESTARTS_BASE" >&2
  exit 6
}

echo "[us-fmp-gates] 1/5 committed refilter audit + immutable archive"
"$PY" "$REFILTER_VALIDATOR" \
  --manifest "$REFILTER_MANIFEST" --archive "$SOURCE_ARCHIVE" \
  2>&1 | tee "$LOG_DIR/refilter_audit.log"

echo "[us-fmp-gates] 2/5 scheme1 raw calendar + info provenance"
"$PY" - <<'PY' 2>&1 | tee "$LOG_DIR/raw_contract.log"
import json
from pathlib import Path

import pandas as pd

root = Path(".data/raw/fmp")
paths = sorted((root / "us_exchange_calendar").glob("*.parquet"))
assert len(paths) == 22, len(paths)
calendar = pd.concat([pd.read_parquet(path) for path in paths], ignore_index=True)
assert set(calendar["queryExchange"].astype(str)) == {"NASDAQ", "NYSE", "AMEX"}
assert not calendar.duplicated(["queryExchange", "date"]).any()
assert calendar.groupby("queryExchange")["queryFrom"].nunique().eq(1).all()
assert calendar.groupby("queryExchange")["queryTo"].nunique().eq(1).all()
assert calendar.groupby("queryExchange")["queryFrom"].first().nunique() == 1
assert calendar.groupby("queryExchange")["queryTo"].first().nunique() == 1
assert calendar["isClosed"].eq(True).fillna(False).any()
early = calendar["isFullyClosed"].eq(False).fillna(False)
assert early.any()
assert calendar.loc[early, "isClosed"].isna().all()
for filename in ("fetch_manifest.json", "market_hours.json"):
    assert (root / "us_exchange_calendar" / filename).is_file(), filename

info = pd.read_parquet(root / "us_acs_info" / "snapshot.parquet")
required = {
    "symbol",
    "universe_source",
    "ipoDate",
    "delistedDate",
    "ipoDate_source",
    "delistedDate_source",
}
assert required <= set(info.columns), sorted(required - set(info.columns))
assert info["symbol"].nunique() == len(info) == 7681
assert set(info["universe_source"].dropna().astype(str)) <= {
    "company-screener",
    "delisted-companies",
    "company-screener+delisted-companies",
}

snapshot_meta_path = root / "us_acs_info" / "snapshot_meta.json"
assert snapshot_meta_path.is_file(), snapshot_meta_path
snapshot_meta = json.loads(snapshot_meta_path.read_text(encoding="utf-8"))
freeze = snapshot_meta["universeFreeze"]
assert freeze["applied"] is True
assert freeze["existing_symbols"] == len(info) == 7681
selection_sources = freeze["selection_sources"]
expected_sources = {
    "current_filtered",
    "current_unfiltered_preserved",
    "existing_snapshot_carry_forward",
}
assert set(selection_sources) == expected_sources, sorted(selection_sources)
selected_symbols = []
for source_name in sorted(expected_sources):
    source = selection_sources[source_name]
    symbols = source["symbols"]
    assert isinstance(symbols, list), source_name
    assert source["count"] == len(symbols), source_name
    assert symbols == sorted(set(symbols)), source_name
    selected_symbols.extend(symbols)
assert len(selected_symbols) == len(set(selected_symbols)) == len(info) == 7681
assert set(selected_symbols) == set(info["symbol"].astype(str))
assert snapshot_meta["rows"] == snapshot_meta["symbols"] == len(info)
print(
    "scheme1 raw PASS",
    {
        "calendar_rows": len(calendar),
        "early_closes": int(early.sum()),
        "info_rows": len(info),
        "freeze_selection_counts": {
            name: selection_sources[name]["count"] for name in sorted(expected_sources)
        },
    },
)
PY

"$PY" "$CLOUD/validate_us_acs_info_freeze.py" \
  --snapshot .data/raw/fmp/us_acs_info/snapshot.parquet \
  --snapshot-meta .data/raw/fmp/us_acs_info/snapshot_meta.json \
  --manifest "$REFILTER_MANIFEST" \
  2>&1 | tee -a "$LOG_DIR/raw_contract.log"

echo "[us-fmp-gates] 3/5 class-md-store align"
"$PY" - "$ALIGN_REPORT_PATH" <<'PY' 2>&1 | tee "$LOG_DIR/align_required_matrices.log"
from __future__ import annotations

from dataclasses import asdict
import json
import os
from pathlib import Path
import sys

from quant_core.data.align import audit_md_4_sections
from quant_core.matrix import resolve_matrix_class
from quant_core.matrix import store

names = (
    "fmp_us_all_market_trading_calendar_1d_is_open",
    "fmp_us_acs_eod_1d_close",
    "fmp_us_acs_eod_1d_open",
    "fmp_us_acs_eod_1d_high",
    "fmp_us_acs_eod_1d_low",
    "fmp_us_acs_eod_1d_vwap",
    "fmp_us_acs_eod_1d_volume",
    "fmp_us_acs_mkt_cap_1d_market_cap",
)
matrix_root = Path(".data/matrix")
md_issues = [
    asdict(issue)
    for issue in audit_md_4_sections(matrix_root=matrix_root)
    if issue.target in names
]
items = []
for name in names:
    cls = resolve_matrix_class(name, root=Path("matrix"))
    matrix_dir = store.matrix_dir(matrix_root, name)
    md_path = store.md_path(matrix_root, name)
    items.append(
        {
            "name": name,
            "class": None if cls is None else cls.__name__,
            "matrix_dir": str(matrix_dir),
            "matrix_exists": matrix_dir.is_dir(),
            "md_path": str(md_path),
            "md_exists": md_path.is_file(),
            "watermark": None if not matrix_dir.is_dir() else str(store.watermark(matrix_dir).date()),
        }
    )
errors = list(md_issues)
for item in items:
    if item["class"] is None or not item["matrix_exists"] or not item["md_exists"]:
        errors.append({"severity": "error", "code": "three_way_missing", "target": item["name"]})
report = {
    "schema_version": 1,
    "check": "us_abcm_required_matrix_three_way_align",
    "passed": not errors,
    "issues": errors,
    "matrices": items,
}
path = Path(sys.argv[1])
tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
tmp.write_bytes(json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8") + b"\n")
os.replace(tmp, path)
print(json.dumps({"passed": report["passed"], "count": len(items), "report": str(path)}))
if errors:
    raise SystemExit(2)
PY

echo "[us-fmp-gates] 4/5 full-watermark DQ"
"$PY" "$CLOUD/validate_required_matrices.py" \
  --matrix-root .data/matrix --report-root "$DQ_REPORT_ROOT" \
  2>&1 | tee "$LOG_DIR/dq_required_matrices.log"

echo "[us-fmp-gates] 5/5 trainer data-preflight"
"$PY" "$TRAINER" data-preflight --path weekly --round r2 \
  2>&1 | tee "$LOG_DIR/data_preflight.log"

RESTARTS_AFTER=$(systemctl show lakebase-mount.service -p NRestarts --value)
[[ "$RESTARTS_AFTER" == "$RESTARTS_BASE" ]] || {
  echo "[us-fmp-gates] Lakebase 在 gate 中重启: $RESTARTS_BASE -> $RESTARTS_AFTER" >&2
  exit 6
}

write_run_state COMPLETE
echo "[us-fmp-gates] COMPLETE run_id=$RUN_ID NRestarts=$RESTARTS_BASE"
