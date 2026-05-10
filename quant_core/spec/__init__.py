"""quant_core.spec — SPEC schema (因子 / 策略)

提供 Python schema 类, 程序校验 SPEC.md 字段完备性。
M0 占位; M1.1 实现。
"""
from quant_core.spec.factor_spec import FactorSpec
from quant_core.spec.strategy_spec import StrategySpec
__all__ = ["FactorSpec", "StrategySpec"]
