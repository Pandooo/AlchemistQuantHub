"""MC-JEPA (arXiv:2611.13572) 标准 BaseFactor 消费入口 (SPEC.6)。

严格遵守 P0 / P3 / P5 架构约束:
  - 仅从 `quant_core.factor` 导入 BaseFactor / Dependency;
  - 训练与 1 分钟表征推理离线完成 (见 `exploration/train_mc_jepa.py` 与 `probe_and_eval.py`),
    本文件 `calc()` 禁止隐式训练、禁止直读 raw;
  - 按 `close` matrix 日期与标的网格对齐离线打分文件 (`rounds/<round>/preds/<pred_file>`),
    确保 PIT 时间对齐与零前视泄漏。
"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

from quant_core.factor import BaseFactor, Dependency


def _resolve_pred_path(filename: str) -> Path:
    round_name = os.environ.get("MC_JEPA_ROUND", "r1")
    return Path(__file__).resolve().parents[1] / "rounds" / round_name / "preds" / filename


def _load_aligned_score(close: pd.DataFrame, pred_path: Path) -> pd.DataFrame:
    if not pred_path.exists():
        raise FileNotFoundError(
            f"未找到离线推理打分文件: {pred_path}。"
            "请先在云端 GPU 完成全量预训练与探针推理 (SPEC.7.4), 或设置 MC_JEPA_ROUND 指向已有轮次。"
        )
    df = pd.read_parquet(pred_path)
    if {"date", "symbol", "pred"}.issubset(df.columns):
        piv = df.pivot(index="date", columns="symbol", values="pred")
        piv.index = pd.to_datetime(piv.index)
    else:
        piv = df.copy()
        piv.index = pd.to_datetime(piv.index)
    piv = piv.sort_index()
    return piv.reindex(index=close.index, columns=close.columns)


class Factor(BaseFactor):
    """主因子: MC-JEPA 冻结编码器 + 岭回归探针 20 日收益打分 (对应论文 Table 2)。"""

    factor_code = "MC_JEPA_RET20D"
    factor_name = "MC-JEPA 市场条件联合嵌入 20 日收益打分"
    author = "panyue"
    version = "0.1.1"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    origin = "research_replication"
    description = "基于 1 分钟 OHLCV 的市场条件联合嵌入自监督编码器与冻结岭回归探针，预测沪深300 成分股未来 20 日收益排序"

    dependencies = (
        Dependency(field="ricequant_cn_eq_stock_quote_1d_close", window=1),
    )

    def calc(self, data: dict[str, pd.DataFrame]) -> pd.DataFrame:
        close = data["ricequant_cn_eq_stock_quote_1d_close"]
        return _load_aligned_score(close, _resolve_pred_path("mc_jepa_ret20d_oos.parquet"))


class FactorRet5d(BaseFactor):
    """次因子: MC-JEPA 冻结编码器 + 岭回归探针 5 日收益打分 (对应论文 Table 1 Ret 5d)。"""

    factor_code = "MC_JEPA_RET5D"
    factor_name = "MC-JEPA 5 日收益岭回归打分"
    author = "panyue"
    version = "0.1.1"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    origin = "research_replication"
    description = "基于 1 分钟 OHLCV 的市场条件联合嵌入自监督编码器与冻结岭回归探针，预测 A 股未来 5 日收益排序"

    dependencies = (
        Dependency(field="ricequant_cn_eq_stock_quote_1d_close", window=1),
    )

    def calc(self, data: dict[str, pd.DataFrame]) -> pd.DataFrame:
        close = data["ricequant_cn_eq_stock_quote_1d_close"]
        return _load_aligned_score(close, _resolve_pred_path("mc_jepa_ret5d_oos.parquet"))
