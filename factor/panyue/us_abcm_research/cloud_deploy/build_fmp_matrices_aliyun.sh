#!/usr/bin/env bash
# US ABCM r2: 在 ECS 个人 Lakebase overlay 顺序构建 1 calendar + 7 张训练 matrix。
set -euo pipefail

cd "$(dirname "$0")/../../../.."

PY=${PY_BIN:-/root/.venvs/aqh-cpu/bin/python}
CLOUD=factor/panyue/us_abcm_research/cloud_deploy
LOG_DIR=${US_ABCM_SCHEME1_MATRIX_LOG_DIR:-logs/us_abcm_matrix_build}
EXITCODE="$LOG_DIR/build.exitcode"
PID_FILE="$LOG_DIR/build.pid"
COMPLETE="$LOG_DIR/build.complete"
REFILTER_MANIFEST=${US_ACS_REFILTER_MANIFEST:-.data/raw/fmp/_audit/us_acs_common_filter/us_acs_refilter_20260714T020338Z/manifest.json}
EXPECTED_PLAN_SHA=8f22737acacf2c27c314a53835897dd7022d825183aef5b7e434a7ad11ec5300

export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"

MATRICES=(
  fmp_us_all_market_trading_calendar_1d_is_open
  fmp_us_acs_eod_1d_close
  fmp_us_acs_eod_1d_open
  fmp_us_acs_eod_1d_high
  fmp_us_acs_eod_1d_low
  fmp_us_acs_eod_1d_vwap
  fmp_us_acs_eod_1d_volume
  fmp_us_acs_mkt_cap_1d_market_cap
)

mkdir -p "$LOG_DIR/markers"
exec 9>"$LOG_DIR/build.lock"
flock -n 9 || { echo "[us-fmp-matrix] 已有构建 master 持锁" >&2; exit 3; }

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

[[ -x "$PY" ]] || { echo "[us-fmp-matrix] Python 不可执行: $PY" >&2; exit 2; }
[[ -z "${PYTHONOPTIMIZE:-}" || "${PYTHONOPTIMIZE}" == "0" ]] || {
  echo "[us-fmp-matrix] PYTHONOPTIMIZE 会禁用内嵌 assert 门禁" >&2
  exit 4
}
[[ "$(readlink -f "$PWD")" == "/lakebase/panyue/aqh" ]] || {
  echo "[us-fmp-matrix] 项目路径必须是 /lakebase/panyue/aqh: $PWD" >&2
  exit 4
}
[[ -L .data && "$(readlink .data)" == "../aqh-data" ]] || {
  echo "[us-fmp-matrix] .data 必须是个人 overlay 相对链接 ../aqh-data" >&2
  exit 4
}
[[ "$(readlink -f .data)" == "/lakebase/panyue/aqh-data" ]] || {
  echo "[us-fmp-matrix] .data 未解析到个人数据根" >&2
  exit 4
}
[[ "$(findmnt -rn -t fuse.pfs -o TARGET)" == "/lakebase" ]] || {
  echo "[us-fmp-matrix] ECS 必须只有一个 fuse.pfs 挂载且 target=/lakebase" >&2
  exit 4
}
systemctl is-active --quiet lakebase-mount.service || {
  echo "[us-fmp-matrix] lakebase-mount.service 非 active" >&2
  exit 4
}

RESTARTS_BASE=$(systemctl show lakebase-mount.service -p NRestarts --value)
[[ "$RESTARTS_BASE" =~ ^[0-9]+$ ]] || {
  echo "[us-fmp-matrix] 无法读取 Lakebase NRestarts: $RESTARTS_BASE" >&2
  exit 4
}

[[ "$(find .data/raw/fmp/us_acs_eod -maxdepth 1 -name '*.parquet' | wc -l)" -eq 22 ]] || {
  echo "[us-fmp-matrix] us_acs_eod 年度 parquet 不是 22 个" >&2
  exit 4
}
[[ "$(find .data/raw/fmp/us_acs_mkt_cap -maxdepth 1 -name '*.parquet' | wc -l)" -eq 22 ]] || {
  echo "[us-fmp-matrix] us_acs_mkt_cap 年度 parquet 不是 22 个" >&2
  exit 4
}
[[ "$(find .data/raw/fmp/us_exchange_calendar -maxdepth 1 -name '*.parquet' | wc -l)" -eq 22 ]] || {
  echo "[us-fmp-matrix] us_exchange_calendar 年度 parquet 不是 22 个" >&2
  exit 4
}
for sidecar in fetch_manifest.json market_hours.json; do
  [[ -s ".data/raw/fmp/us_exchange_calendar/$sidecar" ]] || {
    echo "[us-fmp-matrix] calendar sidecar 缺失: $sidecar" >&2
    exit 4
  }
