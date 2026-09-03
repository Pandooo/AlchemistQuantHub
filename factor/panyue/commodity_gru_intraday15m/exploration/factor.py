from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency, FactorArtifactResponse
from quant_core.factor import MAD_WINSORIZE_3SIGMA, STANDARDIZE_RANK


FACTOR_CODE = "COMMODITY_GRU_INTRADAY15M"
FACTOR_NAME = "商品期货15m动态日内GRU截面因子"
VERSION = "0.2.0-r2"


def _project_dir() -> Path:
    return Path(__file__).resolve().parents[1]


def _round_dir() -> Path:
    import os

    return _project_dir() / "rounds" / os.environ.get("AQH_COMMODITY_GRU_ROUND", "r2")


def _score_path(year: int) -> Path:
    return _round_dir() / "results" / f"score_{int(year)}.parquet"


_SCORE_CACHE: dict[int, pd.DataFrame] = {}


def _load_score(year: int) -> pd.DataFrame | None:
    year = int(year)
    if year in _SCORE_CACHE:
        return _SCORE_CACHE[year]
    path = _score_path(year)
    if not path.exists():
        return None
    score = pd.read_parquet(path)
    score.index = pd.to_datetime(score.index)
    _SCORE_CACHE[year] = score
    return score


def _plan_years() -> list[dict]:
    rows = []
    for year in range(2020, 2026):
        rows.append(
            {
                "infer_year": year,
                "checkpoint_asof_year": year - 1,
                "train_start": f"{year - 10}-01-01",
                "train_end": f"{year - 1}-12-31",
                "infer_start": f"{year}-01-01",
                "infer_end": f"{year}-12-31",
                "note": "2025 只推理；加载 asof_year=2024 checkpoint" if year == 2025 else "OOS inference",
            }
        )
    return rows


# Artifact commands:
#   plan:2020-2025       report annual train/infer tasks; no score calculation.
#   build-pack:2010-2025 run exploration/train.py build-pack --round r2 externally.
#   train-asof:2019-2024 train r2 checkpoints by information-set cutoff year, seeds 0-4 in parallel.
#   infer:2020-2025      export annual OOS score parquet through 2025 with seeds 0-4 ensemble.
class Factor(BaseFactor):
    factor_code = FACTOR_CODE
    factor_name = FACTOR_NAME
    author = "panyue"
    version = VERSION
    category = "other"
    market = "cn_fut"
    frequency = "D"
    description = "Commodity futures dynamic 15m-bar GRU alpha/risk model score; r2 adjusted continuous prices, 10D label, annual OOS inference through 2025."
    origin = "self_built"

    dependencies = (
        # Placeholder context dependency for standard runner date/symbol alignment.
        # calc() only reads exported annual score artifacts; it does not train or read raw.
        Dependency("ricequant_cn_fut_dominant_quote_1d_close", window=1),
    )
    post_processing = (
        MAD_WINSORIZE_3SIGMA,
        STANDARDIZE_RANK,
    )

    def handle_artifacts(self, request):
        commands = request.commands or {}
        if any(k in commands for k in ("plan", "build-pack", "train", "infer")):
            return FactorArtifactResponse(
                skip_score=True,
                message=(
                    "商品15m GRU artifact 需显式调用 exploration/train.py；calc() 不隐式训练。"
                    "r2 模型使用换月复权主连、T+2 主力切换、两条价差特征、10D 标签。"
                    "模型为 3 alpha + 3 risk，score=alpha_mean；最后训练 checkpoint 是 asof_year=2024，用于 2025 推理；不训练 asof_year=2025/2026。"
                ),
                metrics={
                    "factor_code": FACTOR_CODE,
                    "model_architecture": "commodity_masked_gru_alpha_risk",
                    "alpha_heads": 3,
                    "risk_heads": 3,
                    "score_output": "alpha_factors.mean(dim=1)",
                    "accepted_commands": ["plan:2020-2025", "build-pack:2010-2025", "train-asof:2019-2024", "infer:2020-2025"],
                    "annual_tasks": _plan_years(),
                    "entrypoints": {
                        "plan": "python exploration/train.py plan --years 2020-2025",
                        "build_pack": "python exploration/train.py build-pack --round r2 --start 2010-01-01 --end 2025-12-31",
                        "train": "AQH_COMMODITY_GRU_ALLOW_TRAINING=1 python exploration/train.py train --round r2 --asof-years 2019-2024 --seeds 0,1,2,3,4 --parallel-seeds 5",
                        "infer": "python exploration/train.py infer --round r2 --years 2020-2025 --seeds 0,1,2,3,4",
                    },
                    "score_dir": str(_round_dir() / "results"),
                },
            )
        return None

    def calc(self, data):
        frame = next(iter(data.values()))
        current_t = pd.Timestamp(frame.index[-1]).normalize()
        out = pd.Series(np.nan, index=frame.columns, dtype=float)
        score = _load_score(current_t.year)
        if score is None or current_t not in score.index:
            return out
        row = score.loc[current_t]
        common = out.index.intersection(row.index)
        out.loc[common] = row.loc[common].astype(float)
        return out
