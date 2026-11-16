"""analysis_build — 因子参数网格 cell 的单元构建核心 (analysis 域唯一计算入口)

与 analysis_store (命名/寻址) 配对: store 管 "cell 在哪", build 管 "cell 怎么算"。
两个消费方共用同一实现, 保证口径不漂移:

- 跑批: data/pipeline/sources/factor_standard/analysis_grid.py (multiprocessing, 全因子 x canonical 网格)
- Web 按需: web/backend/routers/factor.py backtest-report (用户选中未缓存参数集时单 cell 实时构建)

设计要点:
- 共享面板 (close/tradeable/st/suspended/listed_date/industry/size/benchmark/universe 成分)
  由 load_shared_panels(start, end) 一次加载, 调用方自行决定进程级/请求级复用策略
- universe 支持集以本地成分 matrix 为准 (UNIVERSE_SPECS); csi800 无 000906 成分时按
  中证官方定义用 000300 ∪ 000905 并集合成
- benchmark 列必须显式命中, 不做静默 fallback (历史隐患: 列名不匹配时悄悄退到第一列)
- type=neutralized = 市值 (RQ 总市值 log OLS) + 行业 (申万一级) 双中性化
- 幂等: meta.json 的 (start, end, score_mtime, size_field, industry_scheme) 一致时可跳过
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    import pandas as pd

    from quant_core.factor.analysis_store import AnalysisCell

CELL_OUTPUT_ITEMS = ("summary", "group_nav", "long_nav", "ic_series", "coverage")

# 中性化数据源: type-neutralized = 市值 + 行业 (申万一级) 双中性化
# 市值用 RQ 总市值 (cn_cs_factor_1d 全量库, log 后截面 OLS 残差化, 同 Barra SIZE 口径)
SIZE_FIELD = "ricequant_cn_eq_stock_valuation_1d_market_cap"
INDUSTRY_SCHEME = "sw"

# universe → (成分 matrix 列表 取并集, benchmark 标签, benchmark close matrix, benchmark 列)
UNIVERSE_SPECS: dict[str, dict] = {
    "all_market": {
        "member_matrices": (),
        "benchmark": "881001.WI",
        # 2026-09-18: 原来指 wind_cn_eq_index_wanda_1d_s_dq_close (单指数 matrix),
        # 该 matrix 随 wind matrix 迁移收尾一并删除 —— 改指同源的全指数收盘矩阵,
        # 它含同一条 881001.WI 序列 (benchmark_col 已经在按列取)。
        "benchmark_field": "wind_cn_eq_index_1d_s_dq_close",
        "benchmark_col": "881001.WI",
    },
    "csi800": {
        # 中证800 官方定义 = 沪深300 ∪ 中证500, 本地无 000906 成分 matrix 时按定义并集合成
        "member_matrices": (
            "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member",
            "ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member",
        ),
        "benchmark": "000906.SH",
        "benchmark_field": "ricequant_cn_eq_index_quote_1d_close",
        "benchmark_col": "000906.XSHG",
    },
    "hs300": {
        "member_matrices": (
            "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member",
        ),
        "benchmark": "000300.SH",
        "benchmark_field": "ricequant_cn_eq_index_quote_1d_close",
        "benchmark_col": "000300.XSHG",
    },
    "csi500": {
        "member_matrices": (
            "ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member",
        ),
        "benchmark": "000905.SH",
        "benchmark_field": "ricequant_cn_eq_index_quote_1d_close",
        "benchmark_col": "000905.XSHG",
    },
    "csi1000": {
        "member_matrices": (
            "ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member",
        ),
        "benchmark": "000852.SH",
        "benchmark_field": "ricequant_cn_eq_index_quote_1d_close",
        "benchmark_col": "000852.XSHG",
    },
    "csi2000": {
        # 中证2000 (932000) 2023-08-11 发布。本地两个成分源 (gild / 米筐) 都**只从发布日起**有
        # 成分, 发布前全空 —— 不是回放错位, 是源头没回溯。用该域回测时 backtest.start
        # 必须 >= 2023-08-11, 否则前段池为空。成分用 gild 现成矩阵 (米筐只有 raw 未建矩阵)。
        "member_matrices": (
            "gild_cn_eq_stock_universe_1d_csi2000_member",
        ),
        "benchmark": "932000.CSI",
        "benchmark_field": "ricequant_cn_eq_index_quote_1d_close",
        "benchmark_col": "932000.INDX",
        "min_start": "2023-08-11",
    },
}


def supported_universes() -> tuple[str, ...]:
    return tuple(UNIVERSE_SPECS)


def engine_version() -> str:
    try:
        from importlib.metadata import version

        return version("alchemist-quant-hub")
    except Exception:  # noqa: BLE001
        return "unknown"


def _load_bool_union(adapter, names: tuple[str, ...], start: str, end: str):
    import pandas as pd

    merged = None
    for name in names:
        frame = adapter.get_matrix(name, start=start, end=end, warn_stale=False)
        if not isinstance(frame.index, pd.DatetimeIndex):
            frame = frame.copy()
            frame.index = pd.to_datetime(frame.index)
        flag = frame.fillna(0).astype("float64").ne(0.0)
        if merged is None:
            merged = flag
        else:
            cols = merged.columns.union(flag.columns)
            idx = merged.index.union(flag.index)
            merged = (
                merged.reindex(index=idx, columns=cols, fill_value=False)
                | flag.reindex(index=idx, columns=cols, fill_value=False)
            )
    return merged


def load_shared_panels(start: str, end: str) -> dict:
    """一次性加载全部 cell 共用的行情/状态/中性化/基准/成分面板。

    跑批方在 worker initializer 调用一次; Web 方按 (start, end) 窗口缓存复用。
    """
    import pandas as pd
    from quant_core.data.matrix import MatrixAdapter
    from quant_core.factor.backtest import (
        FactorScoreBacktestParams,
        _load_close_frame,
        _load_matrix_field,
        _normalize_frame,
        _resolve_industry_field,
    )

    adapter = MatrixAdapter()
    probe = FactorScoreBacktestParams(rebalance_period=10)
    # close 加载窗口前置 40 自然日缓冲 (entry/pct_change 基点); probe 列必须是全市场列集
    # (_load_close_frame 按 score.columns 限制加载列), 用 1 日切片取 close matrix 全列
    pad_start = (pd.Timestamp(start) - pd.Timedelta(days=40)).date().isoformat()
    all_cols = adapter.get_matrix(probe.close_field, start=end, end=end, warn_stale=False).columns
    window_probe = pd.DataFrame(
        index=pd.DatetimeIndex([pd.Timestamp(pad_start), pd.Timestamp(end)]),
        columns=all_cols,
        dtype="float64",
    )

    close = _load_close_frame(probe, window_probe, close=None, data_loader=None)
    panels: dict = {"close": close, "window": (start, end)}
    for key, field in (
        ("tradeable", probe.tradeable_field),
        ("st", probe.st_field),
        ("suspended", probe.suspended_field),
    ):
        panels[key] = _load_matrix_field(field, window_probe, probe, data_loader=None, name=key, columns=None)

    # listed_date 是静态表, 全量加载, per-factor 转 listed_days
    panels["listed_date"] = adapter.get_matrix(probe.listed_date_field, warn_stale=False)

    industry_field = _resolve_industry_field(
        FactorScoreBacktestParams(rebalance_period=10, neutralize_industry=True, industry_scheme=INDUSTRY_SCHEME)
    )
    panels["industry"] = _normalize_frame(
        adapter.get_matrix(industry_field, start=pad_start, end=end, warn_stale=False), "industry"
    )
    panels["industry_field"] = industry_field
    panels["size"] = _normalize_frame(
        adapter.get_matrix(SIZE_FIELD, start=pad_start, end=end, warn_stale=False), "size"
    )

    benchmarks: dict[str, pd.Series] = {}
    universes: dict[str, pd.DataFrame | None] = {}
    for pool, spec in UNIVERSE_SPECS.items():
        bm = adapter.get_matrix(spec["benchmark_field"], start=pad_start, end=end, warn_stale=False)
        col = spec["benchmark_col"]
        if col not in bm.columns:
            raise KeyError(
                f"universe {pool!r} 基准列 {col!r} 不在 {spec['benchmark_field']} 中; "
                "拒绝静默 fallback, 请修正 UNIVERSE_SPECS.benchmark_col"
            )
        series = bm[col]
        series.index = pd.to_datetime(series.index)
        benchmarks[pool] = series.sort_index().astype(float)
        universes[pool] = (
            _load_bool_union(adapter, spec["member_matrices"], pad_start, end)
            if spec["member_matrices"]
            else None
        )
    panels["benchmarks"] = benchmarks
    panels["universes"] = universes
    return panels


def cell_meta(
    cell: "AnalysisCell",
    *,
    factor_code: str,
    start: str,
    end: str,
    score_mtime: float,
    score_last_date: str,
    universe_source: str,
) -> dict:
    neutralized = cell.type == "neutralized"
    return {
        "factor_code": factor_code,
        "cell": cell.name,
        "params": cell.to_dict(),
        "start": start,
        "end": end,
        "score_mtime": round(float(score_mtime), 3),
        "score_last_date": score_last_date,
        "universe_source": universe_source,
        "size_field": SIZE_FIELD if neutralized else None,
        "industry_scheme": INDUSTRY_SCHEME if neutralized else None,
        "engine": "quant_core.factor.backtest.run_score_backtest",
        "engine_version": engine_version(),
        "output_items": list(CELL_OUTPUT_ITEMS),
        "built_at": datetime.now().isoformat(timespec="seconds"),
    }


def read_cell_meta(cell_dir: Path) -> dict:
    meta_path = cell_dir / "meta.json"
    if not meta_path.exists():
        return {}
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def resolve_build_window(cell_dir: Path, start: str, end: str) -> tuple[str, str]:
    """重建窗口 = 请求窗口 ∪ cell 既有窗口 (只扩不缩)。

    Web 按需扩窗 (用户拉长起止时间) 与跑批增量 (end 推进) 共用: 跑批每日重算
    不会把用户扩出的宽窗口缩回, 用户缩短区间也不会丢已缓存的长历史。
    """
    meta = read_cell_meta(cell_dir)
    meta_start = str(meta.get("start") or "")[:10]
    meta_end = str(meta.get("end") or "")[:10]
    build_start = min(start, meta_start) if meta_start else start
    build_end = max(end, meta_end) if meta_end else end
    return build_start, build_end


def should_skip_cell(cell_dir: Path, cell: "AnalysisCell", *, start: str, end: str, score_mtime: float) -> bool:
    """幂等判断: meta 窗口覆盖请求窗口且 (score 水位, 中性化数据源) 一致时跳过重算。

    窗口用覆盖语义 (meta.start <= start 且 meta.end >= end) 而非完全相等 —
    cell 窗口被按需扩宽后, 更窄的请求 (含每日跑批的 canonical 窗口) 直接命中。
    """
    if not (cell_dir / "group_nav.parquet").exists():
        return False
    meta = read_cell_meta(cell_dir)
    if not meta:
        return False
    meta_start = str(meta.get("start") or "")[:10]
    meta_end = str(meta.get("end") or "")[:10]
    neutralized = cell.type == "neutralized"
    return (
        bool(meta_start)
        and bool(meta_end)
        and meta_start <= start
        and meta_end >= end
        and abs(float(meta.get("score_mtime", -1)) - float(score_mtime)) < 0.5
        # 中性化数据源变更时旧 cell 自动失效重跑 (旧 meta 缺字段 → 不匹配)
        and meta.get("size_field") == (SIZE_FIELD if neutralized else None)
        and meta.get("industry_scheme") == (INDUSTRY_SCHEME if neutralized else None)
    )


def build_factor_cell(
    score: "pd.DataFrame",
    cell: "AnalysisCell",
    cell_dir: Path,
    panels: dict,
    *,
    factor_code: str,
    start: str,
    end: str,
    score_mtime: float,
    score_last_date: str,
    listed_days: "pd.DataFrame | None" = None,
) -> None:
    """构建单个 cell: legacy 标准回测 + 产物落盘 + meta.json。

    score 须已 _normalize_frame; listed_days 缺省时从 panels['listed_date'] 派生
    (跑批方按因子复用同一 listed_days 时显式传入)。
    """
    from quant_core.factor.backtest import (
        FactorScoreBacktestParams,
        _listed_days_from_dates,
        run_score_backtest,
    )

    if cell.universe not in UNIVERSE_SPECS:
        raise ValueError(
            f"universe {cell.universe!r} 不在支持集 {sorted(UNIVERSE_SPECS)} (本地缺成分 matrix)"
        )
    spec = UNIVERSE_SPECS[cell.universe]
    universe_source = " ∪ ".join(spec["member_matrices"]) if spec["member_matrices"] else "all_market"
    neutralized = cell.type == "neutralized"
    if listed_days is None:
        listed_days = _listed_days_from_dates(panels["listed_date"], panels["close"].index, score.columns)

    params = FactorScoreBacktestParams(
        rebalance_mode=cell.rebalance_mode,
        rebalance_period=int(cell.forward) if cell.rebalance_mode == "fixed_interval" else None,
        n_groups=int(cell.groups),
        start=start,
        end=end,
        universe=None if cell.universe == "all_market" else cell.universe,
        benchmark=spec["benchmark"],
        benchmark_field=spec["benchmark_field"],
        winsorize_sigma=3.0 if neutralized else None,
        neutralize_industry=neutralized,
        neutralize_size=neutralized,
        industry_scheme=INDUSTRY_SCHEME if neutralized else None,
        industry_field=panels["industry_field"] if neutralized else None,
        size_field=SIZE_FIELD if neutralized else None,
        output_items=CELL_OUTPUT_ITEMS,
        write_processed_score=False,
    )
    run_score_backtest(
        score,
        cell_dir,
        params,
        close=panels["close"],
        benchmark_close=panels["benchmarks"][cell.universe],
        target_universe=panels["universes"][cell.universe],
        tradeable=panels["tradeable"],
        st=panels["st"],
        suspended=panels["suspended"],
        listed_days=listed_days,
        industry=panels["industry"] if neutralized else None,
        size=panels["size"] if neutralized else None,
        write_charts=False,
    )
    (cell_dir / "meta.json").write_text(
        json.dumps(
            cell_meta(
                cell,
                factor_code=factor_code,
                start=start,
                end=end,
                score_mtime=score_mtime,
                score_last_date=score_last_date,
                universe_source=universe_source,
            ),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
