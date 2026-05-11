"""execute_factor — 因子统一执行入口 (BaseFactor 单一路径, 严格逐 bar)

数据访问统一走 MatrixAdapter (quant_core.data.adapter.matrix_query); 单测时可注入 data_loader 直接给 DataFrame。

★ 安全模型 (P1 前视防御):
- 每个 output_date T 仅切片到 [T-window+1, T], calc 物理上看不到 T+1 及以后的数据
- calc(data) 接收 dict[field -> DataFrame[window × symbols]], 必须返回 pd.Series (该日截面)
- 返回 DataFrame / 其他类型 → TypeError, 拒绝执行
- 此设计与 CQ.factor_runtime.executor 一致, 不留前视攻击面

★ 性能备忘 (P1 待办):
- 当前单线程逐 bar; calc 是纯函数 → 可加并行 (multiprocessing/ThreadPool) 拿 n_jobs× 加速
- 自动识别"窗口聚合 → 整段向量化"等价模式 (如 iloc[-1]/iloc[0]-1 ≡ pct_change) 是编译器优化级别工作, 暂不做

频率支持 (★ BaseFactor.frequency 字段语义化):
- "D" / "1d" / "" / None   → 日频: 每个交易日调 calc (默认)
- "W" / "weekly" / "1w"    → 周频: 仅每周末交易日调 calc
- "M" / "monthly" / "1mo"  → 月频: 仅每月末交易日调 calc
- "Q" / "quarterly" / "1q" → 季频: 仅每季末交易日调 calc
- "Y" / "yearly" / "1y"    → 年频: 仅每年末交易日调 calc
非 rebal_date 的因子值在最终 DataFrame 中为 NaN (消费者自行 ffill).
"""

from __future__ import annotations

from typing import Any, Callable

import pandas as pd

from quant_core.factor.legacy import BaseFactor, Dependency


# ── frequency 语义化 ──────────────────────────────────────
_FREQ_DAILY = {"", "d", "1d", "daily"}
_FREQ_WEEKLY = {"w", "1w", "weekly"}
_FREQ_MONTHLY = {"m", "1mo", "1m", "monthly"}
_FREQ_QUARTERLY = {"q", "1q", "quarterly"}
_FREQ_YEARLY = {"y", "1y", "yearly"}


def _filter_rebal_dates(output_dates: list[str], frequency: str | None) -> list[str]:
    """按 BaseFactor.frequency 过滤 output_dates 到调仓日 (每周/月/季/年末交易日)。"""
    if not output_dates:
        return output_dates
    freq = (frequency or "").lower().strip()
    if freq in _FREQ_DAILY:
        return output_dates  # 日频不过滤
    ts = pd.to_datetime(output_dates)
    if freq in _FREQ_WEEKLY:
        period = ts.to_period("W")
    elif freq in _FREQ_MONTHLY:
        period = ts.to_period("M")
    elif freq in _FREQ_QUARTERLY:
        period = ts.to_period("Q")
    elif freq in _FREQ_YEARLY:
        period = ts.to_period("Y")
    else:
        raise ValueError(
            f"未知 BaseFactor.frequency={frequency!r}, 支持: D/W/M/Q/Y (或 1d/1w/1mo/1q/1y/daily/weekly/...)"
        )
    df = pd.DataFrame({"date": output_dates, "period": period})
    # 每个 period 取最后一个交易日
    keep = df.groupby("period")["date"].last().sort_values().tolist()
    return keep


def _default_data_loader() -> Callable[[str], pd.DataFrame]:
    """默认从 quant_core.data.adapter.MatrixAdapter 取数; 单测可注入自定义 loader。"""
    try:
        from quant_core.data.adapter.matrix_query import MatrixAdapter
        from quant_core.data.field_registry import get_data_field_spec

        adapter = MatrixAdapter()

        def loader(field_name: str) -> pd.DataFrame:
            spec = get_data_field_spec(field_name)
            matrix_name = spec.matrix_name if spec and spec.matrix_name else field_name
            return adapter.get_matrix(matrix_name, warn_stale=False)

        return loader
    except Exception:  # noqa: BLE001
        def loader(field_name: str) -> pd.DataFrame:
            raise RuntimeError(
                "MatrixAdapter 未就绪, 请通过 execute_factor(..., data_loader=lambda f: df) 注入"
            )

        return loader


