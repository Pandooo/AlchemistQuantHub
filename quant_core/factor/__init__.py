"""quant_core.factor — Factor DAG + BaseFactor 双引入 + 公式算子库

公开接口:
- Factor: DAG 风格基类 (米筐 RQFactor 借鉴)
- execute_factor: 统一执行入口
- BaseFactor: CQ 风格类 (legacy, 兼容 jupyter notebook 形态)
- to_dag / to_basefactor: 双向 convert
"""

from quant_core.factor.core import Factor
from quant_core.factor.execute import execute_factor
from quant_core.factor.legacy import BaseFactor, Dependency
from quant_core.factor.convert import to_dag, to_basefactor

__all__ = ["Factor", "execute_factor", "BaseFactor", "Dependency", "to_dag", "to_basefactor"]
