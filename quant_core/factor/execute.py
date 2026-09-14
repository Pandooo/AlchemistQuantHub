"""execute_factor — 因子统一执行入口 (BaseFactor 单一路径, 严格逐 bar)

数据访问统一走 MatrixAdapter (quant_core.data.matrix); 单测时可注入 data_loader 直接给 DataFrame。

★ 安全模型 (P1 前视防御):
- 每个 output_date T 仅切片到 [T-window+1, T], calc 物理上看不到 T+1 及以后的数据
- `preserve_pit_history=True` 依赖保留完整可见 PIT 历史 (`ann_date <= T`), 不用交易日窗口下界裁剪
  旧公告版本；报告期选择由 calc 按 `biz_date` 完成。
- calc(data) 或 calc(data, *, data_meta=None) 接收 dict[field -> DataFrame[window × symbols]], 必须返回 pd.Series (该日截面)
- data_meta: dict[str, FieldMeta] — 各字段 resample 前的原始频率/index (自动收集, 向后兼容)
- 返回 DataFrame / 其他类型 → TypeError, 拒绝执行
- 严格物理切片设计, 不留前视攻击面

★ Mask 注入位点 (BaseFactor.masks 非空时生效):
- _build_window_data 切完 dep window → _apply_masks 在同 (date, symbol) 位置把 dep 改 NaN → calc
- mask 字段走 MatrixAdapter 加载 (复用双 index PIT / CQ 日历对齐), 但**不**出现在 calc data dict 中
- "left-join right 项" 语义: 仅写值不改 columns/index 结构, calc 端对 mask 无感知
- mask 字段与 Dependency.field 不可重名 (重名 → ValueError); 与 PostProcess 职责正交

★ 性能备忘 (P1 待办):
- 当前单线程逐 bar; calc 是纯函数 → 可加并行 (multiprocessing/ThreadPool) 拿 n_jobs× 加速
- 自动识别"窗口聚合 → 整段向量化"等价模式 (如 iloc[-1]/iloc[0]-1 ≡ pct_change) 是编译器优化级别工作, 暂不做

频率支持 (★ BaseFactor.frequency 字段语义化):
- "D" / "1d" / "" / None   → 日频: 每个交易日调 calc (默认)
- "W" / "weekly" / "1w"    → 周频: 仅每周末交易日调 calc
- "2W" / "biweekly" / "10d" → 双周频: 每 10 个交易日一次 (按 output_dates 内 enumerate 分桶, 每桶取 last)
- "M" / "monthly" / "1mo"  → 月频: 仅每月末交易日调 calc
- "Q" / "quarterly" / "1q" → 季频: 仅每季末交易日调 calc
- "Y" / "yearly" / "1y"    → 年频: 仅每年末交易日调 calc
非 rebal_date 的因子值在最终 DataFrame 中为 NaN (消费者自行 ffill).
"""

from __future__ import annotations

import os
import time
from dataclasses import replace as _dataclass_replace
from typing import Any, Callable

import pandas as pd
from quant_core.data.adapter.code_style import translate_columns

from quant_core.factor.base import (
    BaseFactor,
    Dependency,
    FactorArtifactRequest,
    FactorArtifactResponse,
    FieldMeta,
    Mask,
    MODEL_UNIVERSE_FIELD,
)

ALL_MARKET_LISTED_DATE_FIELD = "ricequant_cn_cs_basicinfo_listed_date"
ALL_MARKET_MEMBERSHIP_FIELD = "ricequant_cn_eq_stock_universe_1d_all_market_member"
# 2026-09-11: Universe.all_market 的"全市场成员" matrix 按地区登记 (地区推断与交易日历共用
# _infer_trading_calendar_region)。此前只有 A 股成员表: 美股因子传 all_market 时会被 A 股成员表
# reindex 成全 False, execute_factor 末尾 frame.where(membership) 把全部美股 score 抹成 NaN。
ALL_MARKET_MEMBERSHIP_MATRIX_BY_REGION = {
    "cn": ALL_MARKET_MEMBERSHIP_FIELD,
    # 美股全市场成员 = chain 处于上市→退市缝合段内 (gild 身份层日度 0/1 掩码, 与价格轴同列)
    "us": "gild_us_eq_stock_1d_is_active",
}
# 地区标准交易日历 matrix。地区由依赖 matrix 名的 `_<region>_` 段或 BaseFactor.market 前缀自动识别
# (见 _infer_trading_calendar_region); 新增地区只需在此登记同构的 is_open 日历 matrix
# (MultiIndex(ann=biz=交易日) × [region], 只列开市日)。
TRADING_CALENDAR_MATRIX_BY_REGION = {
    "cn": "ricequant_cn_all_market_trading_calendar_1d_is_open",
    "hk": "ricequant_hk_all_market_trading_calendar_1d_is_open",
    # 2026-09-11: 美股。此前 us 未登记 → 回退 CN 日历, 美股窗口每年丢 ~16 个交易日 (春节/国庆等 CN 休市)
    # 并插入 ~8 个空行 (美股假日), 形成期/调仓日全部错位。日历由 gild 美股行情日轴投影 (matrix/gild/us_trading_calendar.py)。
    "us": "gild_us_all_market_trading_calendar_1d_is_open",
}


def _normalize_date_index(df: pd.DataFrame) -> pd.DataFrame:
    """统一 DataFrame 日期 index 为 'YYYY-MM-DD' 字符串格式.

    处理各种输入:
    - DatetimeIndex → strftime
    - 字符串 '2020-01-01 00:00:00' → 截取前 10 字符
    - int index (静态快照) → 保持原样 (由 sparse_ffill broadcast 处理)
    """
    if isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.Index(df.index.strftime("%Y-%m-%d"), name="date")
    else:
        try:
            df.index = pd.Index([str(d)[:10] for d in df.index], name="date")
        except Exception:
            df.index = pd.Index([str(d) for d in df.index], name="date")
    return df


def _normalize_symbol_columns(df: pd.DataFrame) -> pd.DataFrame:
    """统一 DataFrame 列名为字符串格式."""
    df.columns = pd.Index([str(c) for c in df.columns], name="symbol")
    return df


def _slice_symbol_columns(df: pd.DataFrame, symbols: list[str] | None) -> pd.DataFrame:
    """按当前 bar 的 PIT symbol 集裁列, 不补未来列占位."""
    if symbols is None:
        return df
    if not symbols:
        return df.iloc[:, 0:0]
    symbol_set = set(symbols)
    if isinstance(df.columns, pd.MultiIndex):
        level = "symbol" if "symbol" in df.columns.names else -1
        keep = [
            col for col, sym in zip(df.columns, df.columns.get_level_values(level))
            if str(sym) in symbol_set
        ]
        return df.loc[:, keep]
    keep = [symbol for symbol in symbols if symbol in df.columns]
    return df.loc[:, keep]


