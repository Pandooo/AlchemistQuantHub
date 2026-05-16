"""quant_core.search — D4 搜索空间生成层 (起步骨架)

消费上游:
- D1 BaseFactor.semantics_signature() — 按主题圈池 (semantics_filter 维度)
- D3 catalog.yaml#parameter_index — 按算子枚举参数搜索点

下游 (D5+):
- D5 ModelSearchRunner — 把 SearchPoint 翻译成 BaseFactor 子类 + 跑 FactorRunner
- D6 因子评估卡片 — 把搜索结果按主题归并 + 计算增量 IC

边界 (P1):
本模块只生成搜索点 + 编排, 不执行回测. 评估回调 (Evaluator) 由 D5+ 注入.

参见: quant_core/search/README.md
"""

from quant_core.search.algorithms.grid import GridSearch
from quant_core.search.runner import Evaluator, SearchResult, SearchRunner
from quant_core.search.space import ParameterAxis, SearchPoint, SearchSpace

__all__ = [
    "ParameterAxis",
    "SearchPoint",
    "SearchSpace",
    "GridSearch",
    "SearchRunner",
    "SearchResult",
    "Evaluator",
]
