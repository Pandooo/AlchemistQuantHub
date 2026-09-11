"""行情面板加载 — 把 matrix 层的原始价格 / 复权因子 / 约束数据装配成 `MarketPanels`。

只在这里碰数据层 (MatrixAdapter 或调用方 data_loader), 引擎本身 0 数据耦合。
同一进程内按 (字段, 区间, 标的集合) 做小容量缓存: 一个 round 里几十个因子共用同一份
行情, 逐因子重复读 parquet 才是向量化路径的真正瓶颈。
"""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping
from typing import Any

import numpy as np
import pandas as pd

from quant_core.lightbacktest.engine import MarketPanels, LightBacktestConfig
from quant_core.data.rqalpha_bridge.constraints import BacktestConstraints

__all__ = [
    "DEFAULT_MARKET_FIELDS",
    "clear_panel_cache",
    "load_market_panels",
    "required_panel_fields",
]

# 与 rqalpha_group_backtest.STOCK_FIELDS 同源的米筐日线字段 (向量化路径直接读 matrix)
DEFAULT_MARKET_FIELDS: dict[str, str] = {
    "close": "ricequant_cn_eq_stock_quote_1d_close",
    "adj_factor": "ricequant_cn_eq_stock_quote_1d_adj_factor",
    "open": "ricequant_cn_eq_stock_quote_1d_open",
    "volume": "ricequant_cn_eq_stock_quote_1d_volume",
    "prev_close": "ricequant_cn_eq_stock_quote_1d_prev_close",
    "limit_up": "ricequant_cn_eq_stock_quote_1d_limit_up",
    "limit_down": "ricequant_cn_eq_stock_quote_1d_limit_down",
    "suspended": "ricequant_cn_eq_stock_quote_1d_suspended",
}

_CACHE_MAX = 24
_panel_cache: "OrderedDict[tuple[Any, ...], pd.DataFrame]" = OrderedDict()


def clear_panel_cache() -> None:
    _panel_cache.clear()


def required_panel_fields(
    constraints: BacktestConstraints | Mapping[str, Any] | None,
    config: LightBacktestConfig | None = None,
) -> set[str]:
    """按约束开关决定需要加载哪些面板 (close 恒需; 其余按需)。"""
    bc = constraints if isinstance(constraints, BacktestConstraints) else BacktestConstraints.from_dict(constraints)
    cfg = config or LightBacktestConfig.from_constraints(bc)
    fields = {"close"}
    if cfg.corporate_actions == "adj_factor":
        fields.add("adj_factor")
    if cfg.price_type == "open":
        fields.add("open")
    if cfg.price_limit:
        if bc.price_limit.mode == "derived":
            fields.add("prev_close")
        else:
            fields.update({"limit_up", "limit_down"})
    if cfg.suspension and bc.suspension.mode == "matrix":
        fields.add("suspended")
    if cfg.inactive_limit or cfg.volume_limit_pct is not None:
        fields.add("volume")
    return fields


def _symbols_key(symbols: Iterable[str]) -> str:
    joined = "\x1f".join(str(s) for s in symbols)
    return hashlib.sha1(joined.encode("utf-8")).hexdigest()


def _normalize(frame: pd.DataFrame) -> pd.DataFrame:
    """双 index (ann_date, biz_date) → 单日期 index; 行情类 ann==biz, 直接取 ann_date。"""
    from quant_core.factor.backtest import _normalize_frame

    return _normalize_frame(frame, "panel")


def _load_one(
    matrix_name: str,
    *,
    symbols: list[str],
    start: str,
    end: str,
    data_loader: Callable[[str], pd.DataFrame] | None,
    matrix_root: str | None,
    use_cache: bool,
) -> pd.DataFrame:
    key = (matrix_name, start, end, _symbols_key(symbols), matrix_root, data_loader is None)
    if use_cache and key in _panel_cache:
        _panel_cache.move_to_end(key)
        return _panel_cache[key]
    if data_loader is not None:
        frame = _normalize(data_loader(matrix_name))
        frame = frame.loc[(frame.index >= pd.Timestamp(start)) & (frame.index <= pd.Timestamp(end))]
        frame = frame.reindex(columns=[c for c in symbols if c in frame.columns])
    else:
        from quant_core.data.matrix import MatrixAdapter

        adapter = MatrixAdapter(matrix_root=matrix_root) if matrix_root else MatrixAdapter()
        frame = _normalize(
            adapter.get_matrix(matrix_name, start=start, end=end, columns=list(symbols), warn_stale=False)
        )
    frame = frame.sort_index()
    if use_cache:
        _panel_cache[key] = frame
        while len(_panel_cache) > _CACHE_MAX:
            _panel_cache.popitem(last=False)
    return frame


