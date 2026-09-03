"""Build mask matrices for bf_behavioral_finance — 停牌

派生 rq 同源 OTV mask matrix (1=异常, NaN=正常):
- ricequant_cn_eq_stock_quote_1d_suspended:  停牌 (从 cn_cs_suspended_1d, value=1 on every row)

WITHDRAWN 2026-06-03:
- ricequant_cn_eq_stock_quote_1d_limit_hit 已删除, 不得重建。
- (high==low) & (volume>0) 属于消费端业务判断, 不能隐藏在 matrix 中。

用法:
    .venv/bin/python3 factor/research/panyue/bf_behavioral_finance/exploration/build_mask_matrices.py
"""
from __future__ import annotations

import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件仍使用旧 matrix 入口或直接 matrix parquet 路径。"
    " 单独维护、调整或跑通前必须迁移到 quant_core.data.matrix.MatrixAdapter/MatrixBuilder "
    "或 /auto-data:matrix CLI。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 旧入口仅作历史 research 兼容；维护时必须迁移到 quant_core.data.matrix。

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.adapter.raw_to_matrix import convert


def _load_year_partitions(raw_dir: Path, year_min: int = 2005) -> pd.DataFrame:
    parts = sorted(raw_dir.glob("[0-9][0-9][0-9][0-9].parquet"))
    if not parts:
        raise FileNotFoundError(f"no year partitions under {raw_dir}")
    frames = [pd.read_parquet(p) for p in parts if int(p.stem) >= year_min]
    return pd.concat(frames, ignore_index=True)


def build_suspended() -> None:
    raw_dir = Path(".data/raw/ricequant/cn_cs_suspended_1d")
    raw_df = _load_year_partitions(raw_dir)
    raw_df = raw_df.copy()
    raw_df["suspended"] = 1
    print(f"[suspended] rows={len(raw_df)} cols={list(raw_df.columns)}")

    convert(
        raw_df=raw_df,
        matrix_name="ricequant_cn_eq_stock_quote_1d_suspended",
        form="OTV",
        fields_spec={
            "date_col": "date",
            "symbol_col": "secu_code",
            "field": "suspended",
        },
        md_meta={
            "matrix_source": "ricequant.cn_cs_suspended_1d — suspended flag",
            "transform_desc": "OTV: 停牌日 value=1, 非停牌日 NaN (raw 仅含停牌记录)",
            "raw_path": ".data/raw/ricequant/cn_cs_suspended_1d/",
            "raw_fields": ["date", "secu_code"],
            "extract_snippet": "load year partitions → suspended=1 → pivot",
            "scope": "A 股全市场",
            "frequency": "1d",
            "adjusted": "不复权",
            "known_limitations": [
                "raw 仅含停牌行, 非停牌为 NaN (Mask rule='eq' value=1 命中停牌)",
            ],
            "initialized_by": "panyue",
            "initialized_at": datetime.now(UTC).date().isoformat(),
            "update_reason": "初始化 — bf_behavioral_finance mask 依赖",
        },
        user="panyue",
    )


def build_limit_hit() -> None:
    raise RuntimeError(
        "ricequant_cn_eq_stock_quote_1d_limit_hit 已撤回并删除；"
        "涨跌停/一字板逻辑必须在 factor/strategy 消费端基于 "
        "close/open/high/low/limit_up/limit_down/volume 原始字段 matrix 显式实现。"
    )


if __name__ == "__main__":
    print("=== building ricequant_cn_eq_stock_quote_1d_suspended ===")
    build_suspended()
    print("=== skipped ricequant_cn_eq_stock_quote_1d_limit_hit ===")
    print("该 matrix 已撤回并删除；不得在 matrix 层隐藏一字板/涨跌停业务判断。")
    print("done.")