def execute_factor(
    factor: type[BaseFactor],
    ids: list[str] | None = None,
    start: str | None = None,
    end: str | None = None,
    *,
    universe: Any = None,
    data_loader: Callable[[str], pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """执行因子, 返回 date × symbol DataFrame。

    Args:
        factor: BaseFactor 子类 (必须有 dependencies + calc(data) 返回 Series)
        ids: 资产列表 (None = 全部, 由 data_loader 决定)
        start / end: 期间 (含)
        universe: 股票池 (FactorRunner 负责解析为 ids), 与 ids 二选一
        data_loader: 自定义数据加载器 (单测用); 默认走 MatrixAdapter

    安全约束:
        每个 bar T 的 calc(data) 仅能看到 [T-window+1, T] 的数据, 物理切片防前视。
        calc 必返 pd.Series (该日截面 symbol → 因子值); 返其他类型抛 TypeError。
    """
    loader = data_loader or _default_data_loader()

    if not (isinstance(factor, type) and issubclass(factor, BaseFactor)):
        raise TypeError(
            f"factor 必须是 BaseFactor 子类, 收到 {type(factor).__name__}"
        )
    return _execute_basefactor(factor, ids, start, end, loader)


def _execute_basefactor(
    factor_cls: type[BaseFactor],
    ids: list[str] | None,
    start: str | None,
    end: str | None,
    loader: Callable[[str], pd.DataFrame],
) -> pd.DataFrame:
    definition = factor_cls.definition()
    fields = sorted({dep.field for dep in definition.dependencies})

    # 1. 全字段全量加载 (一次取出, 缓存内存)
    full_data: dict[str, pd.DataFrame] = {}
    for field_name in fields:
        df = loader(field_name)
        df = df.copy()
        df.index = pd.Index([str(value) for value in df.index], name="date")
        df.columns = pd.Index([str(value) for value in df.columns], name="symbol")
        df = df.sort_index().sort_index(axis=1)
        if ids:
            df = df.reindex(columns=ids)
        full_data[field_name] = df

    # 2. 确定 output_dates (用户期望的日期范围) + execution_dates (含 lookback)
    if not full_data:
        raise ValueError(f"factor {factor_cls.__name__} 没有声明 dependencies")
    any_field_df = next(iter(full_data.values()))
    available_dates = [str(d) for d in any_field_df.index.tolist()]
    if not available_dates:
        raise ValueError("数据源中没有可用交易日")
    output_dates = [
        d for d in available_dates
        if (not start or d >= str(start)) and (not end or d <= str(end))
    ]
    if not output_dates:
        raise ValueError(f"指定区间 [{start}, {end}] 内没有可用交易日")
    # ★ 按 BaseFactor.frequency 过滤 output_dates 到调仓日
    output_dates = _filter_rebal_dates(output_dates, getattr(factor_cls, "frequency", None))
    if not output_dates:
        raise ValueError(
            f"frequency={factor_cls.frequency!r} 过滤后区间 [{start}, {end}] 内无调仓日"
        )
    max_window = max((dep.window for dep in definition.dependencies), default=1)
    lookback_anchor = _lookback_anchor(output_dates[0], available_dates, max_window - 1)
    execution_dates = [d for d in available_dates if lookback_anchor <= d <= output_dates[-1]]

    # 3. 严格逐 bar 计算 (calc 必返 Series, 物理切片防前视)
    instance = factor_cls()
    symbols = list(full_data[definition.dependencies[0].field].columns)
    rows: dict[str, pd.Series] = {}
    for current_date in output_dates:
        window_data = _build_window_data(full_data, definition.dependencies, execution_dates, current_date)
        series = instance.calc(window_data)
        if not isinstance(series, pd.Series):
            raise TypeError(
                f"factor {factor_cls.__name__}.calc 在 {current_date} 返回 {type(series).__name__}, "
                "BaseFactor.calc 必须返回 pd.Series (该日截面). "
                "若需向量化整段计算请显式在 calc 内 .iloc[-1] 取截面 (e.g. close.pct_change(20).iloc[-1])."
            )
        rows[current_date] = series.reindex(symbols)

    frame = pd.DataFrame(rows).T
    frame.index = pd.Index([str(d) for d in frame.index], name="date")
    frame.columns = pd.Index([str(c) for c in frame.columns], name="symbol")
    return frame.astype(float, errors="ignore")


def _build_window_data(
    full_data: dict[str, pd.DataFrame],
    dependencies: tuple[Dependency, ...],
    execution_dates: list[str],
    current_date: str,
) -> dict[str, pd.DataFrame]:
    """切到 current_date (含) 的 window 数据, 长度 = dep.window。

    ★ 前视防御核心: 切片上界严格为 current_index + 1 (Python 切片 end-exclusive),
       即包含当天但不含任何 T+1 之后的日期。
    """
    current_index = execution_dates.index(current_date)
    windows: dict[str, pd.DataFrame] = {}
    for dependency in dependencies:
        start_index = max(0, current_index - dependency.window + 1)
        dates = execution_dates[start_index: current_index + 1]
        windows[dependency.field] = full_data[dependency.field].loc[dates].copy()
    return windows


def _lookback_anchor(start_date: str, available_dates: list[str], lookback_days: int) -> str:
    """从 start_date 向前回看 lookback_days 个交易日, 返回锚点日期。"""
    if lookback_days <= 0:
        return start_date
    eligible = [d for d in available_dates if d < start_date]
    if len(eligible) < lookback_days:
        return available_dates[0]
    return eligible[-lookback_days]
