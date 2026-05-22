"""StrategyBase — class-based RQAlphaPlus 策略基类.

风格 (方法签名对齐 rqalpha 约定函数):
    class MyStrategy(StrategyBase):
        strategy_code = "MY_STRAT_V1"
        strategy_name = "示例策略"
        author = "panyue"
        version = "0.1.0"
        category = "active"
        market = "CN_STOCK"
        frequency = "D"

        def prepare(self, context):
            # rqalpha 启动前的数据准备 (加载因子值 / universe 等)
            self._factor_data = load_factor(...)

        def init(self, context):
            context.fired = False

        def handle_bar(self, context, bar_dict):
            if not context.fired:
                order_percent("000001.XSHE", 1)
                context.fired = True

跑回测 (StrategyRunner 编排):
    from quant_core.strategy import StrategyRunner
    result = StrategyRunner().run(MyStrategy, spec_md_path="SPEC.md")

或一行起 (便捷入口):
    result = MyStrategy().run(start_date=..., end_date=..., initial_cash=...)

设计原则:
- **本类 0 数据耦合**: 不 import 任何数据层模块, 策略代码本身不感知 matrix / parquet
- **方法签名对齐 rqalpha**: context 是 rqalpha 注入的 StrategyContext
- **prepare() 在 rqalpha 之前**: StrategyRunner 调 prepare() 做数据准备,
  策略把结果存 self._xxx 供 handle_bar 消费
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


@dataclass(frozen=True)
class StrategyMetadata:
    """策略元数据快照 (序列化用, 对标 FactorMetadata)."""

    strategy_code: str
    strategy_name: str
    author: str
    version: str
    category: str
    market: str
    frequency: str
    description: str
    origin: str = "research_replication"


class StrategyBase:
    """class-based 策略基类.

    子类至少要覆盖 handle_bar; init / before_trading / after_trading / open_auction 按需.
    所有方法签名与 rqalpha 约定函数对齐.
    """

    # ---- 元数据 (8 字段, 对标 BaseFactor) ----------------------------
    strategy_code: str = ""
    strategy_name: str = ""
    author: str = ""
    version: str = ""
    category: str = ""
    market: str = ""
    frequency: str = ""
    description: str = ""
    origin: str = "research_replication"

    tags: dict[str, Any] = {}

    # ---- 数据准备 hook -----------------------------------------------
    def prepare(self, context: dict) -> None:
        """rqalpha 启动前的数据准备 (由 StrategyRunner 调用).

        run.py 过去做的事情 (加载 universe / 预算因子值 / 构造注入参数)
        全部移到这里。计算结果存储到 self._xxx 属性, handle_bar 通过 self 访问。

        Args:
            context: dict, 键包括:
                - spec_params: dict (SPEC 提取的 dates/cash/benchmark/universe/constraints)
                - matrix_root: str (matrix 根目录)
        """

    # ---- rqalpha 约定函数 ------------------------------------------
    def init(self, context) -> None:
        """初始化, 一次性. rqalpha 跑回测前会调一次, 在这里设置 universe / 参数 / scheduler."""

    def before_trading(self, context) -> None:
        """每日开盘前 (可选)."""

    def open_auction(self, context, bar_dict) -> None:
        """集合竞价阶段 (可选, 仅 1d 默认开启时有意义)."""

    def handle_bar(self, context, bar_dict) -> None:
        """每根 K 线触发, 子类必须实现."""
        raise NotImplementedError(
            f"{self.__class__.__name__} 必须实现 handle_bar(self, context, bar_dict)"
        )

    def handle_tick(self, context, tick) -> None:
        """tick 级 (可选, 仅 tick 回测使用)."""

    def after_trading(self, context) -> None:
        """每日收盘后 (可选)."""

    # ---- 元数据访问 --------------------------------------------------
    @classmethod
    def metadata(cls) -> StrategyMetadata:
        return StrategyMetadata(
            strategy_code=cls.strategy_code,
            strategy_name=cls.strategy_name,
            author=cls.author,
            version=cls.version,
            category=cls.category,
            market=cls.market,
            frequency=cls.frequency,
            description=cls.description,
            origin=cls.origin,
        )

    # ---- 通用工具 (兼容性兜底, 不感知数据层) -----------------------
    @staticmethod
    def filter_tradable(symbols: Iterable[str]) -> list[str]:
        """将策略 selected 列表标准化为 "rqalpha 当下可交易的 obid 列表".

        做两件事 (避免策略代码再写 try/except 包 order_target_percent):
        1. **代码标准化** — 项目 ``.SZ/.SH`` / 纯数字 secucode → rqalpha ``.XSHE/.XSHG``
           (复用 ``quant_core.data.rqalpha_bridge.to_obid``, 优先 ``rqdatac.id_convert``)
        2. **可交易筛选** — 调 ``rqalpha.apis.instruments(obid)``, ``None`` 即过滤掉

        典型用法 (handle_bar 内):
            selected = self.filter_tradable(selected)
            if not selected:
                return
            w = 1.0 / len(selected)
            for obid in selected:
                order_target_percent(obid, w)

        排除原因 (常见):
        - secucode 在财务/股本 matrix 有数据但在行情 matrix (close) 无列
        - 早于回测 calendar 起点退市 / 长期停牌 / 数据缺口

        必须在 rqalpha 执行阶段 (before_trading / handle_bar 等) 调用 — 依赖 Environment.
        """
        from rqalpha.apis import instruments as _instruments  # type: ignore

        from quant_core.data.rqalpha_bridge.field_mapping import to_obid

        out: list[str] = []
        for s in symbols:
            obid = to_obid(s)
            if obid and _instruments(obid) is not None:
                out.append(obid)
        return out

    # ---- 便捷入口 --------------------------------------------------
    def run(self, **kwargs):
        """一行起回测. 等价 StrategyRunner().run(type(self), **kwargs)."""
        from quant_core.strategy.runner import StrategyRunner

        return StrategyRunner().run(type(self), **kwargs)
