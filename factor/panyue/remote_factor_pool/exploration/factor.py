"""远程三方因子 BaseFactor 封装。

每个远程因子 = 一个 matrix 的 passthrough:
  - 从 matrix 拿当日截面值
  - calc() 无额外计算逻辑
  - origin = "third_party_score"

使用方式:
  from factor.panyue.remote_factor_pool.exploration.factor import REMOTE_FACTORS
  # REMOTE_FACTORS 是 {factor_code: BaseFactor子类} 的字典
  # 也可单独 import 验证类: GF_RealVar, ZXJT_VOI, ...
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from quant_core.factor import BaseFactor, Dependency


BROKER_CATEGORIES = {
    "gf": "microstructure",
    "zxjt": "microstructure",
    "hy": "composite",
    "df": "composite",
    "fz": "multi_factor",
}

BROKER_NAMES = {
    "gf": "广发证券",
    "zxjt": "中信建投",
    "hy": "华源证券",
    "df": "东方证券",
    "fz": "方正证券",
}


# ── 工厂函数: 批量生成远程因子类 ────────────────────────────────────


def _make_calc(matrix_name: str):
    def calc(self, data: dict) -> pd.Series:
        return data[matrix_name].iloc[-1].dropna()
    return calc


def make_remote_factor(
    broker: str,
    factor_code: str,
    *,
    category: str = "",
    description: str = "",
    factor_name: str = "",
) -> type[BaseFactor]:
    """动态生成一个远程因子的 BaseFactor 子类。"""
    matrix_name = f"remote_{broker}_{factor_code.lower()}"
    code = f"REMOTE_{broker.upper()}_{factor_code.upper()}"
    name = factor_name or f"{broker}_{factor_code}"
    cat = category or BROKER_CATEGORIES.get(broker, "third_party")
    broker_cn = BROKER_NAMES.get(broker, broker)

    attrs = {
        "factor_code": code,
        "factor_name": name,
        "author": "panyue",
        "version": "v1",
        "category": cat,
        "market": "cn",
        "frequency": "D",
        "description": description or f"{broker_cn}远程因子: {factor_code}",
        "origin": "third_party_score",
        "dependencies": (Dependency(matrix_name, window=1),),
        "calc": _make_calc(matrix_name),
    }

    cls = type(f"Remote_{broker.upper()}_{factor_code.upper()}", (BaseFactor,), attrs)
    return cls


def load_all_remote_factors() -> dict[str, type[BaseFactor]]:
    """扫描 .data/matrix/remote_*.parquet, 为每个已存在的 matrix 生成 BaseFactor 子类。

    Returns:
        {factor_code: BaseFactor子类} 的字典, 例如 {"REMOTE_GF_REAL_VAR": <class>}
    """
    try:
        from quant_core.runtime.paths import REPO_ROOT
        matrix_dir = REPO_ROOT / ".data" / "matrix"
    except Exception:
        matrix_dir = Path(__file__).resolve().parents[4] / ".data" / "matrix"

    registry: dict[str, type[BaseFactor]] = {}
    for p in sorted(matrix_dir.glob("remote_*.parquet")):
        stem = p.stem
        parts = stem.split("_", 2)
        if len(parts) < 3:
            continue
        broker = parts[1]
        factor_code = "_".join(parts[2:])
        cls = make_remote_factor(broker, factor_code)
        registry[cls.factor_code] = cls

    return registry


REMOTE_FACTORS = load_all_remote_factors()


# ── 五家券商各一个验证因子实例 (显式类, 用于 import 和测试) ──────────


class GF_RealVar(BaseFactor):
    """广发 - 已实现波动率。"""
    factor_code = "REMOTE_GF_REAL_VAR"
    factor_name = "gf_real_var"
    author = "panyue"
    version = "v1"
    category = "volatility"
    market = "cn"
    frequency = "D"
    description = "广发高频已实现波动率因子"
    origin = "third_party_score"
    dependencies = (Dependency("remote_gf_real_var", window=1),)

    def calc(self, data):
        return data["remote_gf_real_var"].iloc[-1].dropna()


class ZXJT_VOI(BaseFactor):
    """中信建投 - Volume Order Imbalance。"""
    factor_code = "REMOTE_ZXJT_VOI"
    factor_name = "zxjt_voi"
    author = "panyue"
    version = "v1"
    category = "microstructure"
    market = "cn"
    frequency = "D"
    description = "中信建投高频 VOI 因子"
    origin = "third_party_score"
    dependencies = (Dependency("remote_zxjt_voi", window=1),)

    def calc(self, data):
        return data["remote_zxjt_voi"].iloc[-1].dropna()


class HY_ScoresV4(BaseFactor):
    """华源 - 深度学习综合打分 v4。"""
    factor_code = "REMOTE_HY_SCORES_V4"
    factor_name = "hy_scores_v4"
    author = "panyue"
    version = "v1"
    category = "composite"
    market = "cn"
    frequency = "D"
    description = "华源深度学习综合打分 v4"
    origin = "third_party_score"
    dependencies = (Dependency("remote_hy_scores_v4", window=1),)

    def calc(self, data):
        return data["remote_hy_scores_v4"].iloc[-1].dropna()


class DF_ScoresV2(BaseFactor):
    """东方 - 模型打分 v2。"""
    factor_code = "REMOTE_DF_SCORES_V2"
    factor_name = "df_scores_v2"
    author = "panyue"
    version = "v1"
    category = "composite"
    market = "cn"
    frequency = "D"
    description = "东方证券模型打分 v2"
    origin = "third_party_score"
    dependencies = (Dependency("remote_df_scores_v2", window=1),)

    def calc(self, data):
        return data["remote_df_scores_v2"].iloc[-1].dropna()


class FZ_Factor1(BaseFactor):
    """方正 - 适度冒险因子。"""
    factor_code = "REMOTE_FZ_FACTOR1"
    factor_name = "fz_factor1"
    author = "panyue"
    version = "v1"
    category = "behavioral"
    market = "cn"
    frequency = "D"
    description = "方正证券适度冒险因子"
    origin = "third_party_score"
    dependencies = (Dependency("remote_fz_factor1", window=1),)

    def calc(self, data):
        return data["remote_fz_factor1"].iloc[-1].dropna()