def load_market_panels(
    *,
    symbols: Iterable[str],
    start: str | pd.Timestamp,
    end: str | pd.Timestamp,
    constraints: BacktestConstraints | Mapping[str, Any] | None = None,
    config: LightBacktestConfig | None = None,
    fields: Mapping[str, str] | None = None,
    data_loader: Callable[[str], pd.DataFrame] | None = None,
    matrix_root: str | None = None,
    use_cache: bool = True,
) -> MarketPanels:
    """装配执行层行情面板。

    Args:
        symbols: 标的列表 (matrix 列名口径, 如 `000001.XSHE`)。
        start / end: 面板区间 (含)。
        constraints: 决定要不要加载涨跌停 / 停牌 / 成交量面板; None = 全关只读 close+adj。
        config: 引擎参数 (决定复权/执行价类型是否需要 adj_factor/open); None 时由 constraints 派生。
        fields: 字段名覆盖 {逻辑名: matrix unique_name}; `constraints.price_limit.limit_up_field`
            等显式字段优先级更高。
        data_loader: 调用方自带的 `field → DataFrame` 加载器 (与 run_score_backtest 同约定)。
    """
    bc = constraints if isinstance(constraints, BacktestConstraints) else BacktestConstraints.from_dict(constraints)
    cfg = config or LightBacktestConfig.from_constraints(bc)
    names = dict(DEFAULT_MARKET_FIELDS)
    if fields:
        names.update({k: v for k, v in fields.items() if v})
    if bc.price_limit.mode == "matrix":
        if bc.price_limit.limit_up_field:
            names["limit_up"] = bc.price_limit.limit_up_field
        if bc.price_limit.limit_down_field:
            names["limit_down"] = bc.price_limit.limit_down_field
    if bc.suspension.mode == "matrix" and bc.suspension.field:
        names["suspended"] = bc.suspension.field

    symbols = [str(s) for s in symbols]
    start_s = pd.Timestamp(start).strftime("%Y-%m-%d")
    end_s = pd.Timestamp(end).strftime("%Y-%m-%d")
    need = required_panel_fields(bc, cfg)

    def get(field: str) -> pd.DataFrame | None:
        if field not in need:
            return None
        return _load_one(
            names[field], symbols=symbols, start=start_s, end=end_s,
            data_loader=data_loader, matrix_root=matrix_root, use_cache=use_cache,
        )

    close = get("close")
    if close is None or close.empty:
        raise ValueError(f"close 面板为空: {names['close']} {start_s}~{end_s}")
    close = close.reindex(columns=[c for c in symbols if c in close.columns])
    missing = len(symbols) - close.shape[1]
    suspended = get("suspended")
    if suspended is not None:
        suspended = suspended.reindex(index=close.index, columns=close.columns).fillna(0).astype(float) > 0
    panels = MarketPanels.from_frames(
        close,
        adj_factor=get("adj_factor"),
        open_=get("open"),
        volume=get("volume"),
        prev_close=get("prev_close"),
        limit_up=get("limit_up"),
        limit_down=get("limit_down"),
        suspended=suspended,
    )
    if cfg.price_limit and bc.price_limit.mode == "derived":
        panels.derive_price_limits(bc.price_limit.board_pcts)
    panels.diagnostics = {  # type: ignore[attr-defined]
        "fields": {k: names[k] for k in sorted(need)},
        "symbols_requested": len(symbols),
        "symbols_missing_in_close": int(missing),
        "n_dates": int(len(close.index)),
    }
    return panels


def panel_summary(panels: MarketPanels) -> dict[str, Any]:
    """面板健康摘要 (供 diagnostics / 测试)。"""
    close_valid = np.isfinite(panels.close) & (panels.close > 0)
    out: dict[str, Any] = {
        "dates": [str(panels.dates[0].date()), str(panels.dates[-1].date())],
        "n_dates": int(len(panels.dates)),
        "n_symbols": int(len(panels.symbols)),
        "close_valid_ratio": float(close_valid.mean()) if close_valid.size else 0.0,
        "has": {k: getattr(panels, k) is not None for k in ("adj_factor", "open_", "volume", "prev_close", "limit_up", "limit_down", "suspended")},
    }
    if getattr(panels, "diagnostics", None):
        out["load"] = panels.diagnostics  # type: ignore[attr-defined]
    return out
