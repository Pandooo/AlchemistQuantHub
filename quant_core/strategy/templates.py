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

import pandas as pd
from rqalpha.apis import history_bars, order_target_percent, update_universe

from quant_core.data.adapter import MatrixAdapter   # ★ 仅 prepare() 内调用; handle_bar 禁用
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
        """rqalpha event loop **启动前** 由 StrategyRunner 调用一次.

        ★ MatrixAdapter 的唯一合法落点 — 把所需 matrix 一次性加载到 self._xxx panel,
          handle_bar 时按 self._xxx.loc[context.now] 切片消费 (PIT 安全).
          禁用: pd.read_parquet (跳过 PIT 切片) / 全区间排名 (泄漏未来).

        context["spec_params"] 含 SPEC 提取的 dates / cash / benchmark / universe / constraints.
        context.get("matrix_root") 缺省 ".data/matrix".
        """
        spec = context["spec_params"]
        matrix_root = context.get("matrix_root") or ".data/matrix"
        ma = MatrixAdapter(matrix_root)

        # ── 行情类 (ann==biz, dense 日频) — load_panel ──
        # self._close = ma.load_panel("ricequant_cn_eq_stock_quote_1d_close",
        #                             start=spec.get("start_date"), end=spec.get("end_date"))

        # ── 财务/事件类 (PIT 双 index) — load_state_panel 自动 ann_date<=T groupby biz_date.last ──
        # calendar = pd.bdate_range(spec.get("start_date"), spec.get("end_date"))
        # self._np_ttm = ma.load_state_panel("ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm",
        #                                    calendar=calendar)

        # ── 静态宽表 — get_matrix ──
        # self._listed = ma.get_matrix("ricequant_cn_cs_basicinfo_listed_date")

        # ── universe / 标量参数 ──
        # self._universe_obids = spec.get("universe", [])
        pass

    def init(self, context):
        """rqalpha 初始化 (一次性, 禁访问外部数据 — 数据加载在 prepare)."""
        context.last_rebal_month = None

    def handle_bar(self, context, bar_dict):
        """每根 K 线触发 — 实现 SPEC.4 信号逻辑 + SPEC.7 集成.

        ★ 禁用 MatrixAdapter / pd.read_parquet — 历史窗口走 history_bars,
          prepare 预存的 panel 走 self._xxx.loc[context.now] 截面切片.

        ★ universe 对齐 — 下单前一律走 self.filter_tradable(selected):
          - 自动 .SZ/.SH → .XSHE/.XSHG (rqalpha order_book_id)
          - 自动剔除 MatrixDataSource 行情 matrix 无列的标的 (退市/数据缺口)
          省去对 order_target_percent 套 try/except 的兼容性补丁.

          例:
            selected = self.filter_tradable(selected)
            if not selected:
                return
            w = 1.0 / len(selected)
            for obid in selected:
                order_target_percent(obid, w)
        """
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
