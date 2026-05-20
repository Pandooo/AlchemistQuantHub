"""factor_standard — 标准因子数据运维管线.

类比 ricequant pipeline (数据源接入), factor_standard 是**标准因子运维入口**:
- registry.yaml 注册新因子 → pipeline.init_factor() 自动跑 FactorRunner 落 cache 第三层
- 定时增量更新 → pipeline.update_factor / update_all
- 责任分离: standard skill 只管标准包文件 + 注册 registry; cache 第三层由 pipeline 落
"""

from data.pipeline.sources.factor_standard.pipeline import FactorRunSpec, FactorStandardPipeline

__all__ = ["FactorRunSpec", "FactorStandardPipeline"]
