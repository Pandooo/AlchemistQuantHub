"""quant_core.attribution — 业绩归因 (借鉴米筐 RQPAttr)

主入口: performance_attribute
方法:
- BrinsonBHB: 混合资产 BHB 四层分解
- BrinsonBF: 股票行业 BF
- BarraStyle: Barra 风格归因 (5+ 风格因子)
- 多期联接算法 (闭包: Σ各期 ≈ 累积主动收益, 容差 1bps)
"""
from quant_core.attribution.core import performance_attribute
__all__ = ["performance_attribute"]
