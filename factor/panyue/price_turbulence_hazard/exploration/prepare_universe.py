#!/usr/bin/env python3
"""为价格湍流研究生成 GILD-only transport IDs 与逐日目标池。

输入只来自三张聚源历史成分 matrix。静态 IDs 仅用于 FactorRunner 运输列；
逐日资格仍由同三张 matrix、冻结的日期门和沪深后缀共同决定。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from quant_core.data.matrix import MatrixAdapter

MEMBERSHIP_FIELDS = (
    "gild_cn_eq_stock_universe_1d_csi800_member",
    "gild_cn_eq_stock_universe_1d_csi1000_member",
    "gild_cn_eq_stock_universe_1d_csi2000_member",
)
CSI1000_START = pd.Timestamp("2014-10-17")
CSI2000_START = pd.Timestamp("2023-08-11")
MAX_PROJECTED_COLUMNS = 512


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_symbol(value: Any) -> str:
    symbol = str(value).strip().upper()
    replacements = {
        ".XSHG": ".SH",
        ".XSHE": ".SZ",
        ".XBSE": ".BJ",
        ".BJSE": ".BJ",
        ".XBEI": ".BJ",
    }
    for suffix, replacement in replacements.items():
        if symbol.endswith(suffix):
            return symbol[: -len(suffix)] + replacement
    return symbol


def _source_ids(adapter: MatrixAdapter) -> tuple[str, ...]:
    """返回GILD membership的项目标准代码并集，供源矩阵投影。"""
    symbols: set[str] = set()
    for field in MEMBERSHIP_FIELDS:
        metadata = adapter.list_columns(field, warn_stale=False)
        columns = metadata.get("data_columns")
        if not isinstance(columns, list) or not columns:
            raise ValueError(f"{field} 无可用股票列")
        symbols.update(_canonical_symbol(column) for column in columns)
    result = tuple(sorted(symbol for symbol in symbols if symbol.endswith((".SH", ".SZ"))))
    if not result:
        raise ValueError("三张GILD membership的沪深历史列并集为空")
    if any(symbol.endswith(".BJ") for symbol in result):
        raise AssertionError("source IDs 不得包含北交所")
    return result


def _runner_symbol(value: Any) -> str:
    """项目标准代码转为FactorRunner物理矩阵列格式。"""
    symbol = _canonical_symbol(value)
    for suffix, replacement in ((".SH", ".XSHG"), (".SZ", ".XSHE"), (".BJ", ".BJSE")):
        if symbol.endswith(suffix):
            return symbol[: -len(suffix)] + replacement
    return symbol


def _physical_daily_frame(
    adapter: MatrixAdapter,
    field: str,
    columns: Iterable[str],
    dates: pd.DatetimeIndex | None = None,
) -> pd.DataFrame:
    requested = list(columns)
    if not requested or len(requested) > MAX_PROJECTED_COLUMNS:
        raise ValueError(f"{field} 投影列数必须在1..{MAX_PROJECTED_COLUMNS}，实际{len(requested)}")
    frame = adapter.load_frame(
        field,
        columns=requested,
        warn_stale=False,
        translate_output=True,
    )
    if not isinstance(frame.index, pd.MultiIndex) or list(frame.index.names) != [
        "ann_date",
        "biz_date",
    ]:
        raise ValueError(f"{field} 必须是MultiIndex(ann_date,biz_date)")
    ann = pd.DatetimeIndex(pd.to_datetime(frame.index.get_level_values("ann_date"))).normalize()
    biz = pd.DatetimeIndex(pd.to_datetime(frame.index.get_level_values("biz_date"))).normalize()
    if not ann.equals(biz):
        raise ValueError(f"{field} membership要求ann_date==biz_date")
    result = frame.copy()
    result.index = biz
    result.columns = pd.Index([_canonical_symbol(column) for column in result.columns])
    if result.index.has_duplicates or result.columns.has_duplicates:
        raise ValueError(f"{field} 日期或股票列重复")
    result = result.sort_index().sort_index(axis=1)
    if dates is not None:
        result = result.reindex(index=dates, columns=[_canonical_symbol(c) for c in requested])
    return result.apply(pd.to_numeric, errors="coerce")


def build_universe_inputs(
    round_dir: Path,
    start: str,
    end: str,
    *,
    overwrite: bool = False,
    adapter: MatrixAdapter | None = None,
) -> dict[str, Path]:
    adapter = adapter or MatrixAdapter(code_style="wind", auto_update=False)
    round_dir = Path(round_dir).resolve()
    inputs_dir = round_dir / "inputs"
    ids_path = inputs_dir / "gild_transport_ids.txt"
    target_path = inputs_dir / "gild_dynamic_target_universe.parquet"
    manifest_path = inputs_dir / "gild_universe_manifest.json"
    outputs = (ids_path, target_path, manifest_path)
    existing = [path for path in outputs if path.exists()]
    if existing and not overwrite:
        raise FileExistsError(f"拒绝覆盖已有universe输入: {[str(path) for path in existing]}")

    source_ids = _source_ids(adapter)
    transport_ids = tuple(_runner_symbol(symbol) for symbol in source_ids)
    seed = _physical_daily_frame(adapter, MEMBERSHIP_FIELDS[0], source_ids[:1])
    start_date = pd.Timestamp(start).normalize()
    end_date = pd.Timestamp(end).normalize()
    dates = seed.index[(seed.index >= start_date) & (seed.index <= end_date)]
    if dates.empty or dates[0] != start_date or dates[-1] != end_date:
        raise ValueError(
            f"GILD交易日轴无法精确覆盖[{start_date.date()},{end_date.date()}]；"
            f"实际={dates.min() if len(dates) else None}~{dates.max() if len(dates) else None}"
        )

    target = pd.DataFrame(False, index=pd.DatetimeIndex(dates, name="date"), columns=transport_ids)
    gate1000 = np.asarray(dates >= CSI1000_START)[:, None]
    gate2000 = np.asarray(dates >= CSI2000_START)[:, None]
    for offset in range(0, len(source_ids), MAX_PROJECTED_COLUMNS):
        source_bucket = source_ids[offset : offset + MAX_PROJECTED_COLUMNS]
        transport_bucket = transport_ids[offset : offset + MAX_PROJECTED_COLUMNS]
        m800 = _physical_daily_frame(adapter, MEMBERSHIP_FIELDS[0], source_bucket, dates).eq(1.0)
        m1000 = _physical_daily_frame(adapter, MEMBERSHIP_FIELDS[1], source_bucket, dates).eq(1.0)
        m2000 = _physical_daily_frame(adapter, MEMBERSHIP_FIELDS[2], source_bucket, dates).eq(1.0)
        mask = m800.to_numpy(dtype=bool)
        mask |= m1000.to_numpy(dtype=bool) & gate1000
        mask |= m2000.to_numpy(dtype=bool) & gate2000
        target.loc[:, list(transport_bucket)] = mask

    if target.columns.str.endswith((".BJ", ".BJSE", ".XBEI")).any():
        raise AssertionError("逐日目标池不得包含北交所列")
    if not target.any(axis=1).all():
        missing_dates = target.index[~target.any(axis=1)]
        raise ValueError(f"逐日GILD目标池为空: {missing_dates[:3].tolist()}")

    inputs_dir.mkdir(parents=True, exist_ok=True)
    ids_tmp = ids_path.with_name(f".{ids_path.name}.tmp")
    target_tmp = target_path.with_name(f".{target_path.name}.tmp")
    manifest_tmp = manifest_path.with_name(f".{manifest_path.name}.tmp")
    ids_tmp.write_text("\n".join(transport_ids) + "\n", encoding="utf-8")
    target.to_parquet(target_tmp)
    os.replace(ids_tmp, ids_path)
    os.replace(target_tmp, target_path)

    audit_dates = tuple(
        date
        for date in (
            pd.Timestamp("2018-01-02"),
            pd.Timestamp("2023-08-10"),
            pd.Timestamp("2023-08-11"),
            end_date,
        )
        if date in target.index
    )
    manifest = {
        "version": 2,
        "symbol_format": "ricequant_order_book_id",
        "policy": {
            "before_2014_10_17": ["CSI800"],
            "from_2014_10_17": ["CSI800", "CSI1000"],
            "from_2023_08_11": ["CSI800", "CSI1000", "CSI2000"],
            "excluded_exchanges": ["BSE"],
        },
        "start": str(start_date.date()),
        "end": str(end_date.date()),
        "transport_id_count": len(transport_ids),
        "daily_counts": {str(date.date()): int(target.loc[date].sum()) for date in audit_dates},
        "sources": {
            field: {
                key: value
                for key, value in adapter.inspect(field, warn_stale=False).items()
                if key in {"rows", "cols", "mtime", "size_bytes", "watermark"}
            }
            for field in MEMBERSHIP_FIELDS
        },
        "artifacts": {
            "transport_ids": {"path": ids_path.name, "sha256": _sha256(ids_path)},
            "target_universe": {"path": target_path.name, "sha256": _sha256(target_path)},
        },
    }
    manifest_tmp.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )
    os.replace(manifest_tmp, manifest_path)
    return {"ids": ids_path, "target": target_path, "manifest": manifest_path}


def main() -> int:
    parser = argparse.ArgumentParser(description="生成GILD-only历史动态股票池回测输入")
    parser.add_argument("--round-dir", required=True)
    parser.add_argument("--start", default="2018-01-02")
    parser.add_argument("--end", default="2026-06-02")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    outputs = build_universe_inputs(
        Path(args.round_dir),
        args.start,
        args.end,
        overwrite=args.overwrite,
    )
    print(json.dumps({key: str(value) for key, value in outputs.items()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
