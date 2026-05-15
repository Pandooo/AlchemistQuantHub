"""quant_core.scorer — 资产打分器 (★ v5.1 广义化)

统计评分 (函数):
- ic_score / ir_score / grouping_test

资产打分器 (类, 输入特征 → 输出资产排名):
- LinearScorer (线性回归 / 多因子合成)
- NNScorer (神经网络, 深度因子合成)
- TreeScorer (XGBoost / LightGBM)
- CombineScorer (多因子组合, 加权 / 因子收益模型)

NN/Tree 在 M2 实现 (依赖 ml extras: torch / lightgbm / xgboost)
"""

# 子模块依赖差异化: ic_score/ir_score/grouping/scorer 类需 numpy+scipy+sklearn, transform
# 仅需 pandas. 用 try/except 让 package 顶层 import 在依赖部分缺失时仍可加载已可用子模块.
try:
    from quant_core.scorer.ic_scorer import ic_score
    from quant_core.scorer.ir_scorer import ir_score
    from quant_core.scorer.grouping_scorer import grouping_test
    from quant_core.scorer.linear_scorer import LinearScorer
    from quant_core.scorer.nn_scorer import NNScorer
    from quant_core.scorer.tree_scorer import TreeScorer
    from quant_core.scorer.combine_scorer import CombineScorer
except ImportError:  # numpy/scipy/sklearn 缺失场景, 重 ML 类不可用但 transform 仍能用
    pass

try:
    from quant_core.scorer.transform import transform, zscore_transform, rank_transform
except ImportError:  # pandas 缺失场景
    pass

__all__ = [
    "ic_score", "ir_score", "grouping_test",
    "LinearScorer", "NNScorer", "TreeScorer", "CombineScorer",
    "transform", "zscore_transform", "rank_transform",
]
