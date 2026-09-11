"""统一交易费率 — 平台回测铁律: 单边千 1.5.

口径 (与 CLAUDE.md 费率统一铁律一致):
- **单边综合费率** ``SINGLE_SIDE_COST = 0.0015``: 买卖**对称**, 每笔按成交额 × rate 收取;
- **含税**: 印花税并入此单边费率, 不再单列卖出印花税;
- **纯比例**: 无最低佣金 (rqalpha 内置 5 元最低佣金不生效);
- 一次完整调仓 (卖出旧 + 买入新) round-trip = 2 × rate = 0.003.

注入方式 (RQAlphaPlusRunner 通过 rqalpha config 字符串引用本模块, 不直接 import):

    config["mod"]["flat_rate_cost"] = {
        "lib": "quant_core.data.rqalpha_bridge.cost",
        "enabled": True,
        "single_side_cost": 0.0015,
        "priority": 60,
    }
    config["mod"]["sys_transaction_cost"] = {"enabled": False}   # 禁用内置乘数费率模型

rqalpha 内置 ``sys_transaction_cost`` 的 stock 模型是 "佣金率 × 乘数 (双边) + 印花税 (仅卖出)",
结构上无法表达 "买卖对称固定单边费率", 故本 mod 禁用它并自行注入对称 decider;
futures 名义价值含 contract_multiplier, 不能套用 stock flat rate, 保留 rqalpha 合约费率模型.
"""

from __future__ import annotations

from rqalpha.const import INSTRUMENT_TYPE, SIDE
from rqalpha.interface import AbstractMod, AbstractTransactionCostDecider
from rqalpha.mod.rqalpha_mod_sys_transaction_cost.deciders import (
    CNFutureTransactionCostDecider,
)

# 平台统一单边综合费率 (买卖对称). 回测铁律, 见 CLAUDE.md; 事实源在 constraints.py (不依赖 rqalpha)
from quant_core.data.rqalpha_bridge.constraints import SINGLE_SIDE_COST  # noqa: E402

# rqalpha config 中引用本 mod 的 lib 字符串
FLAT_RATE_COST_MOD_LIB = "quant_core.data.rqalpha_bridge.cost"

# stock account 下按成交额比例计费的 instrument 类型 (flat rate 适用)
_STOCK_FLAT_TYPES = (
    INSTRUMENT_TYPE.CS,
    INSTRUMENT_TYPE.ETF,
    INSTRUMENT_TYPE.LOF,
    INSTRUMENT_TYPE.FUND,
    INSTRUMENT_TYPE.PUBLIC_FUND,
    INSTRUMENT_TYPE.CONVERTIBLE,
    INSTRUMENT_TYPE.REITs,
)


class FlatRateStockCostDecider(AbstractTransactionCostDecider):
    """单边对称固定费率: 买卖各按成交额 × rate 收取综合成本, 无单列印花税, 无最低佣金."""

    def __init__(self, single_side_cost: float = SINGLE_SIDE_COST) -> None:
        self.rate = float(single_side_cost)

    def get_trade_commission(self, trade) -> float:
        return abs(trade.last_price * trade.last_quantity) * self.rate

    def get_trade_tax(self, trade) -> float:  # noqa: ARG002 - 税已并入单边费率
        return 0.0

    def get_order_transaction_cost(self, order) -> float:
        return abs(order.frozen_price * order.quantity) * self.rate

    def get_transaction_cost_with_value(self, value: float, side: SIDE) -> float:  # noqa: ARG002 - 买卖对称
        return abs(value) * self.rate


class FlatRateCostMod(AbstractMod):
    """注入 FlatRateStockCostDecider, 统一所有 stock-account 品种费率; futures 保留 rqalpha 合约费率."""

    def start_up(self, env, mod_config) -> None:
        rate = float(getattr(mod_config, "single_side_cost", SINGLE_SIDE_COST))
        decider = FlatRateStockCostDecider(rate)
        for inst_type in _STOCK_FLAT_TYPES:
            env.set_transaction_cost_decider(inst_type, decider)
        # futures 名义价值含 contract_multiplier, 不套用 stock flat rate; 保留 rqalpha 合约费率
        env.set_transaction_cost_decider(
            INSTRUMENT_TYPE.FUTURE, CNFutureTransactionCostDecider(1.0)
        )

    def tear_down(self, code, exception=None) -> None:  # noqa: ARG002
        return


def load_mod() -> FlatRateCostMod:
    """rqalpha 加载 mod 的约定入口."""
    return FlatRateCostMod()