def _infer_trading_calendar_region(
    field_names: list[str] | tuple[str, ...] | set[str],
    *,
    market: str | None = None,
) -> str:
    """Infer the calendar region (any key of TRADING_CALENDAR_MATRIX_BY_REGION: cn/hk/us/...)
    from matrix names and ``market``, falling back to CN."""
    regions: set[str] = set()

    def add_from_text(value: str | None) -> None:
        text = str(value or "").lower().replace("-", "_")
        if not text:
            return
        parts = [p for p in text.split("_") if p]
        for part in parts:
            if part in TRADING_CALENDAR_MATRIX_BY_REGION:
                regions.add(part)
        if "hongkong" in text or "hong_kong" in text:
            regions.add("hk")
        if text in {"a股", "ashare", "a_share", "china", "mainland"}:
            regions.add("cn")

    for name in field_names:
        add_from_text(str(name))
    add_from_text(market)

    if len(regions) > 1:
        raise ValueError(
            "检测到同一次 factor 运行混用了多个地区的 matrix 依赖 "
            f"({sorted(regions)}). 当前执行器要求单次运行使用单一标准交易日历; "
            f"请按地区 ({'/'.join(sorted(TRADING_CALENDAR_MATRIX_BY_REGION))}) 分开运行或显式拆分数据依赖。"
        )
    return next(iter(regions)) if regions else "cn"


def _trading_calendar_matrix_for_region(region: str) -> str:
    key = str(region or "cn").lower()
    try:
        return TRADING_CALENDAR_MATRIX_BY_REGION[key]
    except KeyError as exc:
        raise ValueError(
            f"未知交易日历地区 {region!r}; 支持 {sorted(TRADING_CALENDAR_MATRIX_BY_REGION)}"
        ) from exc


def _date_strings_from_index(index: pd.Index) -> list[str]:
    values = index
    if isinstance(index, pd.MultiIndex):
        level = "ann_date" if "ann_date" in index.names else index.names[-1]
        values = index.get_level_values(level)
    dates = pd.to_datetime(values, errors="coerce")
    return sorted({
        ts.strftime("%Y-%m-%d")
        for ts in dates
        if not pd.isna(ts)
    })


def _calendar_dates_from_frame(frame: pd.DataFrame) -> list[str]:
    idx = frame.index
    if isinstance(idx, pd.MultiIndex):
        level = "ann_date" if "ann_date" in idx.names else idx.names[-1]
        idx = idx.get_level_values(level)
    dates = pd.to_datetime(idx, errors="coerce")
    if frame.shape[1] > 0:
        try:
            active = frame.notna().any(axis=1).to_numpy()
            dates = dates[active]
        except Exception:  # noqa: BLE001
            pass
    return sorted({
        ts.strftime("%Y-%m-%d")
        for ts in dates
        if not pd.isna(ts)
    })


def _slice_date_strings(
    dates: list[str],
    *,
    start: str | None = None,
    end: str | None = None,
) -> list[str]:
    start_s = str(start)[:10] if start else None
    end_s = str(end)[:10] if end else None
    return [
        d for d in dates
        if (start_s is None or d >= start_s) and (end_s is None or d <= end_s)
    ]


def _load_standard_trading_calendar(
    field_names: list[str] | tuple[str, ...] | set[str],
    *,
    loader: Callable[[str], pd.DataFrame] | None = None,
    start: str | None = None,
    end: str | None = None,
    fallback_index: pd.Index | None = None,
    market: str | None = None,
) -> list[str]:
    """Load the region standard trading calendar matrix (TRADING_CALENDAR_MATRIX_BY_REGION)."""
    region = _infer_trading_calendar_region(field_names, market=market)
    matrix_name = _trading_calendar_matrix_for_region(region)
    load_error: Exception | None = None
    try:
        if loader is not None:
            calendar_df = loader(matrix_name)
        else:
            from quant_core.data.matrix import MatrixAdapter

            calendar_df = MatrixAdapter().get_matrix(matrix_name, warn_stale=False)
        dates = _calendar_dates_from_frame(calendar_df)
    except Exception as exc:  # noqa: BLE001
        load_error = exc
        dates = []

    if not dates and fallback_index is not None and loader is not None:
        dates = _date_strings_from_index(fallback_index)

    dates = _slice_date_strings(dates, start=start, end=end)
    if dates:
        return dates

    detail = f": {type(load_error).__name__}: {load_error}" if load_error else ""
    raise FileNotFoundError(
        f"无法加载 {region!r} 地区标准交易日历 matrix {matrix_name!r}{detail}. "
        f"请先构建: `python -m quant_core.matrix build {matrix_name}`。"
    )


def _longest_index_from_frames(
    frames: dict[str, pd.DataFrame],
    *,
    exclude_fields: set[str] | None = None,
) -> pd.Index | None:
    exclude = exclude_fields or set()
    longest: pd.Index | None = None
    for field, frame in frames.items():
        if field in exclude:
            continue
        idx = frame.index
        if isinstance(idx, pd.DatetimeIndex):
            idx = pd.Index(idx.strftime("%Y-%m-%d"), name="date")
        if longest is None or len(idx) > len(longest):
            longest = idx
    return longest


def _date_bounds_from_frames(
    frames: dict[str, pd.DataFrame],
    *,
    exclude_fields: set[str] | None = None,
) -> tuple[str | None, str | None]:
    exclude = exclude_fields or set()
    mins: list[str] = []
    maxs: list[str] = []
    for field, frame in frames.items():
        if field in exclude or frame.empty:
            continue
        dates = _date_strings_from_index(frame.index)
        if dates:
            mins.append(dates[0])
            maxs.append(dates[-1])
    return (max(mins) if mins else None, min(maxs) if maxs else None)


def _should_ffill_on_calendar(index: pd.Index, calendar_dates: list[str]) -> bool:
    """Heuristic for CQ/sparse event matrices; dense daily samples stay unfilled."""
    dates = _date_strings_from_index(index)
    if len(dates) <= 1:
        return True
    positions_by_date = {d: i for i, d in enumerate(calendar_dates)}
    positions = [positions_by_date[d] for d in dates if d in positions_by_date]
    if len(positions) <= 1:
        return True
    gaps = pd.Series(positions).sort_values().diff().dropna()
    if gaps.empty:
        return True
    return float(gaps.median()) > 3.0



# ── frequency 语义化 ──────────────────────────────────────
_FREQ_DAILY = {"", "d", "1d", "daily"}
_FREQ_WEEKLY = {"w", "1w", "weekly"}
_FREQ_BIWEEKLY = {"2w", "biweekly", "10d"}
_FREQ_MONTHLY = {"m", "1mo", "1m", "monthly"}
_FREQ_QUARTERLY = {"q", "1q", "quarterly"}
_FREQ_YEARLY = {"y", "1y", "yearly"}


