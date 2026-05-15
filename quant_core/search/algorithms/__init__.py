"""quant_core.search.algorithms — 搜索算法子包.

D4 起步只实现 GridSearch (最朴素笛卡尔全枚举).
后续 D5+ 按需求扩展 RandomSearch / Bayesian / Hyperband, 接口契约保持:
    .iterate(space: SearchSpace) -> Iterable[SearchPoint]
"""

from quant_core.search.algorithms.grid import GridSearch

__all__ = ["GridSearch"]
