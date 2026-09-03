"""RQAlphaPlusRunner — 用米筐 rqalpha 跑回测.

设计:
- **strategy 与数据源强隔离**: 本模块不直接 import 数据层; matrix 数据源通过 rqalpha
  Mod 的字符串 `lib` 字段在运行时延迟加载 (mod 住在 quant_core.data.rqalpha_bridge.mod)
- class-based StrategyBase 子类 → 把 init/handle_bar 等绑成闭包传给 rqalpha.run_func
- 输出 BacktestResult: NavFrame + 原生 portfolio / summary / positions / trades / raw

约束按需启用:
- run() 接收 `constraints: BacktestConstraints | dict | None`
- None / 缺省 = 乐观无约束 (向后兼容 M2 初版)
- BacktestConstraints.realistic() = derived 模式优先, volume_limit=5%, slippage=2bps
- BacktestConstraints.strict(...) = 完全 matrix 模式 (要求用户提供所有数据字段)
- 自动根据 constraints 设置 rqalpha sys_simulation 的 price_limit / inactive_limit /
  volume_limit / volume_percent / slippage
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import wraps
from typing import Any, Optional

import pandas as pd

from quant_core.strategy.backtest_runner import BacktestRunner
from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.strategy_base import StrategyBase

# 数据 → rqalpha 桥接 mod 的字符串路径 (rqalpha 启动时延迟加载, 不在本模块 import)
_MATRIX_DATA_MOD_LIB = "quant_core.data.rqalpha_bridge.mod"
_RELAY_PERSIST_MOD_LIB = "quant_core.strategy.relay_mod"


@dataclass
class BacktestResult:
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


def _normalize_constraints(c):
    """规范化 constraints 输入为 dict (透传给 mod) + 提取 sys_simulation 开关."""
    from quant_core.data.rqalpha_bridge.constraints import BacktestConstraints

    if c is None:
        bc = BacktestConstraints()
    elif isinstance(c, dict):
        bc = BacktestConstraints.from_dict(c)
    else:
        bc = c
    return bc


def _sys_simulation_from_constraints(bc) -> dict[str, Any]:
    """根据 constraints 推 sys_simulation mod 配置.

    - price_limit/inactive_limit: 数据驱动 — 始终开 True, 没数据时 BarObject 自然 NaN/0
      不会误触发, 给数据时立即生效
    - volume_limit: 仅在 volume_limit_pct 显式给值时开启
    - slippage: bps → 价格比例 (1 bps = 0.0001)
    """
    pl_on = bc.price_limit.mode != "off"
    sus_on = bc.suspension.mode != "off"
    vl_pct = bc.volume_limit_pct
    return {
        "enabled": True,
        "matching_type": "current_bar",
        "signal": False,
        # price_limit 仅 mode != off 才开; 否则 BarObject 不读 limit_up/down 字段 → 不限价
        "price_limit": pl_on,
        # inactive_limit (volume=0 拒撮): suspension 开时同步开; 默认关 (= 当前 M2 行为)
        "inactive_limit": sus_on,
        # volume_limit: pct 给值才开
        "volume_limit": bool(vl_pct),
        "volume_percent": vl_pct if vl_pct else 1.0,
        "slippage": (bc.slippage_bps or 0.0) / 10000.0,
        "liquidity_limit": False,
    }


class RQAlphaPlusRunner(BacktestRunner):
    """米筐 rqalpha + matrix 数据的策略回测 runner.

    本类 **0 数据耦合**: 不持有 matrix 路径常量, 不 import 数据层模块.
    数据合约 (matrix_root, 字段映射, universe, constraints) 由 run() 参数透传给 rqalpha Mod 配置.
    """

    runner_name = "rqalpha_plus"

    def __init__(self) -> None:
        try:
            import rqalpha  # noqa: F401
            self.rqalpha_available = True
        except ImportError as e:
            raise RuntimeError("rqalpha 未安装, 请 `uv add rqalpha`") from e

    def run(
        self,
        strategy: StrategyBase,
        *,
        # 区间与资金
        start_date,
        end_date,
        initial_cash: float = 1_000_000.0,
        stock_starting_cash: Optional[float] = None,
        future_starting_cash: Optional[float] = None,
        init_positions: Optional[dict[str, float]] = None,
        # 基准与 universe
        benchmark: Optional[str] = None,
        universe: Optional[Iterable[str]] = None,
        # 撮合
        frequency: str = "1d",
        matching_type: str = "current_bar",
        slippage_model: str = "PriceRatioSlippage",
        # 交易成本 — 默认走平台统一单边费率 (回测铁律: 单边千 1.5, 见 rqalpha_bridge.cost)
        single_side_cost: Optional[float] = None,
        use_flat_rate_cost: bool = True,
        commission_multiplier: float = 1.0,
        tax_multiplier: float = 1.0,
        # 账户行为
        stock_t1: bool = True,
        dividend_reinvestment: bool = False,
        validate_cash: bool = True,
        # 输出
        strategy_name: Optional[str] = None,
        output_file: Optional[str] = None,
        report_save_path: Optional[str] = None,
        log_level: str = "error",
        plot: bool = False,
        plot_save_file: Optional[str] = None,
        # 数据合约
        matrix_root: Optional[str] = None,
        matrix_preload: Optional[dict[str, Any]] = None,
        stock_fields: Optional[dict[str, str]] = None,
        index_fields: Optional[dict[str, str]] = None,
        listed_date_mapping: Optional[dict] = None,
        structured_bar_cache_size: int | None = None,
        # 回测约束
        constraints: Any = None,
        # RQAlpha callback 异常跨引擎边界通道（默认关闭）
        callback_exception_types: tuple[type[Exception], ...] = (),
        # 精确中继检查点（默认关闭，不改变旧回测）
        checkpoint_path: Optional[str] = None,
        checkpoint_load_date: Any = None,
        checkpoint_save_keys: tuple[str, ...] = ("portfolio", "broker"),
        checkpoint_restore_keys: tuple[str, ...] = ("portfolio", "broker"),
        # 逃生口 (透传任意 rqalpha config / mod 配置)
        extra_config: Optional[dict[str, Any]] = None,
        extra_mods: Optional[dict[str, dict[str, Any]]] = None,
    ) -> BacktestResult:
        """跑一次回测.

        Parameters
        ----------
        strategy : StrategyBase
            子类实例, 含 init / handle_bar 等方法

        — 区间与资金 —
        start_date / end_date : 回测区间
        initial_cash : 初始资金 (stock_starting_cash/future_starting_cash 均未传时生效)
        stock_starting_cash / future_starting_cash : 分账户初始资金 (覆盖 initial_cash)
        init_positions : 初始持仓 {obid → 数量}; 续接回测 / 已有底仓的策略用

        — 基准与 universe —
        benchmark : 基准 obid (例 "000300.XSHG"); None 不算超额
        universe : 限定加载的 obid (节省内存; None=全市场)

        — 撮合 (sys_simulation) —
        frequency : "1d" (当前唯一支持)
        matching_type : "current_bar" (默认, 当前 bar 收盘价) / "vwap" / "next_bar" (1m)
        slippage_model : "PriceRatioSlippage" (默认) / "TickSizeSlippage"

        — 交易成本 (sys_transaction_cost) —
        single_side_cost : 平台统一单边综合费率 (买卖对称, 含税, 纯比例). None=用回测铁律默认 0.0015
            (单边千 1.5); 0.0=零费率; 传具体比例=自定义. use_flat_rate_cost=True 时生效,
            此时忽略 commission_multiplier / tax_multiplier.
        use_flat_rate_cost : True (默认) 走单边对称固定费率 (回测铁律, 禁用 rqalpha 乘数模型);
            False 回退 rqalpha 乘数费率模型 (逃生口, 仅特殊兼容场景)
        commission_multiplier : [仅 use_flat_rate_cost=False 生效] 佣金乘数, 作用 stock / futures
            (rqalpha cn stock 默认佣金率 0.0008/万8, 双边收取)
        tax_multiplier : [仅 use_flat_rate_cost=False 生效] 印花税乘数 (rqalpha 默认 tax_rate 0.0005, 仅卖出)

        — 账户行为 (sys_accounts) —
        stock_t1 : A 股 T+1 默认 True; 高频测试 / 港股 / 期货可置 False
        dividend_reinvestment : 现金分红再投资; 配 dividend constraints 使用
        validate_cash : 现金 ≥ 0 风控; 做空策略需置 False (走 sys_risk)

        — 输出 (sys_analyser) —
        strategy_name : 报告中的策略名; None=用 StrategyBase.strategy_code
        output_file : 完整结果 pickle 保存路径; None=不落盘
        report_save_path : CSV 报告目录; None=不落盘
        log_level : "verbose" / "info" / "warning" / "error"
        plot : sys_analyser 是否出图
        plot_save_file : 图保存路径 (与 plot 配合)

        — 数据合约 (rqalpha_bridge mod) —
        matrix_root : matrix 根目录; None=用 MatrixAdapter 默认 (.data/matrix)
        matrix_preload : 可选本机只读 mmap bundle 描述。提供时 worker
            严格从 bundle 取物理 frame，未预载 matrix 直接失败，不回退远端存储。
        stock_fields / index_fields / listed_date_mapping : 字段合约覆盖, None=default_mapping.yaml
        structured_bar_cache_size : 普通 matrix-store 路径每个 DataSource 的
            结构化股票历史 LRU 上限；None 使用桥接层通用默认值 8192。

        — 回测约束 —
        constraints : BacktestConstraints | dict | None
            涨跌停 / 停牌 / ST / 退市 / 分红 / 拆股 / 成交量限制 / 滑点 (详见 quant_core.data.rqalpha_bridge.BacktestConstraints)
            None=乐观无约束 (M2 兼容)

        callback_exception_types : tuple[type[Exception], ...]
            显式 opt-in 的 callback 异常跨 RQAlpha 边界重抛类型。RQAlpha 5.x
            会捕获策略 callback 的普通异常并返回 ``None``；列入此元组的首个
            异常会在 ``run_func`` 返回后按原类型重抛。默认空元组不包装 callback，
            保持 RQAlpha 原有异常行为。仅接受 ``Exception`` 子类，不接受
            ``BaseException`` / 实例。

        checkpoint_path / checkpoint_load_date :
            可选的引擎级日终检查点目录与恢复日期。启用后按交易日保存 RQAlpha
            原生 ``portfolio`` / ``broker`` 状态；恢复时只读取显式白名单，不恢复
            executor、analyser 或策略上下文，避免重复结算和污染新分段统计。

        — 逃生口 —
        extra_config : 深合并到 rqalpha config 顶层 (覆盖任意 base/extra 字段)
        extra_mods : 追加/覆盖任意 mod 配置 (例 {"sys_risk": {"validate_cash": False}})
        """
        from rqalpha import run_func

        # 同进程多次 run 防御: 清掉 rqalpha api dispatch 闭包里上一轮的 DataProxy
        _reset_rqalpha_api_dispatch_cache()

        accounts: dict[str, float] = {}
        if stock_starting_cash is not None:
            accounts["stock"] = float(stock_starting_cash)
        if future_starting_cash is not None:
            accounts["future"] = float(future_starting_cash)
        if not accounts:
            accounts["stock"] = float(initial_cash)

        # ★ 前置位代码标准化: 项目标准 .SZ/.SH → rqalpha .XSHE/.XSHG
        # rqalpha 内部统一用 order_book_id, 但 user-facing 入口接受项目标准代码;
        # 不做转换会触发 rqalpha 找不到 instrument (历史 bug 来源).
        from quant_core.data.rqalpha_bridge.field_mapping import to_obid, to_obids

        universe_list = to_obids(list(universe)) if universe else None
        if benchmark:
            benchmark = to_obid(benchmark)
        if universe_list is not None and benchmark and benchmark not in universe_list:
            universe_list = [*universe_list, benchmark]
        if init_positions:
            init_positions = {to_obid(k): v for k, v in init_positions.items()}

        bc = _normalize_constraints(constraints)
        constraints_dict = bc.to_dict() if bc else None

        # sys_simulation 在约束派生基础上, 用 matching_type / slippage_model 覆盖
        sim_cfg = _sys_simulation_from_constraints(bc)
        sim_cfg["matching_type"] = matching_type
        sim_cfg["slippage_model"] = slippage_model

        # sys_analyser 输出
        analyser_cfg: dict[str, Any] = {
            "enabled": True,
            "plot": plot,
            "benchmark": benchmark,
            "report_save_path": report_save_path,
            "output_file": output_file,
            "plot_save_file": plot_save_file,
        }
        if strategy_name:
            analyser_cfg["strategy_name"] = strategy_name
        elif getattr(strategy, "strategy_code", None):
            analyser_cfg["strategy_name"] = strategy.strategy_code

        # 交易成本 mod — 默认走平台统一单边费率 (回测铁律), 禁用 rqalpha 乘数模型
        if use_flat_rate_cost:
            from quant_core.data.rqalpha_bridge.cost import (
                FLAT_RATE_COST_MOD_LIB,
                SINGLE_SIDE_COST,
            )

            rate = SINGLE_SIDE_COST if single_side_cost is None else float(single_side_cost)
            cost_mods: dict[str, Any] = {
                "sys_transaction_cost": {"enabled": False},
                "flat_rate_cost": {
                    "lib": FLAT_RATE_COST_MOD_LIB,
                    "enabled": True,
                    "single_side_cost": rate,
                    "priority": 60,
                },
            }
        else:
            cost_mods = {
                "sys_transaction_cost": {
                    "enabled": True,
                    "stock_commission_multiplier": commission_multiplier,
                    "futures_commission_multiplier": commission_multiplier,
                    "tax_multiplier": tax_multiplier,
                },
            }

        config: dict[str, Any] = {
            "base": {
                "start_date": _as_date_str(start_date),
                "end_date": _as_date_str(end_date),
                "frequency": frequency,
                "accounts": accounts,
                "init_positions": init_positions or {},
            },
            "extra": {"log_level": log_level},
            "mod": {
                "sys_analyser": analyser_cfg,
                "sys_progress": {"enabled": False},
                "sys_simulation": sim_cfg,
                **cost_mods,
                "sys_accounts": {
                    "enabled": True,
                    "stock_t1": stock_t1,
                    "dividend_reinvestment": dividend_reinvestment,
                },
                "sys_risk": {
                    "enabled": True,
                    "validate_cash": validate_cash,
                },
                "matrix_data": {
                    "lib": _MATRIX_DATA_MOD_LIB,
                    "enabled": True,
                    "matrix_root": matrix_root,
                    "matrix_preload": matrix_preload,
                    "universe": universe_list,
                    "stock_fields": stock_fields,
                    "index_fields": index_fields,
                    "listed_date_mapping": listed_date_mapping,
                    "constraints": constraints_dict,
                    "structured_bar_cache_size": structured_bar_cache_size,
                    "priority": 50,
                },
            },
        }
        if matrix_root:
            config["base"]["data_bundle_path"] = matrix_root

        if extra_mods:
            for k, v in extra_mods.items():
                config["mod"].setdefault(k, {}).update(v)
        if extra_config:
            self._deep_merge(config, extra_config)

        if checkpoint_load_date is not None and not checkpoint_path:
            raise ValueError("checkpoint_load_date 需要同时提供 checkpoint_path")
        if checkpoint_path:
            config["base"].update(
                {
                    "persist": True,
                    "persist_mode": "real_time",
                }
            )
            config["mod"]["relay_persist"] = {
                "lib": _RELAY_PERSIST_MOD_LIB,
                "enabled": True,
                "root": str(checkpoint_path),
                "load_date": (
                    _as_date_str(checkpoint_load_date)
                    if checkpoint_load_date is not None
                    else None
                ),
                "save_keys": list(checkpoint_save_keys),
                "restore_keys": list(checkpoint_restore_keys),
                "priority": 1,
            }

        callbacks: dict[str, Any] = {"init": _bind(strategy, "init")}
        for name in ("before_trading", "open_auction", "handle_bar", "handle_tick", "after_trading"):
            bound = _bind(strategy, name)
            if bound is not None:
                callbacks[name] = bound

        exception_bridge = _CallbackExceptionBridge(callback_exception_types)
        if exception_bridge.enabled:
            callbacks = {
                name: exception_bridge.wrap(callback)
                for name, callback in callbacks.items()
            }
            try:
                result = run_func(config=config, **callbacks)
            except Exception:
                exception_bridge.reraise_if_captured()
                raise
            exception_bridge.reraise_if_captured()
        else:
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


class _CallbackExceptionBridge:
    """将显式选定的 callback 异常可靠带出 RQAlpha 事件循环。

    RQAlpha 5.x 的 ``main.run`` 会捕获 callback 的 ``Exception`` 并在异常退出时
    返回 ``None``，调用层无法只凭返回值区分具体失败。该 bridge 仅在调用方显式
    列出异常类型时安装，记录第一个匹配异常并继续在 callback 内抛出，让引擎按
    原流程停止；引擎返回后再重抛原异常。空类型元组时不包装任何 callback。
    """

    def __init__(
        self,
        exception_types: tuple[type[Exception], ...],
    ) -> None:
        if not isinstance(exception_types, tuple):
            raise TypeError("callback_exception_types must be a tuple")
        for exception_type in exception_types:
            if not (
                isinstance(exception_type, type)
                and issubclass(exception_type, Exception)
            ):
                raise TypeError(
                    "callback_exception_types entries must be Exception subclasses"
                )
        self._exception_types = exception_types
        self._captured: Exception | None = None

    @property
    def enabled(self) -> bool:
        return bool(self._exception_types)

    def wrap(
        self,
        callback: Callable[..., Any],
    ) -> Callable[..., Any]:
        """保留 callback 元数据并锁存第一个匹配异常。"""

        @wraps(callback)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            try:
                return callback(*args, **kwargs)
            except self._exception_types as exc:
                if self._captured is None:
                    self._captured = exc
                raise

        return wrapped

    def reraise_if_captured(self) -> None:
        """按原类型和原 traceback 重抛首个匹配异常。"""
        if self._captured is not None:
            captured = self._captured
            raise captured.with_traceback(captured.__traceback__)


def _reset_rqalpha_api_dispatch_cache() -> int:
    """重置 rqalpha apis 闭包内缓存的 DataProxy (同进程多次 run 的必要前置).

    rqalpha 5.x `instype_singledispatch` (rqalpha/utils/functools.py) 的 dispatch
    闭包用 `nonlocal data_proxy` 缓存**首次** run 的 DataProxy, 之后不再刷新 —
    同进程第二次 run() 起, order_* 等 API 仍按第一次 run 的 universe 解析
    instrument, 凡首轮 universe 外的标的一律 RQInvalidArgument
    ("invalid id_or_ins ... expected ... types ['CS', ...]").
    CP1(短窗)→CP2(全区间) 与多策略类顺序回测均会触发.

    递归下钻 __wrapped__ / 闭包函数, 将 DataProxy cell 置 None →
    下次 dispatch 重新取 Environment.get_instance().data_proxy.
    """
    import rqalpha.apis as _apis

    seen: set[int] = set()
    n_reset = 0

    def _visit(f) -> None:
        nonlocal n_reset
        if id(f) in seen:
            return
        seen.add(id(f))
        wrapped = getattr(f, "__wrapped__", None)
        if callable(wrapped):
            _visit(wrapped)
        closure = getattr(f, "__closure__", None)
        if closure is not None and not isinstance(closure, tuple):
            return
        for cell in closure or ():
            try:
                v = cell.cell_contents
            except ValueError:
                continue
            if type(v).__name__ == "DataProxy":
                cell.cell_contents = None
                n_reset += 1
            elif callable(v) and (
                getattr(v, "__closure__", None) or hasattr(v, "__wrapped__")
            ):
                _visit(v)

    for name in dir(_apis):
        f = getattr(_apis, name, None)
        if callable(f):
            _visit(f)
    return n_reset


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
