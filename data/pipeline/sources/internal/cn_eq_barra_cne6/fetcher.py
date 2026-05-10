"""BARRA CNE6 Fetcher — 扫描上游数据源可用性, 返回可处理的年份范围。

上游数据:
  - 行情/估值/指数/行业/分红/基础: gild raw (.cache/gild/cn_eq_stock_*)
  - 财务三表 (BS/IS/CF): gild_wind (.cache/gild/cn_eq_stock_fininfo_wind/)
  - Wind 一致预期: .cache/wind/cn_eq_stock_consensus/
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from common.cache_path import CACHE_ROOT, GILD_CACHE
from data.pipeline.base.fetcher import BaseFetcher


@dataclass
class UpstreamSpec:
    """上游数据可用性规格说明。"""
    available_years: dict[str, set[int]] = field(default_factory=dict)
    """{source_key: {year, ...}}, 例如 'gild_quote': {2005, 2006, ...}."""

    coverage_min_year: int = 0
    """所有上游数据共同覆盖的最小年份。"""

    coverage_max_year: int = 0
    """所有上游数据共同覆盖的最大年份。"""


def _scan_yearly_cache(directory: Path) -> set[int]:
    """扫描按年分片的目录, 返回可用年份集合。"""
    if not directory.exists():
        return set()
    years: set[int] = set()
    for f in directory.glob("*.parquet"):
        try:
            years.add(int(f.stem))
        except ValueError:
            continue
    return years


def _scan_single_file(path: Path) -> bool:
    """检查单一文件是否存在。"""
    return path.exists() and path.is_file()


class BarraFetcher(BaseFetcher):
    """扫描上游数据源, 不真正读取数据 (避免重复 IO)。"""

    UPSTREAM_PATHS = {
        # 按年分片
        "gild_quote": GILD_CACHE / "cn_eq_stock_quote_1d",
        "gild_valuation": GILD_CACHE / "cn_eq_stock_valuation_1d",
        "gild_index_quote": GILD_CACHE / "cn_eq_index_quote",
        "gild_wind_bs_mrq": GILD_CACHE / "cn_eq_stock_fininfo_wind" / "bs" / "MRQ",
        "gild_wind_is_mrq": GILD_CACHE / "cn_eq_stock_fininfo_wind" / "is" / "MRQ",
        "gild_wind_is_ttm": GILD_CACHE / "cn_eq_stock_fininfo_wind" / "is" / "TTM",
        "gild_wind_cf_mrq": GILD_CACHE / "cn_eq_stock_fininfo_wind" / "cf" / "MRQ",
        "gild_wind_cf_ttm": GILD_CACHE / "cn_eq_stock_fininfo_wind" / "cf" / "TTM",
        "wind_consensus": CACHE_ROOT / "wind" / "cn_eq_stock_consensus",
    }

    SINGLE_FILES = {
        "gild_industry": GILD_CACHE / "cn_eq_stock_industry" / "classification.parquet",
        "gild_dividend": GILD_CACHE / "cn_eq_stock_dividinfo" / "all.parquet",
        "gild_basicinfo": GILD_CACHE / "cn_eq_stock_basicinfo" / "all.parquet",
    }

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        self.config = config or _load_config()

    def fetch(self, **kwargs: Any) -> UpstreamSpec:
        spec = UpstreamSpec()

        # 扫描按年分片的目录
        for key, path in self.UPSTREAM_PATHS.items():
            spec.available_years[key] = _scan_yearly_cache(path)

        # 检查单一文件 (元数据类)
        missing_files: list[str] = []
        for key, path in self.SINGLE_FILES.items():
            if not _scan_single_file(path):
                missing_files.append(f"{key} ({path})")

        if missing_files:
            raise FileNotFoundError(
                f"上游元数据文件缺失:\n  " + "\n  ".join(missing_files)
            )

        # 计算共同覆盖年份范围 (取所有按年分片源的交集)
        all_year_sets = [years for years in spec.available_years.values() if years]
        if not all_year_sets:
            raise FileNotFoundError("所有上游按年数据均缺失")

        common = set.intersection(*all_year_sets)
        if not common:
            # 无共同年份, 提示哪些源缺失
            min_max_per_src = {
                k: (min(v) if v else None, max(v) if v else None)
                for k, v in spec.available_years.items()
            }
            raise FileNotFoundError(
                f"上游数据无共同年份覆盖, 各源范围: {min_max_per_src}"
            )

        spec.coverage_min_year = min(common)
        spec.coverage_max_year = max(common)
        return spec


def _load_config() -> dict[str, Any]:
    cfg_path = Path(__file__).parent / "config.yaml"
    if cfg_path.exists():
        return yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    return {}
