"""strategy templates — 新建策略的骨架模板

DEFAULT_TEMPLATE 是 StrategyBase 风格的默认骨架, 用于 strategy-construct skill
新建研究策略时的初始代码.

★ 字段定义实现详见 quant_core/strategy/strategy_base.py (StrategyBase / StrategyMetadata).
  strategy.py 只通过 quant_core.strategy 公开入口导入这些符号.

P5: research 路径下骨架来自这里; standard 入库后骨架不再可见 (代码即事实)。
"""

from __future__ import annotations


DEFAULT_TEMPLATE = '''"""
Strategy: {strategy_code}
SPEC: (see SPEC.md)
"""

from __future__ import annotations

from rqalpha.apis import history_bars, order_target_percent, update_universe

from quant_core.strategy import StrategyBase


class Strategy(StrategyBase):
    strategy_code = "{strategy_code}"
    strategy_name = "{strategy_name}"
    author = "{author}"
    version = "{version}"
    category = "{category}"
    market = "{market}"
    frequency = "{frequency}"
    description = "{description}"
    origin = "{origin}"
    tags = {{
        "horizon": "{horizon}",
        "asset": "{asset}",
        "turnover": "{turnover}",
    }}

    def prepare(self, context: dict) -> None:
        """rqalpha 启动前的数据准备 (由 StrategyRunner 调用).

        在这里加载因子数据、预计算信号、构建 universe 等。
        结果存到 self._xxx 属性, handle_bar 通过 self 访问。

        context["spec_params"] 含 SPEC 提取的 dates/cash/benchmark/universe 等。
        """
        # spec = context["spec_params"]
        # self._universe_obids = spec.get("universe", [])
        pass

    def init(self, context):
        """rqalpha 初始化 (一次性)."""
        context.last_rebal_month = None

    def handle_bar(self, context, bar_dict):
        """每根 K 线触发 — 实现 SPEC §3 信号逻辑 + §7 集成."""
        # TODO: implement signal computation + order execution
        pass
'''


def render_default_template(
    *,
    strategy_code: str,
    strategy_name: str,
    author: str,
    category: str,
    market: str,
    frequency: str,
    description: str,
    version: str = "0.1.0",
    origin: str = "research_replication",
    horizon: str = "M",
    asset: str = "stock",
    turnover: str = "mid",
) -> str:
    """渲染 DEFAULT_TEMPLATE 为具体策略骨架代码."""
    return DEFAULT_TEMPLATE.format(
        strategy_code=strategy_code,
        strategy_name=strategy_name,
        author=author,
        version=version,
        category=category,
        market=market,
        frequency=frequency,
        description=description,
        origin=origin,
        horizon=horizon,
        asset=asset,
        turnover=turnover,
    )
