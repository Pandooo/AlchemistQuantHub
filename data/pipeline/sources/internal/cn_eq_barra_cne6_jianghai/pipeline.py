"""BARRA CNE6 Pipeline 编排 — 计算型管线。

四阶段:
  1. fetch:     扫描上游数据可用性 → UpstreamSpec
  2. recognize: 根据用户参数生成待计算计划 → ComputePlan
  3. structure: 实际计算 (descriptors → preprocessing → WLS → 协方差/特质风险) → records
  4. store:     按年写 parquet/npz → .cache/internal/cn_eq_barra_cne6_jianghai/

与归档的关系: 算法 SPEC 同步自 .archive/strategies/barra_cne6_guojun/v3_*,
              本管线为应用层独立实现 (gild_wind 数据源 + 日频输出)。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from data.pipeline.base.pipeline import BasePipeline
from data.pipeline.sources.internal.cn_eq_barra_cne6_jianghai.fetcher import BarraFetcher
from data.pipeline.sources.internal.cn_eq_barra_cne6_jianghai.recognizer import BarraRecognizer
from data.pipeline.sources.internal.cn_eq_barra_cne6_jianghai.storage import BarraStorage
from data.pipeline.sources.internal.cn_eq_barra_cne6_jianghai.structurer import BarraStructurer


def _load_config() -> dict[str, Any]:
    cfg_path = Path(__file__).parent / "config.yaml"
    return yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}


class BarraPipeline(BasePipeline):
    source_name = "cn_eq_barra_cne6_jianghai"

    def __init__(self) -> None:
        super().__init__(self.source_name)
        cfg = _load_config()
        self.fetcher = BarraFetcher(config=cfg)
        self.recognizer = BarraRecognizer(config=cfg)
        self.structurer = BarraStructurer(config=cfg)
        self.storage = BarraStorage(self.source_name, config=cfg)