def _filter_rebal_dates(output_dates: list[str], frequency: str | None) -> list[str]:
    """按 BaseFactor.frequency 过滤 output_dates 到调仓日 (每周/双周/月/季/年末交易日)。"""
    if not output_dates:
        return output_dates
    freq = (frequency or "").lower().strip()
    if freq in _FREQ_DAILY:
        return output_dates  # 日频不过滤
    # 双周频: 按交易日 enumerate // 10 分桶 (与日历周不对齐, 严格 10 交易日一次)
    if freq in _FREQ_BIWEEKLY:
        sorted_dates = sorted(output_dates)
        df = pd.DataFrame({"date": sorted_dates, "period": [i // 10 for i in range(len(sorted_dates))]})
        return df.groupby("period")["date"].last().sort_values().tolist()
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
            f"未知 BaseFactor.frequency={frequency!r}, 支持: D/W/2W/M/Q/Y (或 1d/1w/2w/biweekly/10d/1mo/1q/1y/daily/weekly/...)"
        )
    df = pd.DataFrame({"date": output_dates, "period": period})
    # 每个 period 取最后一个交易日
    keep = df.groupby("period")["date"].last().sort_values().tolist()
    return keep


def _default_data_loader() -> Callable[[str], pd.DataFrame]:
    """默认从 quant_core.data.matrix.MatrixAdapter 取数 — field_name 直接当 matrix 名.

    ★ field_registry 已弃用 (2026-05-12): Dependency.field 必须传 matrix 全名
    (e.g. `gild_cn_eq_stock_quote_1d_close_price`), 不再走短名→matrix 映射.
    单测可注入自定义 loader 绕过.
    """
    try:
        from quant_core.data.matrix import MatrixAdapter
        adapter = MatrixAdapter()

        def loader(field_name: str) -> pd.DataFrame:
            return adapter.get_matrix(field_name, warn_stale=False)

        setattr(loader, "_aqh_matrix_root", adapter.matrix_root)
        setattr(loader, "_aqh_code_style", adapter.code_style)
        setattr(loader, "_aqh_matrix_adapter", adapter)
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
    artifact_request: FactorArtifactRequest | None = None,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    progress_every: int = 0,
) -> pd.DataFrame:
    """执行因子, 返回 date × symbol DataFrame。

    Args:
        factor: BaseFactor 子类 (必须有 dependencies + calc(data) 返回 Series)
        ids: 资产列表 (None = 全部, 由 data_loader 决定)
        start / end: 期间 (含)
        universe: 股票池 (FactorRunner 负责解析为 ids), 与 ids 二选一
        data_loader: 自定义数据加载器 (单测用); 默认走 MatrixAdapter
        artifact_request: 可选手工调度指令; factor.py 可通过 handle_artifacts 消费
        progress_callback: 可选进度回调, 接收 JSON-safe dict
        progress_every: 每 N 个 output date 触发一次逐 bar 进度; 0 表示不触发

    安全约束:
        每个 bar T 的 calc(data) 仅能看到 [T-window+1, T] 的数据, 物理切片防前视。
        `preserve_pit_history=True` 的依赖例外: 只以上界 `ann_date <= T`
        防前视, 保留已可见历史公告供 calc 按 `biz_date` 重建报告期序列。
        calc 必返 pd.Series (该日截面 symbol → 因子值); 返其他类型抛 TypeError。
    """
    loader = data_loader or _default_data_loader()
    if artifact_request is not None and artifact_request.data_loader is None:
        artifact_request = _dataclass_replace(artifact_request, data_loader=loader)

    if not (isinstance(factor, type) and issubclass(factor, BaseFactor)):
        raise TypeError(
            f"factor 必须是 BaseFactor 子类, 收到 {type(factor).__name__}"
        )
    return _execute_basefactor(
        factor,
        ids,
        start,
        end,
        loader,
        universe=universe,
        artifact_request=artifact_request,
        progress_callback=progress_callback,
        progress_every=progress_every,
    )


def _execute_basefactor(
    factor_cls: type[BaseFactor],
    ids: list[str] | None,
    start: str | None,
    end: str | None,
    loader: Callable[[str], pd.DataFrame],
    *,
    universe: Any = None,
    artifact_request: FactorArtifactRequest | None = None,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    progress_every: int = 0,
) -> pd.DataFrame:
    definition = factor_cls.definition()
    factor_code = getattr(factor_cls, "factor_code", "") or factor_cls.__name__

    def emit_progress(payload: dict[str, Any]) -> None:
        if progress_callback is None:
            return
        progress_callback({
            "factor_code": factor_code,
            "factor_class": factor_cls.__name__,
            **payload,
        })

    instance = factor_cls()
    artifact_response_payload: dict[str, Any] | None = None
    if artifact_request is not None and artifact_request.commands:
        emit_progress({
            "event": "artifact_start",
            "commands": {k: list(v) for k, v in artifact_request.commands.items()},
        })
        response = _call_artifact_hook(instance, artifact_request)
        emit_progress({
            "event": "artifact_done",
            "skip_score": bool(response.skip_score),
            "message": response.message,
            "metrics": response.metrics,
        })
        artifact_response_payload = response.to_dict()
        if response.skip_score:
            frame = pd.DataFrame()
            frame.attrs["artifact_response"] = artifact_response_payload
            emit_progress({
                "event": "artifact_only",
                "message": response.message or "artifact command completed; score calculation skipped",
            })
            return frame

    # ★ Mask 字段名集合 (与 Dependency.field 严格不重合 — 同名会让语义崩塌)
    dep_fields_set = {d.field for d in definition.dependencies}
    for m in definition.masks:
        if m.field in dep_fields_set:
            raise ValueError(
                f"factor {factor_cls.__name__}: mask.field {m.field!r} 与 Dependency.field 重名. "
                f"mask 字段不可同时声明为 dependency (mask 是过滤器, 不传给 calc)."
            )
    # 分离依赖类型 (保留 industry_dummy / sparse_ffill / intraday_1min 特殊路由)
    industry_dummy_deps = [
        d for d in definition.dependencies if getattr(d, "as_industry_dummy", False)
    ]
    sparse_ffill_deps = [
        d for d in definition.dependencies if getattr(d, "sparse_ffill", False)
    ]
    intraday_1min_deps = [
        d for d in definition.dependencies if getattr(d, "intraday_1min", False)
    ]
    intraday_1min_fields = {dep.field for dep in intraday_1min_deps}
    calendar_fill_deps = [
        dep for dep in definition.dependencies
        if getattr(dep, "calendar_fill_value", None) is not None
    ]
    calendar_fill_fields = {dep.field for dep in calendar_fill_deps}
    pit_history_deps = [
        dep for dep in definition.dependencies
        if getattr(dep, "preserve_pit_history", False)
    ]
    pit_history_fields = {dep.field for dep in pit_history_deps}
    preserve_column_fields = {
        dep.field for dep in definition.dependencies
        if getattr(dep, "preserve_columns", False)
    }
    # ★ 标准依赖 = 非特殊路由的所有 dep (不再区分 daily/PIT)
    standard_deps = [
        d for d in definition.dependencies
        if not getattr(d, "as_industry_dummy", False)
        and not getattr(d, "sparse_ffill", False)
        and not getattr(d, "intraday_1min", False)
    ]
    # ★ deprecated: pit_anchor 声明仍兼容, 但双 index matrix 不再需要
    pit_deps = [d for d in standard_deps if d.pit_anchor is not None]
    daily_deps = [d for d in standard_deps if d.pit_anchor is None]
    daily_fields = sorted({dep.field for dep in daily_deps})

    # 1a. 加载标准依赖 (★ 双 index matrix 自动扁平化为单 index)
    full_data: dict[str, pd.DataFrame] = {}
    # ★ field_meta_map: 收集每个字段的元信息 (resample 状态 / 原始 index), 供 calc(data_meta=...) 消费
    field_meta_map: dict[str, FieldMeta] = {}
    for field_name in sorted({dep.field for dep in standard_deps}):
        dep_started = time.perf_counter()
        emit_progress({"event": "dependency_load_start", "field": field_name})
        if field_name in pit_history_fields:
            df = None
            adapter = getattr(loader, "_aqh_matrix_adapter", None)
            if adapter is None:
                try:
                    from quant_core.data.matrix import MatrixAdapter

                    adapter = MatrixAdapter(
                        matrix_root=getattr(loader, "_aqh_matrix_root", ".data/matrix"),
                        code_style=getattr(loader, "_aqh_code_style", None),
                        auto_update=False,
                    )
                except Exception:
                    adapter = None
            if adapter is not None:
                try:
                    df = adapter.load_frame(
                        field_name,
                        columns=[str(symbol) for symbol in ids] if ids else None,
                        warn_stale=False,
                    ).copy()
                except FileNotFoundError:
                    df = None
            if df is None:
                df = loader(field_name).copy()
            if not isinstance(df.index, pd.MultiIndex) or df.index.nlevels != 2:
                raise ValueError(
                    f"Dependency(field={field_name!r}, preserve_pit_history=True) "
                    "要求 matrix index 为 MultiIndex(ann_date, biz_date)。"
                )
            if list(df.index.names) != ["ann_date", "biz_date"]:
                raise ValueError(
                    f"Dependency(field={field_name!r}, preserve_pit_history=True) "
                    f"要求 index names 为 ['ann_date', 'biz_date'], 实际 {list(df.index.names)}。"
                )
            _normalize_symbol_columns(df)
            df = df.sort_index().sort_index(axis=1)
            if ids and field_name not in preserve_column_fields:
                df = df.reindex(columns=ids)
            full_data[field_name] = df
            field_meta_map[field_name] = FieldMeta(
                was_resampled=False,
                resample_method="pit_history",
                original_index=df.index.copy(),
            )
            emit_progress({
                "event": "dependency_load_done",
                "field": field_name,
                "shape": [int(df.shape[0]), int(df.shape[1])],
                "elapsed_sec": round(time.perf_counter() - dep_started, 2),
            })
            continue
        df = loader(field_name).copy()
        # ★ 双 index 处理: MultiIndex(ann_date, biz_date) → 扁平化.
        # ann_date 是事件/公告/可见日, 是运行时 PIT 时间轴；
        # biz_date 是数据归属日/报告期。普通非 preserve 视图保留 ann_date。
        if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
            df = df.sort_index().reset_index(level="biz_date", drop=True)
            df = df[~df.index.duplicated(keep="last")]
        _normalize_date_index(df)
        _normalize_symbol_columns(df)
        if df.columns.duplicated().any():
            df = df.loc[:, ~df.columns.duplicated(keep="last")]
        df = df.sort_index().sort_index(axis=1)
        if ids and field_name not in preserve_column_fields:
            df = df.reindex(columns=ids)
        full_data[field_name] = df
        emit_progress({
            "event": "dependency_load_done",
            "field": field_name,
            "shape": [int(df.shape[0]), int(df.shape[1])],
            "elapsed_sec": round(time.perf_counter() - dep_started, 2),
        })

    # 1a'. 加载 intraday_1min 字段 (全量 concat, 可按 intraday_year_range 限定年份防 OOM).
    #   dep.field 必须是 glob pattern, e.g. "manual_cn_eq_stock_quote_1m_*_close"
    #   full_data 存的 key 是 dep.field (含 *), value 是跨年 1min DataFrame.
    if intraday_1min_deps:
        import re as _re
        adapter = getattr(loader, "_aqh_matrix_adapter", None)
        if adapter is None:
            from quant_core.data.matrix import MatrixAdapter

            adapter = MatrixAdapter(
                matrix_root=getattr(loader, "_aqh_matrix_root", ".data/matrix"),
                code_style=getattr(loader, "_aqh_code_style", None),
                auto_update=False,
            )
        for dep in intraday_1min_deps:
            pattern = dep.field
            dep_started = time.perf_counter()
            emit_progress({"event": "dependency_load_start", "field": pattern, "kind": "intraday_1min"})
            if "*" not in pattern:
                raise ValueError(
                    f"intraday_1min Dependency.field {pattern!r} 必须含 '*' glob 通配符 "
                    f"(e.g. 'manual_cn_eq_stock_quote_1m_*_close'). 按年分块 matrix 需 glob 加载."
                )
            names = adapter.list_matching(pattern)
            if not names:
                raise FileNotFoundError(
                    f"intraday_1min Dependency.field {pattern!r} 无匹配 matrix"
                )
            # 按 start/end 自动推断需要加载哪些分块 (防 OOM: 只加载覆盖 start~end 的分块)
            # 从文件名提取时间标识 (支持 _YYYY_ 年份 / _YYYYMMDD_ 日期 等通用分块)
            if start or end:
                yr_lo = int(str(start)[:4]) if start else 0
                yr_hi = int(str(end)[:4]) if end else 9999
                filtered_names = []
                for name in names:
                    m = _re.search(r"_(\d{4})(?:_|\b)", name)
                    if m:
                        file_year = int(m.group(1))
                        if yr_lo <= file_year <= yr_hi:
                            filtered_names.append(name)
                    else:
                        filtered_names.append(name)  # 无年份标识的文件始终加载
                names = filtered_names
            frames = []
            for name in names:
                df_y = adapter.load_frame(name, warn_stale=False)
                if not isinstance(df_y.index, pd.DatetimeIndex):
                    df_y.index = pd.to_datetime(df_y.index)
                _normalize_symbol_columns(df_y)
                frames.append(df_y)
            if not frames:
                raise FileNotFoundError(
                    f"intraday_1min {pattern!r} year_range={start}~{end} 无匹配"
                )
            df_concat = pd.concat(frames, axis=0).sort_index()
            df_concat = df_concat[~df_concat.index.duplicated(keep="last")]
            if ids:
                df_concat = df_concat.reindex(columns=ids)
            full_data[pattern] = df_concat
            emit_progress({
                "event": "dependency_load_done",
                "field": pattern,
                "kind": "intraday_1min",
                "shape": [int(df_concat.shape[0]), int(df_concat.shape[1])],
                "elapsed_sec": round(time.perf_counter() - dep_started, 2),
            })

    for field_name in full_data:
        field_meta_map.setdefault(field_name, FieldMeta())

    calendar_fields = [dep.field for dep in definition.dependencies]
    calendar_fields.extend(m.field for m in definition.masks)
    fallback_calendar_index = _longest_index_from_frames(
        full_data,
        exclude_fields=intraday_1min_fields,
    )
    calendar_region = _infer_trading_calendar_region(
        calendar_fields, market=getattr(factor_cls, "market", None),
    )
    standard_calendar = _load_standard_trading_calendar(
        calendar_fields,
        loader=loader,
        fallback_index=fallback_calendar_index,
        market=getattr(factor_cls, "market", None),
    )

    # 1b. 特殊依赖处理 (industry_dummy / sparse_ffill / deprecated pit_anchor)
    if pit_deps or industry_dummy_deps or sparse_ffill_deps:
        target_calendar = standard_calendar
        from quant_core.data.adapter.matrix_query import _otv_to_industry_dummy
        from quant_core.data.matrix import MatrixAdapter
        # ★ deprecated: pit_anchor 兼容路径 (双 index matrix 不再需要此分支)
        if pit_deps:
            import warnings as _w
            _w.warn(
                "Dependency.pit_anchor deprecated — 双 index matrix 架构下 PIT 已自动处理. "
                "请移除 pit_anchor 声明.",
                DeprecationWarning, stacklevel=3,
            )
            # 如果 field 已在 full_data 中 (双 index 已扁平化), 跳过旧 PIT 重采样
            unloaded_pit = [d for d in pit_deps if d.field not in full_data]
            if unloaded_pit:
                from quant_core.data.adapter.pit_resampler import asof_resample_to_daily
                pit_adapter = MatrixAdapter()
                for dep in unloaded_pit:
                    values_df = loader(dep.field).copy()
                    anchor_df = pit_adapter.get_matrix(dep.pit_anchor, warn_stale=False)
                    resampled = asof_resample_to_daily(values_df, anchor_df, target_calendar)
                    resampled.index = pd.Index(
                        [str(v)[:10] for v in resampled.index], name="date"
                    )
                    resampled.columns = pd.Index(
                        [str(v) for v in resampled.columns], name="symbol"
                    )
                    if ids:
                        resampled = resampled.reindex(columns=ids)
                    field_meta_map[dep.field] = FieldMeta(
                        was_resampled=True, resample_method="pit_asof",
                        original_index=values_df.index.copy(),
                    )
                    full_data[dep.field] = resampled

        # 1c. industry_dummy 字段 (OTV → OOTV one-hot dummy + as-of 到日历)
        industry_adapter = MatrixAdapter()
        for dep in industry_dummy_deps:
            values_df = loader(dep.field).copy()
            orig_idx = values_df.index.copy()
            try:
                dummy_df = industry_adapter.get_matrix(
                    dep.field,
                    target_calendar=target_calendar,
                    as_industry_dummy=True,
                    warn_stale=False,
                )
            except FileNotFoundError:
                dummy_df = _otv_to_industry_dummy(values_df, target_calendar)
            _normalize_date_index(dummy_df)
            dummy_df.index = pd.Index([str(v) for v in dummy_df.index], name="date")
            # ★ 不限制 columns — industry_dummy MultiIndex columns 不应被 ids reindex
            field_meta_map[dep.field] = FieldMeta(
                was_resampled=True, resample_method="industry_dummy",
                original_index=orig_idx,
            )
            full_data[dep.field] = dummy_df

        # 1d. sparse_ffill 字段 — 复用 MatrixAdapter.load_state_panel 公共 API
        #   处理双 index PIT 安全展开、普通稀疏观测 as-of、event_state row-asof.
        if sparse_ffill_deps:
            sfill_adapter = MatrixAdapter(
                matrix_root=getattr(loader, "_aqh_matrix_root", ".data/matrix"),
                code_style=getattr(loader, "_aqh_code_style", None),
                auto_update=False,
            )
        for dep in sparse_ffill_deps:
            orig_df = loader(dep.field)
            orig_idx = orig_df.index.copy() if hasattr(orig_df.index, "copy") else None
            ffilled = sfill_adapter.load_state_panel(
                dep.field, calendar=target_calendar,
            )
            _normalize_date_index(ffilled)
            _normalize_symbol_columns(ffilled)
            if ids and dep.field not in preserve_column_fields:
                ffilled = ffilled.reindex(columns=ids)
            field_meta_map[dep.field] = FieldMeta(
                was_resampled=True, resample_method="sparse_ffill",
                original_index=orig_idx,
            )
            full_data[dep.field] = ffilled

    # 1d'. ★ 加载 mask 字段 (与 Dependency 走同一加载路径, 但单独放在 mask_full_data,
    #   不会传给 calc; CQ 对齐阶段会一并对 mask 字段 ffill 到日历).
    mask_full_data: dict[str, pd.DataFrame] = {}
    if definition.masks:
        for mask_field in sorted({m.field for m in definition.masks}):
            df = loader(mask_field)
            df = df.copy()
            # 双 index PIT 扁平化 (与 standard_deps 同步)
            if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
                df = df.sort_index().reset_index(level="biz_date", drop=True)
                df = df[~df.index.duplicated(keep="last")]
            _normalize_date_index(df)
            _normalize_symbol_columns(df)
            df = df.sort_index().sort_index(axis=1)
            if ids:
                df = df.reindex(columns=ids)
            mask_full_data[mask_field] = df

    # 1e. ★ 日频时间轴统一到地区标准交易日历
    #   交易日不再从依赖矩阵交集推断; cn/hk 由 matrix 名自动识别,
    #   as-of / calendar_fill / window slicing 都以 ricequant trading_calendar 为基准。
    daily_calendar = pd.Index(standard_calendar, name="date")
    from quant_core.data.adapter.event_state import sparse_observation_asof_to_calendar
    data_range_start, data_range_end = _date_bounds_from_frames(
        full_data,
        exclude_fields=intraday_1min_fields | calendar_fill_fields | pit_history_fields,
    )
    for field in list(full_data):
        if field in intraday_1min_fields:
            continue
        if field in calendar_fill_fields:
            continue
        if field in pit_history_fields:
            continue
        df_ = full_data[field]
        if df_.index.equals(daily_calendar):
            continue
        orig_idx = df_.index.copy()
        if len(df_) <= 200 and _should_ffill_on_calendar(orig_idx, standard_calendar):
            full_data[field] = sparse_observation_asof_to_calendar(df_, daily_calendar)
            _normalize_date_index(full_data[field])
            field_meta_map[field] = FieldMeta(
                was_resampled=True,
                resample_method="cq_ffill",
                original_index=orig_idx,
            )
        else:
            full_data[field] = df_.reindex(daily_calendar)

    # ★ mask 字段也对齐到标准交易日历。mask 是过滤命中项, 缺失默认未命中;
    #   不做 as-of, 避免一次 ST/停牌事件被错误延续到未来。
    for mask_field in list(mask_full_data):
        mdf = mask_full_data[mask_field]
        if mdf.index.equals(daily_calendar):
            continue
        mask_full_data[mask_field] = mdf.reindex(daily_calendar).fillna(0.0)

    # ★ 日频状态矩阵补齐: ST / 停牌等字段常见语义是“命中=1, 缺失=0”。
    # 这些字段不能走 sparse_ffill, 否则一次 ST/停牌会被错误延续到未来。
    for dep in calendar_fill_deps:
        fill_value = getattr(dep, "calendar_fill_value", None)
        if fill_value is None or dep.field not in full_data:
            continue
        if dep.field in intraday_1min_fields:
            continue
        df_ = full_data[dep.field]
        full_data[dep.field] = df_.reindex(daily_calendar).fillna(fill_value)
        meta = field_meta_map.get(dep.field, FieldMeta())
        field_meta_map[dep.field] = FieldMeta(
            was_resampled=True,
            resample_method="calendar_fill",
            original_index=meta.original_index if meta.original_index is not None else df_.index.copy(),
        )

    # 2. 确定 output_dates + execution_dates
    if not full_data:
        raise ValueError(f"factor {factor_cls.__name__} 没有声明 dependencies")
    if data_range_start is None or data_range_end is None:
        data_range_start = standard_calendar[0]
        data_range_end = standard_calendar[-1]
    available_dates = _slice_date_strings(
        standard_calendar,
        start=data_range_start,
        end=data_range_end,
    )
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
    emit_progress({
        "event": "execute_start",
        "output_dates": len(output_dates),
        "execution_dates": len(execution_dates),
        "dependencies": len(definition.dependencies),
        "max_window": max_window,
        "start": output_dates[0],
        "end": output_dates[-1],
    })

    # 3. 严格逐 bar 计算 (calc 必返 Series, 物理切片防前视)
    # ★ 向后兼容: 检测 calc 是否接受 data_meta 参数 (旧因子 calc(self, data) 不受影响)
    import inspect as _inspect
    _calc_accepts_meta = "data_meta" in _inspect.signature(instance.calc).parameters
    # symbols 以首个普通股票截面依赖为基准; preserve_columns 依赖只作为
    # 指数/宏观/市场基准等辅助输入, 不参与当前 bar 股票 universe 裁定。
    symbol_dependency = next(
        (dep for dep in definition.dependencies if not getattr(dep, "preserve_columns", False)),
        definition.dependencies[0],
    )
    symbols = list(full_data[symbol_dependency.field].columns)
    symbol_context = None
    if universe is not None:
        symbol_context = _build_universe_context(
            factor_cls, universe, execution_dates, symbols, loader, region=calendar_region,
        )
    universe_context = None
    if getattr(factor_cls, "inject_universe", False):
        if symbol_context is None:
            symbol_context = _build_universe_context(
                factor_cls, universe, execution_dates, symbols, loader, region=calendar_region,
            )
        universe_context = symbol_context
    rows: dict[str, pd.Series] = {}
    log_every = int(os.environ.get("AQH_FACTOR_EXECUTE_LOG_EVERY", "0") or "0")
    emit_every = max(int(progress_every or 0), 0)
    started = time.perf_counter()
    if log_every > 0:
        print(
            f"[execute_factor] {factor_cls.__name__}: "
            f"output_dates={len(output_dates)} execution_dates={len(execution_dates)} "
            f"deps={len(definition.dependencies)} max_window={max_window}",
            flush=True,
        )
    date_pos = {d: i for i, d in enumerate(execution_dates)}
    for idx_out, current_date in enumerate(output_dates, start=1):
        current_index = date_pos[current_date]
        current_symbols = symbols
        if symbol_context is not None:
            current_mask = symbol_context.loc[current_date].fillna(False).astype(bool)
            current_symbols = current_mask[current_mask].index.tolist()
        window_data = _build_window_data(
            full_data,
            definition.dependencies,
            execution_dates,
            current_date,
            current_index=current_index,
            symbols=current_symbols,
        )
        # ★ mask 注入位点: dep window 构造完, calc 调用前. mask 字段不会进入 window_data.
        if definition.masks:
            window_data = _apply_masks(
                window_data, definition.masks, mask_full_data,
                definition.dependencies, intraday_1min_fields,
            )
        if universe_context is not None:
            start_index = max(0, current_index - max_window + 1)
            dates = execution_dates[start_index: current_index + 1]
            window_data = dict(window_data)
            universe_window = universe_context.loc[dates, current_symbols]
            if hasattr(universe_window, "values") and hasattr(universe_window.values, "flags"):
                try:
                    universe_window.values.flags.writeable = False
                except ValueError:
                    pass
            window_data[MODEL_UNIVERSE_FIELD] = universe_window
        if _calc_accepts_meta:
            series = instance.calc(window_data, data_meta=field_meta_map)
        else:
            series = instance.calc(window_data)
        if not isinstance(series, pd.Series):
            raise TypeError(
                f"factor {factor_cls.__name__}.calc 在 {current_date} 返回 {type(series).__name__}, "
                "BaseFactor.calc 必须返回 pd.Series (该日截面). "
                "若需向量化整段计算请显式在 calc 内 .iloc[-1] 取截面 (e.g. close.pct_change(20).iloc[-1])."
            )
        rows[current_date] = series.reindex(current_symbols)
        if emit_every > 0 and (idx_out == 1 or idx_out % emit_every == 0 or idx_out == len(output_dates)):
            elapsed = time.perf_counter() - started
            emit_progress({
                "event": "execute_progress",
                "done": idx_out,
                "total": len(output_dates),
                "current_date": current_date,
                "elapsed_sec": round(elapsed, 2),
                "dates_per_sec": round(idx_out / elapsed, 4) if elapsed > 0 else None,
            })
        if log_every > 0 and (idx_out == 1 or idx_out % log_every == 0 or idx_out == len(output_dates)):
            print(
                f"[execute_factor] {factor_cls.__name__}: "
                f"{idx_out}/{len(output_dates)} date={current_date} "
                f"elapsed={time.perf_counter() - started:.1f}s",
                flush=True,
            )

    frame = pd.DataFrame(rows).T
    _normalize_date_index(frame)
    _normalize_symbol_columns(frame)
    frame = frame.astype(float, errors="ignore")
    if symbol_context is not None:
        membership = symbol_context.reindex(index=frame.index, columns=frame.columns)
        membership = membership.fillna(False).astype(bool)
        frame = frame.where(membership)
        frame.attrs["symbol_membership"] = membership
    if artifact_response_payload:
        frame.attrs["artifact_response"] = artifact_response_payload
    emit_progress({
        "event": "execute_done",
        "shape": [int(frame.shape[0]), int(frame.shape[1])],
        "elapsed_sec": round(time.perf_counter() - started, 2),
    })
    return frame


def _call_artifact_hook(
    instance: BaseFactor,
    request: FactorArtifactRequest,
) -> FactorArtifactResponse:
    """Call BaseFactor.handle_artifacts and normalize the response."""

    consumed = type(instance).handle_artifacts is not BaseFactor.handle_artifacts
    result = instance.handle_artifacts(request)
    if isinstance(result, FactorArtifactResponse):
        response = result
    elif result is None:
        response = FactorArtifactResponse()
    elif isinstance(result, dict):
        metrics = dict(result.get("metrics") or {})
        for key, value in result.items():
            if key not in {"skip_score", "artifact_only", "message", "metrics"}:
                metrics[key] = value
        response = FactorArtifactResponse(
            skip_score=bool(result.get("skip_score", result.get("artifact_only", False))),
            message=str(result.get("message") or ""),
            metrics=metrics,
        )
    elif isinstance(result, bool):
        response = FactorArtifactResponse(skip_score=bool(result))
    else:
        raise TypeError(
            f"{type(instance).__name__}.handle_artifacts 返回 {type(result).__name__}, "
            "必须返回 FactorArtifactResponse / dict / bool / None"
        )

    metrics = dict(response.metrics)
    metrics.setdefault("consumed", consumed)
    metrics.setdefault("commands", {k: list(v) for k, v in request.commands.items()})
    if not consumed and request.commands:
        metrics.setdefault(
            "warning",
            "factor.py 未覆盖 handle_artifacts; artifact 指令按 no-op 处理并继续 score 计算",
        )
    return FactorArtifactResponse(
        skip_score=response.skip_score,
        message=response.message,
        metrics=metrics,
    )


def _build_universe_context(
    factor_cls: type[BaseFactor],
    universe: Any,
    execution_dates: list[str],
    symbols: list[str],
    loader: Callable[[str], pd.DataFrame],
    *,
    region: str = "cn",
) -> pd.DataFrame:
    """Build an in-memory date × symbol membership panel for opt-in factors.

    The panel is a runtime context object, not a factor dependency. Standard
    index pools prefer per-universe membership matrices; interval views remain
    as a fallback for custom or not-yet-built pools. ``region`` (cn/hk/us, 与
    标准交易日历同一推断) 决定 ``all_market`` 用哪张全市场成员 matrix。
    """
    if universe is None:
        raise ValueError(
            f"factor {factor_cls.__name__} inject_universe=True, "
            "但 execute_factor 未收到 universe. 请在 FactorRunner.run 传 universe，"
            "或在因子类上声明 universe='csi_all' / 'index:<code>'."
        )

    index = pd.Index(execution_dates, name="date")
    columns = pd.Index(symbols, name="symbol")
    if getattr(universe, "pool", None) == "all_market":
        return _build_all_market_listed_context(loader, index, columns, region=region)

    try:
        members_by_date = universe.members_for_dates(execution_dates, strict=True)
    except TypeError:
        members_by_date = universe.members_for_dates(execution_dates)

    rows = []
    for date in execution_dates:
        members = {str(symbol) for symbol in members_by_date.get(str(date), [])}
        rows.append(columns.isin(members))
    return pd.DataFrame(rows, index=index, columns=columns, dtype=bool)


def _build_all_market_listed_context(
    loader: Callable[[str], pd.DataFrame],
    index: pd.Index,
    columns: pd.Index,
    *,
    region: str = "cn",
) -> pd.DataFrame:
    """用地区全市场 membership matrix (ALL_MARKET_MEMBERSHIP_MATRIX_BY_REGION) 或 A 股 listed_date 构造历史成分 mask."""
    membership_field = ALL_MARKET_MEMBERSHIP_MATRIX_BY_REGION.get(str(region or "cn").lower(), ALL_MARKET_MEMBERSHIP_FIELD)
    load_error: Exception | None = None
    try:
        membership = loader(membership_field).copy()
    except Exception as exc:  # noqa: BLE001
        load_error = exc
        membership = None
    if membership is not None:
        if isinstance(membership.index, pd.MultiIndex) and membership.index.nlevels == 2:
            membership = membership.sort_index().reset_index(level="biz_date", drop=True)
            membership = membership[~membership.index.duplicated(keep="last")]
        _normalize_date_index(membership)
        _normalize_symbol_columns(membership)
        return (
            membership.reindex(index=index, columns=columns)
            .fillna(False)
            .astype(bool)
        )

    if str(region or "cn").lower() != "cn":
        # 非 A 股地区没有 listed_date 回退路径: 成员 matrix 缺失即显式报错, 不能静默退回 A 股成员表
        raise ValueError(
            f"Universe.all_market ({region}) 需要全市场成员 matrix {membership_field!r}: "
            f"{type(load_error).__name__}: {load_error}. 请先构建该 matrix。"
        )
    try:
        listed = loader(ALL_MARKET_LISTED_DATE_FIELD).copy()
    except Exception as exc:  # noqa: BLE001
        raise ValueError(
            "Universe.all_market 需要 listed_date matrix 做 symbol PIT 裁剪: "
            f"{ALL_MARKET_LISTED_DATE_FIELD}. 请先走 /auto-data:matrix 构建该 matrix。"
        ) from exc
    if isinstance(listed.index, pd.MultiIndex) and listed.index.nlevels == 2:
        listed = listed.sort_index().reset_index(level="biz_date", drop=True)
        listed = listed[~listed.index.duplicated(keep="last")]
    _normalize_symbol_columns(listed)
    if listed.empty:
        return pd.DataFrame(False, index=index, columns=columns, dtype=bool)
    listed_row = listed.reindex(columns=columns).iloc[-1]
    listed_dates = pd.to_datetime(listed_row, errors="coerce")
    rows = []
    for current_date in index:
        current = pd.Timestamp(current_date)
        rows.append((listed_dates.notna() & (listed_dates <= current)).to_numpy())
    return pd.DataFrame(rows, index=index, columns=columns, dtype=bool)


_VALID_MASK_RULES = {"eq", "ne", "gt", "lt", "ge", "le", "isin", "notna", "isna"}


def _apply_masks(
    window_data: dict[str, pd.DataFrame],
    masks: tuple[Mask, ...],
    mask_full_data: dict[str, pd.DataFrame],
    dependencies: tuple[Dependency, ...],
    intraday_1min_fields: set[str],
) -> dict[str, pd.DataFrame]:
    """把 masks 应用到 window_data, 同 (date, symbol) 位置 NaN 化命中位置.

    ★ "left-join right 项" 语义: 仅写值不改结构 —
        - 返回新 dict, 与传入 window_data 同 keys、同 columns、同 index, 仅值变 NaN
        - mask 字段本身不进入返回 dict (calc 对此无感知)
        - dep 端 ndarray 已 writeable=False, 用 .where() 返回新 DataFrame, 不破坏原 view

    Args:
        window_data: _build_window_data 输出的 dict[dep_field -> (window × symbols)]
        masks: BaseFactor.masks 声明
        mask_full_data: 已加载并对齐到 daily_calendar 的 mask 字段 dict
        dependencies: 全部 Dependency (用于 applies_to=() 默认全局展开)
        intraday_1min_fields: 跳过 1min dep (日频 mask 与 1min 索引不兼容, 当前版本不支持)

    Raises:
        KeyError: mask 字段在窗口区间内日期缺失
        ValueError: rule 不是合法 method 也不是 Callable
        TypeError: callable rule 返回值不是 DataFrame
    """
    result = dict(window_data)
    for m in masks:
        mask_full = mask_full_data[m.field]
        # 目标字段集: applies_to 空 → 全局 (除 intraday_1min); 非空 → 显式限定
        if m.applies_to:
            target_fields = tuple(m.applies_to)
        else:
            target_fields = tuple(d.field for d in dependencies if d.field not in intraday_1min_fields)

        for tgt in target_fields:
            if tgt not in result:
                continue  # 显式限定但字段不存在 → 静默跳过 (允许 mask 复用到不同因子)
            if tgt in intraday_1min_fields:
                # 日频 mask 不直接套到 1min dep — 行数索引尺度不同, 当前版本不支持
                # (后续若需, 可在 1min dep 切片时按 date.normalize() 投射 mask)
                continue
            dep_win = result[tgt]
            if isinstance(dep_win.index, pd.MultiIndex) and "ann_date" in dep_win.index.names:
                ann_dates = pd.Index(
                    [str(v)[:10] for v in dep_win.index.get_level_values("ann_date")],
                    name="date",
                )
                mask_win = mask_full.reindex(ann_dates)
                mask_win.index = dep_win.index
            else:
                try:
                    mask_win = mask_full.loc[dep_win.index]
                except KeyError as e:
                    raise KeyError(
                        f"_apply_masks: mask {m.name or m.field!r} 字段 {m.field!r} 在窗口 "
                        f"[{list(dep_win.index)[0]}, {list(dep_win.index)[-1]}] 缺日期: {e}. "
                        f"数据层 mismatch — 检查 mask matrix 日历对齐."
                    ) from e
            mask_win = mask_win.reindex(columns=dep_win.columns)

            if callable(m.rule):
                truth = m.rule(mask_win)
                if not isinstance(truth, pd.DataFrame):
                    raise TypeError(
                        f"mask {m.name or m.field!r}: callable rule 必须返回 pd.DataFrame, "
                        f"收到 {type(truth).__name__}"
                    )
            elif isinstance(m.rule, str) and m.rule in _VALID_MASK_RULES:
                if m.rule == "eq":
                    truth = mask_win == m.value
                elif m.rule == "ne":
                    truth = mask_win != m.value
                elif m.rule == "gt":
                    truth = mask_win > m.value
                elif m.rule == "lt":
                    truth = mask_win < m.value
                elif m.rule == "ge":
                    truth = mask_win >= m.value
                elif m.rule == "le":
                    truth = mask_win <= m.value
                elif m.rule == "isin":
                    if not hasattr(m.value, "__iter__"):
                        raise ValueError(
                            f"mask {m.name or m.field!r}: rule='isin' 需 value 为可迭代, 收到 {type(m.value).__name__}"
                        )
                    truth = mask_win.isin(list(m.value))
                elif m.rule == "notna":
                    truth = mask_win.notna()
                else:  # isna
                    truth = mask_win.isna()
            else:
                raise ValueError(
                    f"mask {m.name or m.field!r}: 未知 rule {m.rule!r}; "
                    f"支持 {sorted(_VALID_MASK_RULES)} 或 Callable[[DataFrame], DataFrame]"
                )

            # 对齐到 dep_win 形状, NaN 视为 "不 mask" (保守: 数据缺失不应过滤掉因子值)
            truth = truth.reindex_like(dep_win).fillna(False).astype(bool)
            # ★ .where(~truth) 返回新 DataFrame, 不修改 dep_win 原 view (windows 已只读)
            result[tgt] = dep_win.where(~truth)
    return result


def _build_window_data(
    full_data: dict[str, pd.DataFrame],
    dependencies: tuple[Dependency, ...],
    execution_dates: list[str],
    current_date: str,
    *,
    current_index: int | None = None,
    symbols: list[str] | None = None,
) -> dict[str, pd.DataFrame]:
    """切到 current_date (含) 的 window 数据, 长度 = dep.window。

    ★ 前视防御核心: 切片上界严格为 current_index + 1 (Python 切片 end-exclusive),
       即包含当天但不含任何 T+1 之后的日期。

    intraday_1min dep 的切片语义: 取 current_date 及前 window-1 个交易日的**全部 1min 行**
    (每日 ~241 行), 返回 (~window*241, N_symbols) DataFrame.

    preserve_pit_history dep 的切片语义: 保留 `ann_date <= current_date` 的全部可见
    PIT 历史, 不用交易日窗口下界裁掉旧公告版本；报告期窗口在 calc 内按 `biz_date` 处理。
    """
    current_index = execution_dates.index(current_date) if current_index is None else current_index
    windows: dict[str, pd.DataFrame] = {}
    _set_readonly = True  # calc 是只读的 (P0 铁律), 设 numpy writeable=False 运行时保护
    for dependency in dependencies:
        start_index = max(0, current_index - dependency.window + 1)
        dates = execution_dates[start_index: current_index + 1]
        dep_symbols = None if getattr(dependency, "preserve_columns", False) else symbols
        if getattr(dependency, "intraday_1min", False):
            # intraday_1min: 取 dates 中所有交易日的全部 1min 行
            df_full = full_data[dependency.field]
            target_dates_ts = pd.to_datetime(dates)
            mask = df_full.index.normalize().isin(target_dates_ts)
            sliced = df_full.loc[mask]
            if sliced.empty:
                raise KeyError(
                    f"_build_window_data: intraday_1min 字段 {dependency.field!r} 在 "
                    f"{current_date} (含前 {dependency.window-1} 日) 无任何 1min 行."
                )
            windows[dependency.field] = _slice_symbol_columns(sliced, dep_symbols)
            continue
        if getattr(dependency, "preserve_pit_history", False):
            df_full = full_data[dependency.field]
            if not isinstance(df_full.index, pd.MultiIndex) or df_full.index.nlevels != 2:
                raise ValueError(
                    f"_build_window_data: 字段 {dependency.field!r} 声明 preserve_pit_history, "
                    "但 full_data 不是 MultiIndex(ann_date, biz_date)。"
                )
            ann_dates = pd.to_datetime(df_full.index.get_level_values("ann_date"))
            current_ts = pd.Timestamp(current_date)
            sliced = df_full.loc[ann_dates <= current_ts]
            windows[dependency.field] = _slice_symbol_columns(sliced, dep_symbols)
            continue
        # 原 daily dep 切片 (含 pit_anchor / as_industry_dummy / sparse_ffill 已 reindex 到日历)
        # ★ 前视防御核心: 严格 .loc 切片, 缺失日期立即 KeyError 暴露.
        # 跨字段日期 mismatch 是数据层 (raw_to_matrix) 的责任, 框架不容忍.
        # ★ 不做 .copy() — calc 是只读的 (P0 铁律), copy 开销在 intraday 因子中占 25%
        df_full = full_data[dependency.field]
        try:
            start_loc = df_full.index.get_loc(dates[0])
            end_loc = df_full.index.get_loc(current_date)
            if isinstance(start_loc, int) and isinstance(end_loc, int) and end_loc >= start_loc:
                if end_loc - start_loc + 1 == len(dates):
                    window = df_full.iloc[start_loc: end_loc + 1]
                else:
                    window = df_full.loc[dates]
            else:
                window = df_full.loc[dates]
            windows[dependency.field] = _slice_symbol_columns(window, dep_symbols)
        except KeyError as e:
            # ★ 防御性回退: 日历交集通常已在 _execute_basefactor 上层保证一致,
            #   此处兜底处理残留不一致 (如中国节假日), 退化为可用日期子集.
            df_index_set = set(df_full.index)
            valid_dates = [d for d in dates if d in df_index_set]
            if not valid_dates:
                raise KeyError(
                    f"_build_window_data: 字段 {dependency.field!r} 在 {current_date} 的窗口 "
                    f"[{dates[0]}, {dates[-1]}] 内无任何可用日期. "
                    f"数据层 mismatch — 检查 matrix 日历覆盖范围."
                ) from e
            import warnings
            missing = sorted(set(dates) - df_index_set)
            warnings.warn(
                f"_build_window_data: 字段 {dependency.field!r} 在 {current_date} 窗口中 "
                f"{len(missing)} 个日期不在 matrix 中 (如 {missing[0]}), 已跳过. "
                f"原因: 中国节假日 / 跨数据源日历不一致.",
                stacklevel=2,
            )
            windows[dependency.field] = _slice_symbol_columns(df_full.loc[valid_dates], dep_symbols)
    # ★ 运行时只读保护: 设 numpy writeable=False, calc 若修改数据立即抛 ValueError
    if _set_readonly:
        for df in windows.values():
            if hasattr(df, "values") and hasattr(df.values, "flags"):
                try:
                    df.values.flags.writeable = False
                except ValueError:
                    pass  # 部分 view 不支持 writeable 设置
    return windows


def _lookback_anchor(start_date: str, available_dates: list[str], lookback_days: int) -> str:
    """从 start_date 向前回看 lookback_days 个交易日, 返回锚点日期。"""
    if lookback_days <= 0:
        return start_date
    eligible = [d for d in available_dates if d < start_date]
    if len(eligible) < lookback_days:
        return available_dates[0]
    return eligible[-lookback_days]