done

"$PY" - <<'PY'
import json
from pathlib import Path

import pandas as pd

root = Path(".data/raw/fmp")
calendar = pd.concat(
    [pd.read_parquet(path) for path in sorted((root / "us_exchange_calendar").glob("*.parquet"))],
    ignore_index=True,
)
assert set(calendar["queryExchange"].astype(str)) == {"NASDAQ", "NYSE", "AMEX"}
assert not calendar.duplicated(["queryExchange", "date"]).any()
assert calendar.groupby("queryExchange")["queryFrom"].nunique().eq(1).all()
assert calendar.groupby("queryExchange")["queryTo"].nunique().eq(1).all()
assert calendar.groupby("queryExchange")["queryFrom"].first().nunique() == 1
assert calendar.groupby("queryExchange")["queryTo"].first().nunique() == 1
assert calendar["isClosed"].eq(True).fillna(False).any()
assert calendar["isFullyClosed"].eq(False).fillna(False).any()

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
    "[us-fmp-matrix] scheme1 raw contract verified",
    len(calendar),
    len(info),
    {name: selection_sources[name]["count"] for name in sorted(expected_sources)},
)
PY

"$PY" "$CLOUD/validate_us_acs_info_freeze.py" \
  --snapshot .data/raw/fmp/us_acs_info/snapshot.parquet \
  --snapshot-meta .data/raw/fmp/us_acs_info/snapshot_meta.json \
  --manifest "$REFILTER_MANIFEST" \
  2>&1 | tee "$LOG_DIR/us_acs_info_freeze.log"

"$PY" -c 'import json, pathlib, sys; p=pathlib.Path(sys.argv[1]); expected=sys.argv[2]; assert p.is_file(), p; payload=json.loads(p.read_text(encoding="utf-8")); assert payload["plan"]["plan_sha256"] == expected; assert payload["result"]["status"] == "committed"; assert payload["plan"]["universe"]["after_symbols"] == 7681; print("[us-fmp-matrix] refilter manifest verified", expected, 7681)' "$REFILTER_MANIFEST" "$EXPECTED_PLAN_SHA"

echo "[us-fmp-matrix] START pid=$$ python=$PY NRestarts=$RESTARTS_BASE"
for matrix_name in "${MATRICES[@]}"; do
  marker="$LOG_DIR/markers/${matrix_name}.done"
  echo "[us-fmp-matrix] $(date -Is) BUILD $matrix_name"
  "$PY" -m quant_core.matrix build "$matrix_name" --force \
    2>&1 | tee "$LOG_DIR/${matrix_name}.log"
  [[ -d ".data/matrix/$matrix_name" && -s ".data/matrix/${matrix_name}.md" ]] || {
    echo "[us-fmp-matrix] canonical 产物缺失: $matrix_name" >&2
    exit 5
  }
  current_restarts=$(systemctl show lakebase-mount.service -p NRestarts --value)
  [[ "$current_restarts" == "$RESTARTS_BASE" ]] || {
    echo "[us-fmp-matrix] Lakebase 在构建中重启: $RESTARTS_BASE -> $current_restarts" >&2
    exit 6
  }
  printf '%s\n' "$(date -Is)" > "$marker.tmp"
  mv "$marker.tmp" "$marker"
  echo "[us-fmp-matrix] $(date -Is) DONE $matrix_name"
done

printf '%s\n' "$(date -Is)" > "$COMPLETE.tmp"
mv "$COMPLETE.tmp" "$COMPLETE"
echo "[us-fmp-matrix] COMPLETE ${#MATRICES[@]}/${#MATRICES[@]} NRestarts=$RESTARTS_BASE"
