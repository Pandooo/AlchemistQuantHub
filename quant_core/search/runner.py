"""quant_core.search.runner — SearchRunner driver (D4 骨架).

只负责"把搜索点流喂给一个评估回调", 不实际跑回测. 真正的评估器
(Evaluator) 由 D5 ModelSearchRunner / D6 因子评估卡片注入.

dry_run=True 时仅枚举搜索点 (不调用 evaluator), 用于校对搜索空间规模.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from quant_core.search.algorithms.grid import GridSearch
from quant_core.search.space import SearchPoint, SearchSpace

# Evaluator 契约: 接收 SearchPoint -> 返回任意结果 (D5+ 通常返回 metrics dict)
Evaluator = Callable[[SearchPoint], Any]


@dataclass
class SearchResult:
    point: SearchPoint
    value: Any
    error: str | None = None


@dataclass
class SearchRunner:
    """搜索流程编排器.

    - space: SearchSpace
    - algorithm: 任何带 .iterate(space)->Iterable[SearchPoint] 的对象 (默认 GridSearch)
    - evaluator: 评估回调; None 或 dry_run=True 时跳过调用
    """

    space: SearchSpace
    algorithm: Any = field(default_factory=GridSearch)
    evaluator: Evaluator | None = None

    def run(self, dry_run: bool = False) -> list[SearchResult]:
        results: list[SearchResult] = []
        for point in self.algorithm.iterate(self.space):
            if dry_run or self.evaluator is None:
                results.append(SearchResult(point=point, value=None))
                continue
            try:
                value = self.evaluator(point)
                results.append(SearchResult(point=point, value=value))
            except Exception as exc:  # noqa: BLE001 — 单点失败不阻塞批次
                results.append(SearchResult(point=point, value=None, error=str(exc)))
        return results

    def iter_points(self) -> Iterable[SearchPoint]:
        """裸枚举搜索点流 (不调用 evaluator), 供外部自行 driver."""
        return self.algorithm.iterate(self.space)
