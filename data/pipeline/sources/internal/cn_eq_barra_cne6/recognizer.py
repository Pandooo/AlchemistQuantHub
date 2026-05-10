"""BARRA CNE6 Recognizer — 根据上游可用性 + 用户参数, 生成按年的待计算计划。

数据集:
  - factor_exposure: 20 个因子, 每个因子按年分文件 (factor_exposure/{name}/{year}.parquet)
  - factor_returns: 按年分文件 ({year}.parquet)
  - residuals: 按年分文件
  - regression_stats: 按年分文件 (r2_uc/{year}.parquet)
  - factor_covariance: 按年分文件 (cov_matrices/{year}.npz, factor_vol/{year}.parquet, vra_lambda/{year}.parquet)
  - specific_risk: 按年分文件 (specific_vol/{year}.parquet, vra_lambda_s/{year}.parquet)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from common.cache_path import CACHE_ROOT
from data.pipeline.base.recognizer import BaseRecognizer
from data.pipeline.sources.internal.cn_eq_barra_cne6.fetcher import UpstreamSpec
from data.pipeline.sources.internal.cn_eq_barra_cne6._algos.algo_config import (
    STYLE_DESCRIPTORS,
)


CACHE_BARRA = CACHE_ROOT / "internal" / "cn_eq_barra_cne6"

# 数据集声明: name -> (relative_subdir, file_pattern, factor_split)
DATASETS = {
    "factor_exposure": {
        "subdir": "factor_exposure",
        "factor_split": True,           # 每个因子一个子目录
        "factors": list(STYLE_DESCRIPTORS.keys()),
        "format": "parquet",
    },
    "factor_returns": {
        "subdir": "factor_returns",
        "factor_split": False,
        "format": "parquet",
    },
    "residuals": {
        "subdir": "residuals",
        "factor_split": False,
        "format": "parquet",
    },
    "regression_stats": {
        "subdir": "regression_stats/r2_uc",
        "factor_split": False,
        "format": "parquet",
    },
    "factor_covariance": {
        "subdir": "factor_covariance",
        "factor_split": False,
        "subfiles": ["cov_matrices.npz", "factor_vol.parquet", "vra_lambda.parquet"],
        "format": "mixed",
    },
    "specific_risk": {
        "subdir": "specific_risk",
        "factor_split": False,
        "subfiles": ["specific_vol.parquet", "vra_lambda_s.parquet"],
        "format": "parquet",
    },
}


@dataclass
class ComputePlan:
    """待计算计划: 哪些数据集 + 哪些年份需要计算。"""
    upstream: UpstreamSpec
    target_years: list[int] = field(default_factory=list)
    """本次计算覆盖的最终输出年份。"""

    data_load_min_year: int = 0
    """需加载原始数据的最小年份 (含 LTRSTR 4 年前置数据)。"""

    datasets_to_run: dict[str, list[int]] = field(default_factory=dict)
    """{dataset: [year, ...]} — 每个数据集需要新算的年份。"""

    skipped: dict[str, list[int]] = field(default_factory=dict)
    """{dataset: [year, ...]} — 已存在跳过的年份。"""


# LTRSTR 窗口 1040 日 ≈ 4 年; 加上滞后 273 日预留 5 年
PREHEAT_YEARS = 5

# S3 修复: 全期一次性加载, universe 跨年列集一致.
# 设为 True 时忽略 PREHEAT_YEARS 裁剪, 直接用 upstream.coverage_min_year.
UNIFIED_UNIVERSE = True


def _existing_years_for_dataset(dataset: str) -> set[int]:
    """检查某数据集已存在的年份。"""
    cfg = DATASETS[dataset]
    subdir = CACHE_BARRA / cfg["subdir"]

    if cfg.get("factor_split"):
        # factor_exposure/<factor>/<year>.parquet
        # 取所有因子都齐全的年份才算"已存在"
        if not subdir.exists():
            return set()
        per_factor_years = []
        for factor in cfg["factors"]:
            f_dir = subdir / factor
            if not f_dir.exists():
                return set()  # 任一因子缺失视为整体缺失
            yrs = {int(p.stem) for p in f_dir.glob("*.parquet") if p.stem.isdigit()}
            per_factor_years.append(yrs)
        if not per_factor_years:
            return set()
        return set.intersection(*per_factor_years)

    if "subfiles" in cfg:
        # factor_covariance/{cov_matrices,factor_vol,vra_lambda}/<year>.<ext>
        if not subdir.exists():
            return set()
        per_sub_years = []
        for sub in cfg["subfiles"]:
            sub_name = sub.rsplit(".", 1)[0]
            sub_dir = subdir / sub_name
            if not sub_dir.exists():
                return set()
            yrs = {int(p.stem) for p in sub_dir.iterdir()
                   if p.is_file() and p.stem.isdigit()}
            per_sub_years.append(yrs)
        if not per_sub_years:
            return set()
        return set.intersection(*per_sub_years)

    # factor_returns/<year>.parquet 等扁平结构
    if not subdir.exists():
        return set()
    return {int(p.stem) for p in subdir.glob("*.parquet") if p.stem.isdigit()}


class BarraRecognizer(BaseRecognizer):

    def recognize(self, raw_data: Any, **kwargs: Any) -> ComputePlan:
        """
        :param raw_data: UpstreamSpec from fetcher
        :param years: list[int] | None — 用户请求的目标年份, None=全量
        :param datasets: list[str] | None — 用户请求的数据集, None=全量
        :param force: bool — 强制重算, 忽略已存在
        """
        upstream: UpstreamSpec = raw_data
        years_filter: list[int] | None = kwargs.get("years")
        datasets_filter: list[str] | None = kwargs.get("datasets")
        force: bool = kwargs.get("force", False)

        # 解析目标年份
        if years_filter:
            target_years = sorted(set(years_filter))
            invalid = [y for y in target_years
                       if y < upstream.coverage_min_year or y > upstream.coverage_max_year]
            if invalid:
                raise ValueError(
                    f"年份 {invalid} 超出上游可用范围 "
                    f"[{upstream.coverage_min_year}, {upstream.coverage_max_year}]"
                )
        else:
            target_years = list(range(upstream.coverage_min_year,
                                      upstream.coverage_max_year + 1))

        # 数据加载范围: UNIFIED_UNIVERSE=True 时始终从 upstream 起始年加载
        # (保证跨批次 all_stocks 列集一致, 避免分段扩缩导致的列集漂移)
        if UNIFIED_UNIVERSE:
            data_load_min = upstream.coverage_min_year
        else:
            data_load_min = max(upstream.coverage_min_year,
                                min(target_years) - PREHEAT_YEARS)

        # 解析目标数据集
        if datasets_filter:
            invalid_ds = [d for d in datasets_filter if d not in DATASETS]
            if invalid_ds:
                raise ValueError(f"未知数据集: {invalid_ds}")
            target_datasets = datasets_filter
        else:
            target_datasets = list(DATASETS.keys())

        # 计算每个数据集的待算年份
        datasets_to_run: dict[str, list[int]] = {}
        skipped: dict[str, list[int]] = {}
        for ds in target_datasets:
            existing = set() if force else _existing_years_for_dataset(ds)
            need = [y for y in target_years if y not in existing]
            skip = [y for y in target_years if y in existing]
            if need:
                datasets_to_run[ds] = need
            if skip:
                skipped[ds] = skip

        return ComputePlan(
            upstream=upstream,
            target_years=target_years,
            data_load_min_year=data_load_min,
            datasets_to_run=datasets_to_run,
            skipped=skipped,
        )
