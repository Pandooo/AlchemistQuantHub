"""
Factor: FACTORGCL_SW2
SPEC: factor/panyue/factorgcl_research/SPEC.md (v0.2.0)

Artifact commands:
  None by default (inference_only 离线 GPU 训练产物).
  环境变量:
    FACTORGCL_ROUND : 轮次目录名 (默认 "r1", 对应 rounds/<round>/preds/oos_ensemble.parquet)
    FACTORGCL_HEAD  : 预测周期头 (默认 "20d", 可选 "1d" / "5d" / "10d" / "20d")
    FACTORGCL_SCORE_PATH : 显式覆写离线集成打分 parquet 路径 (仅限测试/审计指定)
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency

_PROJECT_DIR = Path(__file__).resolve().parents[1]
_VALID_HEADS = ("1d", "5d", "10d", "20d")


class Factor(BaseFactor):
    factor_code = "FACTORGCL_SW2"
    factor_name = "FactorGCL 级联残差超图因子 (申万二级行业先验)"
    author = "panyue"
    version = "0.2.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    origin = "research_replication"
    description = (
        "以申万二级行业 PIT 先验构建超图剥离行业共性，经级联残差超图与"
        "跨期残差对比学习挖掘隐因子与个股 Alpha，输出多周期预测截面打分"
    )

    # 使用收盘价日历与股票列对齐当 bar 截面 (离线训练已完成可投过滤与五种子截面秩集成)
    dependencies = (
        Dependency("ricequant_cn_eq_stock_quote_1d_close", window=1),
    )

    masks = ()
    post_processing = ()

    _score_cache: dict[tuple[str, str], pd.DataFrame] = {}

    @classmethod
    def _resolve_score_panel(cls) -> pd.DataFrame:
        head = os.environ.get("FACTORGCL_HEAD", "20d").strip().lower()
        if head not in _VALID_HEADS:
            raise ValueError(f"FACTORGCL_HEAD 非法: {head!r} (可选 {_VALID_HEADS})")

        override = os.environ.get("FACTORGCL_SCORE_PATH", "").strip()
        if override:
            score_path = Path(override)
        else:
            round_name = os.environ.get("FACTORGCL_ROUND", "r1").strip() or "r1"
            score_path = _PROJECT_DIR / "rounds" / round_name / "preds" / "oos_ensemble.parquet"

        key = (str(score_path.resolve()), head)
        cached = cls._score_cache.get(key)
        if cached is not None:
            return cached

        if not score_path.exists():
            raise FileNotFoundError(
                f"未找到 FactorGCL 离线集成打分产物: {score_path}。"
                "请先完成 GPU 训练、推理与五种子集成 (train_r1.py ensemble)。"
            )

        col = f"pred_{head}"
        raw = pd.read_parquet(score_path, columns=["date", "symbol", col])
        raw["date"] = pd.to_datetime(raw["date"])
        panel = raw.pivot(index="date", columns="symbol", values=col).sort_index()
        panel = panel.astype(np.float64)
        cls._score_cache[key] = panel
        return panel

    def calc(self, data: dict, *, data_meta=None) -> pd.Series:
        close = data["ricequant_cn_eq_stock_quote_1d_close"]
        bar_date = pd.Timestamp(close.index[-1])
        symbols = close.columns

        panel = self._resolve_score_panel()
        if bar_date not in panel.index:
            return pd.Series(np.nan, index=symbols, dtype=np.float64)

        row = panel.loc[bar_date]
        return row.reindex(symbols).astype(np.float64)
