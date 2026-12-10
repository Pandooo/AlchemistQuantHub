#!/usr/bin/env bash
# US ABCM r2 方案 1：在 ECS 刷新官方 calendar 与冻结候选集的 info provenance。
set -euo pipefail

cd "$(dirname "$0")/../../../.."

PY=${PY_BIN:-/root/.venvs/aqh-cpu/bin/python}
CLOUD=factor/panyue/us_abcm_research/cloud_deploy
LOG_DIR=${US_ABCM_SCHEME1_RAW_LOG_DIR:-logs/us_abcm_scheme1_raw}
EXITCODE="$LOG_DIR/raw.exitcode"
PID_FILE="$LOG_DIR/raw.pid"
COMPLETE="$LOG_DIR/raw.complete"
REFILTER_MANIFEST=${US_ACS_REFILTER_MANIFEST:-.data/raw/fmp/_audit/us_acs_common_filter/us_acs_refilter_20260714T020338Z/manifest.json}

export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"

mkdir -p "$LOG_DIR"
exec 9>"$LOG_DIR/raw.lock"
flock -n 9 || { echo "[us-fmp-raw] 已有 raw refresh master 持锁" >&2; exit 3; }

printf '%s\n' "$$" > "$PID_FILE.tmp"
mv "$PID_FILE.tmp" "$PID_FILE"
printf '255\n' > "$EXITCODE.tmp"
mv "$EXITCODE.tmp" "$EXITCODE"

on_exit() {
  local rc=$?
  trap - EXIT
  printf '%s\n' "$rc" > "$EXITCODE.tmp"
  mv "$EXITCODE.tmp" "$EXITCODE"
  exit "$rc"
}
trap on_exit EXIT

on_signal() {
  local rc=$1
  trap - EXIT INT TERM
  printf '%s\n' "$rc" > "$EXITCODE.tmp"
  mv "$EXITCODE.tmp" "$EXITCODE"
  exit "$rc"
}
trap 'on_signal 130' INT
trap 'on_signal 143' TERM

[[ -x "$PY" ]] || { echo "[us-fmp-raw] Python 不可执行: $PY" >&2; exit 2; }
[[ -z "${PYTHONOPTIMIZE:-}" || "${PYTHONOPTIMIZE}" == "0" ]] || {
  echo "[us-fmp-raw] PYTHONOPTIMIZE 会禁用内嵌 assert 门禁" >&2
  exit 4
}
[[ "$(readlink -f "$PWD")" == "/lakebase/panyue/aqh" ]] || exit 4
[[ -L .data && "$(readlink .data)" == "../aqh-data" ]] || exit 4
[[ "$(readlink -f .data/raw/fmp)" == "/lakebase/data/raw/fmp" ]] || {
  echo "[us-fmp-raw] FMP raw 未解析到共享事实源 /lakebase/data/raw/fmp" >&2
  exit 4
}
systemctl is-active --quiet lakebase-mount.service || exit 4
RESTARTS_BASE=$(systemctl show lakebase-mount.service -p NRestarts --value)
[[ "$RESTARTS_BASE" =~ ^[0-9]+$ ]] || exit 4

echo "[us-fmp-raw] 1/3 refresh official exchange calendar"
"$PY" -m data.pipeline.sources.fmp.cli update us_exchange_calendar \
  2>&1 | tee "$LOG_DIR/calendar.log"

echo "[us-fmp-raw] 2/3 refresh info fields with exact existing symbol freeze"
"$PY" -m data.pipeline.sources.fmp.cli update us_acs_info \
  2>&1 | tee "$LOG_DIR/info.log"

echo "[us-fmp-raw] 3/3 verify raw contracts"
"$PY" - <<'PY' 2>&1 | tee "$LOG_DIR/verify.log"
import json
from pathlib import Path

import pandas as pd

root = Path(".data/raw/fmp")
calendar_paths = sorted((root / "us_exchange_calendar").glob("*.parquet"))
assert len(calendar_paths) == 22, len(calendar_paths)
calendar = pd.concat([pd.read_parquet(path) for path in calendar_paths], ignore_index=True)
assert set(calendar["queryExchange"].astype(str)) == {"NASDAQ", "NYSE", "AMEX"}
assert not calendar.duplicated(["queryExchange", "date"]).any()
assert calendar.groupby("queryExchange")["queryFrom"].first().nunique() == 1
assert calendar.groupby("queryExchange")["queryTo"].first().nunique() == 1
full_close = calendar["isClosed"].eq(True).fillna(False)
early_close = calendar["isFullyClosed"].eq(False).fillna(False)
assert full_close.any() and early_close.any()
assert calendar.loc[early_close, "isClosed"].isna().all()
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
    "scheme1 raw COMPLETE",
    {
        "calendar_rows": len(calendar),
        "full_closes": int(full_close.sum()),
        "early_closes": int(early_close.sum()),
        "info_rows": len(info),
        "delisted_dates": int(info["delistedDate"].notna().sum()),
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
  2>&1 | tee -a "$LOG_DIR/verify.log"

RESTARTS_AFTER=$(systemctl show lakebase-mount.service -p NRestarts --value)
[[ "$RESTARTS_AFTER" == "$RESTARTS_BASE" ]] || {
  echo "[us-fmp-raw] Lakebase 在 raw refresh 中重启: $RESTARTS_BASE -> $RESTARTS_AFTER" >&2
  exit 6
}

printf '%s\n' "$(date -Is)" > "$COMPLETE.tmp"
mv "$COMPLETE.tmp" "$COMPLETE"
echo "[us-fmp-raw] COMPLETE NRestarts=$RESTARTS_BASE"
