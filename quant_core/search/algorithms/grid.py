"""quant_core.search.algorithms.grid — 笛卡尔全枚举搜索.

接口契约 (供 D5+ 替换为 RandomSearch / Bayesian / Hyperband):
    iterate(space: SearchSpace) -> Iterable[SearchPoint]
"""

from __future__ import annotations

from itertools import product
from typing import Any, Iterable

from quant_core.search.space import SearchPoint, SearchSpace


class GridSearch:
    """笛卡尔积枚举每一个 (axis -> value) 组合.

    用法:
        for point in GridSearch().iterate(space):
            ...

    边界:
    - 空 space (axes=()) → 单点 SearchPoint(params={}), 与 SearchSpace.cardinality()=1 一致
    - 不做去重 (假设 catalog 已声明的 search_bounds 内值唯一)
    """

    def iterate(self, space: SearchSpace) -> Iterable[SearchPoint]:
        if not space.axes:
            yield SearchPoint(params={})
            return
        all_values = [axis.values for axis in space.axes]
        for combo in product(*all_values):
            params: dict[str, dict[str, Any]] = {}
            for axis, value in zip(space.axes, combo):
                params.setdefault(axis.operator, {})[axis.param] = value
            yield SearchPoint(params=params)
