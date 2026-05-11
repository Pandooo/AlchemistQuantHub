"""RQAlphaPlusRunner — 用米筐 rqalpha 跑回测.

设计:
- **strategy 与数据源强隔离**: 本模块不直接 import 数据层任何东西; matrix 数据源通过 rqalpha
  Mod 的字符串 `lib` 字段在运行时延迟加载 (mod 住在 quant_core.data.rqalpha_bridge.mod)
- class-based StrategyBase 子类 → 把 init/handle_bar 等绑成闭包传给 rqalpha.run_func
- 输出 BacktestResult: NavFrame + 原生 portfolio / summary / positions / trades / raw

调用方在 run() 时传 matrix_root / 字段映射等数据合约参数, 由 mod 解析,
本 runner 不持有任何 matrix 路径常量.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Iterable, Optional

import pandas as pd

from quant_core.strategy.backtest_runner import BacktestRunner
from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.strategy_base import StrategyBase

# 数据 → rqalpha 桥接 mod 的字符串路径 (rqalpha 启动时延迟加载, 此处只是常量字符串)
_MATRIX_DATA_MOD_LIB = "quant_core.data.rqalpha_bridge.mod"


@dataclass
class BacktestResult:
    """rqalpha 回测产物 (规整后).

    - nav: NavFrame (含 sharpe/maxdd/calmar 等派生指标)
    - portfolio: rqalpha 原生组合日级 DataFrame (cash / market_value / total_value 等)
    - summary: rqalpha sys_analyser summary dict
    - positions: 日级持仓快照
    - trades: 成交记录
    - raw: rqalpha sys_analyser 原始 result_dict (无损保留)
    """

    nav: NavFrame
    portfolio: pd.DataFrame
    summary: dict[str, Any]
    positions: pd.DataFrame = field(default_factory=pd.DataFrame)
    trades: pd.DataFrame = field(default_factory=pd.DataFrame)
    raw: dict[str, Any] = field(default_factory=dict)


def _as_date_str(d) -> str:
    if isinstance(d, str):
        return d
    if isinstance(d, (datetime, date)):
        return d.strftime("%Y-%m-%d")
    return pd.Timestamp(d).strftime("%Y-%m-%d")


class RQAlphaPlusRunner(BacktestRunner):
    """米筐 rqalpha + matrix 数据的策略回测 runner.

    本类 **0 数据耦合**: 不持有 matrix 路径常量, 不 import 数据层模块.
    数据合约 (matrix_root, 字段映射, universe) 由 run() 参数透传给 rqalpha Mod 配置,
    Mod 内部加载 quant_core.data.rqalpha_bridge.MatrixDataSource.
    """

    runner_name = "rqalpha_plus"

    def __init__(self) -> None:
        try:
            import rqalpha  # noqa: F401 — 仅校验依赖
            self.rqalpha_available = True
        except ImportError as e:
            raise RuntimeError("rqalpha 未安装, 请 `uv add rqalpha`") from e

    def run(
        self,
        strategy: StrategyBase,
        *,
        start_date: str | datetime | date,
        end_date: str | datetime | date,
        initial_cash: float = 1_000_000.0,
        benchmark: Optional[str] = None,
        universe: Optional[Iterable[str]] = None,
        frequency: str = "1d",
        stock_starting_cash: Optional[float] = None,
        future_starting_cash: Optional[float] = None,
        commission_multiplier: float = 1.0,
        slippage: float = 0.0,
        log_level: str = "error",
        matrix_root: Optional[str] = None,
        stock_fields: Optional[dict[str, str]] = None,
        index_fields: Optional[dict[str, str]] = None,
        listed_date_mapping: Optional[dict] = None,
        extra_config: Optional[dict[str, Any]] = None,
        extra_mods: Optional[dict[str, dict[str, Any]]] = None,
        plot: bool = False,
    ) -> BacktestResult:
        """跑一次回测.

        Parameters
        ----------
        strategy : StrategyBase
            子类实例, 含 init / handle_bar 等方法
        start_date / end_date : 回测区间
        initial_cash : 初始资金 (stock_starting_cash/future_starting_cash 均未传时生效)
        benchmark : 基准 obid (例 "000300.XSHG"); None 不算超额
        universe : 限定加载的 obid (节省内存; None=全市场)
        matrix_root : matrix 根目录; None=用 MatrixAdapter 默认 (.data/matrix)
        stock_fields / index_fields / listed_date_mapping :
            字段合约覆盖项, 透传给 rqalpha_bridge mod; None=用 default_mapping.yaml
        extra_config : 深合并到 rqalpha config 顶层
        extra_mods : 追加/覆盖其他 mod 配置 (例 {"sys_risk": {"enabled": False}})
        plot : sys_analyser 是否出图
        """
        from rqalpha import run_func

        accounts: dict[str, float] = {}
        if stock_starting_cash is not None:
            accounts["stock"] = float(stock_starting_cash)
        if future_starting_cash is not None:
            accounts["future"] = float(future_starting_cash)
        if not accounts:
            accounts["stock"] = float(initial_cash)

        universe_list = list(universe) if universe else None
        # 基准 obid 必须在 universe 里, 否则 MatrixDataSource 拿不到
        if benchmark and universe_list is not None and benchmark not in universe_list:
            universe_list = [*universe_list, benchmark]

        config: dict[str, Any] = {
            "base": {
                "start_date": _as_date_str(start_date),
                "end_date": _as_date_str(end_date),
                "frequency": frequency,
                "accounts": accounts,
            },
            "extra": {"log_level": log_level},
            "mod": {
                "sys_analyser": {
                    "enabled": True,
                    "plot": plot,
                    "report_save_path": None,
                    "output_file": None,
                    "benchmark": benchmark,
                },
                "sys_progress": {"enabled": False},
                "sys_simulation": {
                    "enabled": True,
                    "matching_type": "current_bar",
                    "slippage": slippage,
                    "signal": False,
                    "price_limit": False,
                    "volume_limit": False,
                    "volume_percent": 1.0,
                    "inactive_limit": False,
                },
                "sys_transaction_cost": {
                    "enabled": True,
                    "stock_commission_multiplier": commission_multiplier,
                    "futures_commission_multiplier": commission_multiplier,
                },
                "matrix_data": {
                    "lib": _MATRIX_DATA_MOD_LIB,
                    "enabled": True,
                    "matrix_root": matrix_root,
                    "universe": universe_list,
                    "stock_fields": stock_fields,
                    "index_fields": index_fields,
                    "listed_date_mapping": listed_date_mapping,
                    "priority": 50,
                },
            },
        }
        if matrix_root:
            config["base"]["data_bundle_path"] = matrix_root  # 占位, 防 BaseDataSource 报错

        if extra_mods:
            for k, v in extra_mods.items():
                config["mod"].setdefault(k, {}).update(v)
        if extra_config:
            self._deep_merge(config, extra_config)

        callbacks: dict[str, Any] = {"init": _bind(strategy, "init")}
        for name in ("before_trading", "open_auction", "handle_bar", "handle_tick", "after_trading"):
            bound = _bind(strategy, name)
            if bound is not None:
                callbacks[name] = bound

        result = run_func(config=config, **callbacks)
        return self._normalize_result(result)

    @staticmethod
    def _normalize_result(result: dict[str, Any]) -> BacktestResult:
        sa = result.get("sys_analyser", {}) if isinstance(result, dict) else {}
        portfolio = sa.get("portfolio")
        if not isinstance(portfolio, pd.DataFrame):
            portfolio = pd.DataFrame()
        summary = sa.get("summary", {}) if isinstance(sa, dict) else {}
        if "unit_net_value" in portfolio.columns:
            nav_series = portfolio["unit_net_value"].copy()
            nav_series.index = pd.to_datetime(portfolio.index)
            nav_series.name = "nav"
        elif "total_value" in portfolio.columns:
            tv = portfolio["total_value"].copy()
            nav_series = tv / tv.iloc[0]
            nav_series.index = pd.to_datetime(portfolio.index)
            nav_series.name = "nav"
        else:
            nav_series = pd.Series(dtype=float, name="nav")
        benchmark_nav = None
        bp = sa.get("benchmark_portfolio")
        if isinstance(bp, pd.DataFrame) and "unit_net_value" in bp.columns:
            benchmark_nav = bp["unit_net_value"].copy()
            benchmark_nav.index = pd.to_datetime(bp.index)
        nav = NavFrame(nav=nav_series, benchmark_nav=benchmark_nav)
        positions = sa.get("stock_positions", pd.DataFrame())
        if not isinstance(positions, pd.DataFrame):
            positions = pd.DataFrame()
        trades = sa.get("trades", pd.DataFrame())
        if not isinstance(trades, pd.DataFrame):
            trades = pd.DataFrame()
        return BacktestResult(
            nav=nav,
            portfolio=portfolio,
            summary=summary if isinstance(summary, dict) else {},
            positions=positions,
            trades=trades,
            raw=sa if isinstance(sa, dict) else {},
        )

    @staticmethod
    def _deep_merge(dst: dict, src: dict) -> None:
        for k, v in src.items():
            if isinstance(v, dict) and isinstance(dst.get(k), dict):
                RQAlphaPlusRunner._deep_merge(dst[k], v)
            else:
                dst[k] = v


def _bind(strategy: StrategyBase, name: str):
    method = getattr(strategy, name, None)
    if method is None:
        return None
    base_method = getattr(StrategyBase, name, None)
    if base_method is not None and method.__func__ is base_method:
        if name not in ("init", "handle_bar"):
            return None
    if name in ("init", "before_trading", "after_trading"):
        def _wrap(context, *, _m=method):
            return _m(context)
        return _wrap
    if name == "open_auction":
        def _wrap(context, bar_dict, *, _m=method):
            return _m(context, bar_dict)
        return _wrap
    if name == "handle_bar":
        def _wrap(context, bar_dict, *, _m=method):
            return _m(context, bar_dict)
        return _wrap
    if name == "handle_tick":
        def _wrap(context, tick, *, _m=method):
            return _m(context, tick)
        return _wrap
    return None
