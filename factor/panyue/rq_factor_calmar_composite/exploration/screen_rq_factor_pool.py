#!/usr/bin/env python3
"""Factor-pool screening for rq_factor_calmar_composite.

This is an exploration script. It may read local standard factor cache and may
call RQData APIs for future incremental exploration, but it must not write
.data/raw or .data/matrix. Local standard factor cache is the default source.
"""
from __future__ import annotations

import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件仍使用旧 matrix 入口或直接 matrix parquet 路径。"
    " 单独维护、调整或跑通前必须迁移到 quant_core.data.matrix.MatrixAdapter/MatrixBuilder "
    "或 /auto-data:matrix CLI。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 旧入口仅作历史 research 兼容；维护时必须迁移到 quant_core.data.matrix。

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[4]
RESULTS_DIR = PROJECT_ROOT / "factor/panyue/rq_factor_calmar_composite/rounds/r1/results"
PANEL_DIR = RESULTS_DIR / "api_factor_panels"
RQ_CANDIDATE_PATH = RESULTS_DIR / "rq_factor_candidates.json"
LOCAL_CANDIDATE_PATH = RESULTS_DIR / "local_factor_candidates.json"
COMBINED_CANDIDATE_PATH = RESULTS_DIR / "legacy_plus_standard_factor_candidates.json"
LEGACY_FACTOR_ROUND_DIR = (
    PROJECT_ROOT
    / "factor/panyue/legacy_single_factors_daily/rounds/r8_full_replicable_all_market_20050104_20260602"
)
LEGACY_ROUNDS_ROOT = PROJECT_ROOT / "factor/panyue/legacy_single_factors_daily/rounds"
# cache_plus_legacy_r{N} source 族: legacy 轮次参数化, r109/r111/... 共用同一套枚举与输出命名
CACHE_PLUS_LEGACY_SOURCE_RE = re.compile(r"cache_plus_legacy_(r\d+)")


def legacy_round_dir(round_name: str) -> Path:
    round_dir = LEGACY_ROUNDS_ROOT / round_name
    if not (round_dir / "factors").exists():
        raise SystemExit(f"legacy round {round_name} has no factors/ dir: {round_dir}")
    return round_dir


def cache_plus_legacy_candidate_path(round_name: str) -> Path:
    return RESULTS_DIR / f"cache_plus_legacy_{round_name}_factor_candidates.json"
LEGACY_SCORE_SCOPES = {
    "score.parquet": "score",
    "score_original.parquet": "original",
    "score_n_raw.parquet": "n_raw",
    "score_raw.parquet": "raw",
    "score_non_neutralized.parquet": "non_neutralized",
    "score_n_close_nn.parquet": "n_close_nn",
    "score_market_industry_neutralized.parquet": "market_industry_neutralized",
    "score_market_neutralized.parquet": "market_neutralized",
    "score_n_close.parquet": "n_close",
    "score_pct_nn.parquet": "pct_nn",
    "score_pct.parquet": "pct",
}

DEFAULT_FACTOR_TYPES = (
    "eod_indicator",
    "operational_indicator",
    "cash_flow_indicator",
    "financial_indicator",
    "growth_indicator",
    "alpha101",
    "moving_average_indicator",
    "obos_indicator",
    "energy_indicator",
)
STATEMENT_FACTOR_TYPES = (
    "income_statement",
    "balance_sheet",
    "cash_flow_statement",
)
POOLS = {
    "all": "ricequant_cn_eq_stock_universe_1d_all_market_member",
    "csi1000": "ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member",
    "csi500": "ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member",
    "hs300": "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member",
}
MAT_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
WITHDRAWN_MARKERS = ("withdrawn", "retracted", "retired", "deleted")


@dataclass(frozen=True)
class ScreenParams:
    direction_start: str = "2010-01-01"
    backtest_start: str = "2018-01-01"
    end: str | None = None
    window_months: int = 12
    n_groups: int = 10
    max_long_names: int = 100
    n_selected: int = 10
    max_abs_corr: float = 0.6
    cost_rate: float = 0.002
    min_ic_months: int = 12
    min_window_months: int = 6


def ensure_project_path() -> None:
    root = str(PROJECT_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)


def init_rq():
    scripts = PROJECT_ROOT / "agent/skills/data/ricequant/scripts"
    sys.path.insert(0, str(scripts))
    import browse_rqdata  # type: ignore

    return browse_rqdata._init_rq()


def std_to_rq(code: str) -> str:
    if code.endswith(".SZ"):
        return f"{code[:6]}.XSHE"
    if code.endswith(".SH"):
        return f"{code[:6]}.XSHG"
    if code.endswith(".BJ"):
        return f"{code[:6]}.XBSE"
    return code


def factor_names(rq, *, include_statement: bool = False) -> list[str]:
    types = list(DEFAULT_FACTOR_TYPES)
    if include_statement:
        types.extend(STATEMENT_FACTOR_TYPES)
    names: list[str] = []
    for typ in types:
        names.extend(rq.get_all_factor_names(type=typ))
    return sorted(dict.fromkeys(names))


def cmd_list_factors(args: argparse.Namespace) -> None:
    rq = init_rq()
    counts = {"all": len(rq.get_all_factor_names())}
    for typ in DEFAULT_FACTOR_TYPES + STATEMENT_FACTOR_TYPES:
        counts[typ] = len(rq.get_all_factor_names(type=typ))
    names = factor_names(rq, include_statement=args.include_statement)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = {
        "include_statement": args.include_statement,
        "counts": counts,
        "factor_count": len(names),
        "factors": names,
    }
    RQ_CANDIDATE_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "factors"}, ensure_ascii=False, indent=2))
    print(f"wrote {RQ_CANDIDATE_PATH}")


def _standard_style_name(entity: dict) -> tuple[str, str] | None:
    source_path = entity.get("source_path") or ""
    parts = Path(source_path).parts
    # 新 code 域: .data/factor/code/<style>/<name>/v{N}
    if parts[:3] == (".data", "factor", "code") and len(parts) >= 5:
        style, name = parts[3], parts[4]
        if style and name:
            return style, name
    # 旧布局兼容: factor/standard/<style>/<name>
    if "standard" in parts:
        idx = parts.index("standard")
        if len(parts) > idx + 2:
            style, name = parts[idx + 1], parts[idx + 2]
            if style and name:
                return style, name
    return None


def _entity_has_soft_withdrawal(entity: dict, standard_dir: Path) -> bool:
    if (standard_dir / "WITHDRAWN.md").exists():
        return True

    status_text = " ".join(
        str(entity.get(key) or "").lower()
        for key in ("lifecycle_state", "audit_status", "validation_status")
    )
    if any(marker in status_text for marker in WITHDRAWN_MARKERS):
        return True

    meta = entity.get("meta")
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except json.JSONDecodeError:
            meta = {"raw": meta}
    if isinstance(meta, dict):
        if meta.get("withdrawn_at"):
            return True
        meta_text = json.dumps(meta, ensure_ascii=False).lower()
        if any(marker in meta_text for marker in ("withdrawn", "retracted")):
            return True
    return False


def local_factor_candidates() -> list[dict]:
    ensure_project_path()
    from quant_core.state_index import query

    rows: list[dict] = []
    for entity in query.list_entities("factor_standard", active_only=True):
        parsed = _standard_style_name(entity)
        if parsed is None:
            continue
        factor_code = entity.get("entity_code")
        if not factor_code:
            continue
        style, name = parsed
        standard_dir = PROJECT_ROOT / ".data/factor/code" / style / name
        score_path = PROJECT_ROOT / ".data/factor/result" / style / name / "score.parquet"
        if style.startswith(".") or name.startswith("."):
            continue
        if not score_path.exists():
            continue
        if _entity_has_soft_withdrawal(entity, standard_dir):
            continue
        rows.append(
            {
                "factor_code": factor_code,
                "factor_name": entity.get("display_name"),
                "style": style,
                "name": name,
                "score_path": str(score_path.relative_to(PROJECT_ROOT)),
                "source_path": entity.get("source_path"),
                "lifecycle_state": entity.get("lifecycle_state"),
                "audit_status": entity.get("audit_status"),
                "validation_status": entity.get("validation_status"),
                "last_date": str(entity.get("last_date") or ""),
            }
        )
    return sorted(rows, key=lambda row: str(row["factor_code"]))


def _is_readable_parquet(path: Path) -> tuple[bool, str]:
    try:
        import pyarrow.parquet as pq

        pq.ParquetFile(path)
        return True, ""
    except Exception as exc:  # noqa: BLE001 - candidate discovery records and skips bad artifacts.
        return False, f"{type(exc).__name__}: {exc}"


def legacy_factor_candidates(round_dir: Path = LEGACY_FACTOR_ROUND_DIR, *, validate_readable: bool = False) -> list[dict]:
    factors_dir = round_dir / "factors"
    if not factors_dir.exists():
        return []

    rows: list[dict] = []
    for factor_dir in sorted(p for p in factors_dir.iterdir() if p.is_dir()):
        base_code = factor_dir.name
        for filename, scope in LEGACY_SCORE_SCOPES.items():
            score_path = factor_dir / filename
            if not score_path.exists():
                continue
            if validate_readable:
                ok, reason = _is_readable_parquet(score_path)
                if not ok:
                    print(f"skip unreadable legacy score {score_path.relative_to(PROJECT_ROOT)}: {reason}")
                    continue
            factor_code = f"LEGACY_{base_code}__{scope}"
            rows.append(
                {
                    "factor_code": factor_code,
                    "factor_name": f"{base_code} ({scope})",
                    "style": "legacy_single_factors_daily",
                    "name": base_code,
                    "scope": scope,
                    "score_path": str(score_path.relative_to(PROJECT_ROOT)),
                    "source_path": str(round_dir.relative_to(PROJECT_ROOT)),
                    "lifecycle_state": "research_artifact",
                    "audit_status": "",
                    "validation_status": "",
                    "last_date": "",
                }
            )
    return rows


def legacy_plus_standard_candidates() -> list[dict]:
    return _merge_candidate_rows(local_factor_candidates() + legacy_factor_candidates())


def cache_plus_legacy_candidates(round_name: str) -> list[dict]:
    return _merge_candidate_rows(
        local_factor_candidates()
        + legacy_factor_candidates(legacy_round_dir(round_name), validate_readable=True)
    )


def _merge_candidate_rows(candidates: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for row in candidates:
        code = str(row["factor_code"])
        if code in seen:
            continue
        seen.add(code)
        out.append(row)
    return sorted(out, key=lambda row: str(row["factor_code"]))


def cmd_list_local_factors(args: argparse.Namespace) -> None:
    candidates = local_factor_candidates()
    if args.max_factors:
        candidates = candidates[: args.max_factors]
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = {
        "source": "local_standard_factor_cache",
        "filter": "active StateIndex entity + score cache exists + no WITHDRAWN.md + no meta.withdrawn_at",
        "factor_count": len(candidates),
        "factors": candidates,
    }
    LOCAL_CANDIDATE_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "source": out["source"],
                "factor_count": out["factor_count"],
                "factors": [row["factor_code"] for row in candidates[:20]],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print(f"wrote {LOCAL_CANDIDATE_PATH}")


def cmd_list_legacy_plus_standard_factors(args: argparse.Namespace) -> None:
    candidates = legacy_plus_standard_candidates()
    if args.max_factors:
        candidates = candidates[: args.max_factors]
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = {
        "source": "legacy_plus_standard",
        "filter": (
            "active standard factor score cache + existing legacy_single_factors_daily "
            "r8 score*.parquet artifacts; missing legacy scopes are not generated"
        ),
        "factor_count": len(candidates),
        "standard_count": sum(1 for row in candidates if row.get("lifecycle_state") != "research_artifact"),
        "legacy_count": sum(1 for row in candidates if row.get("lifecycle_state") == "research_artifact"),
        "legacy_round": str(LEGACY_FACTOR_ROUND_DIR.relative_to(PROJECT_ROOT)),
        "factors": candidates,
    }
    COMBINED_CANDIDATE_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "source": out["source"],
                "factor_count": out["factor_count"],
                "standard_count": out["standard_count"],
                "legacy_count": out["legacy_count"],
                "factors": [row["factor_code"] for row in candidates[:20]],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print(f"wrote {COMBINED_CANDIDATE_PATH}")


def cmd_list_cache_plus_legacy_factors(args: argparse.Namespace) -> None:
    round_name = args.legacy_round
    candidates = cache_plus_legacy_candidates(round_name)
    if args.max_factors:
        candidates = candidates[: args.max_factors]
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = {
        "source": f"cache_plus_legacy_{round_name}",
        "filter": (
            "active standard factor score cache + existing legacy_single_factors_daily "
            f"{round_name} score*.parquet artifacts; missing legacy scopes are not generated; "
            "unreadable legacy parquet files are skipped"
        ),
        "factor_count": len(candidates),
        "standard_count": sum(1 for row in candidates if row.get("lifecycle_state") != "research_artifact"),
        "legacy_count": sum(1 for row in candidates if row.get("lifecycle_state") == "research_artifact"),
        "legacy_round": str(legacy_round_dir(round_name).relative_to(PROJECT_ROOT)),
        "factors": candidates,
    }
    candidate_path = cache_plus_legacy_candidate_path(round_name)
    candidate_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "source": out["source"],
                "factor_count": out["factor_count"],
                "standard_count": out["standard_count"],
                "legacy_count": out["legacy_count"],
                "factors": [row["factor_code"] for row in candidates[:20]],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print(f"wrote {candidate_path}")


def load_matrix(name: str, *, start: str, end: str | None = None) -> pd.DataFrame:
    ensure_project_path()
    from quant_core.data.adapter import MatrixAdapter

    adapter = MatrixAdapter(matrix_root=PROJECT_ROOT / ".data/matrix")
    df = adapter.get_matrix(name, start=start, end=end, warn_stale=False)
    if not isinstance(df.index, pd.DatetimeIndex):
        df = df.copy()
        df.index = pd.to_datetime(df.index)
    return df.sort_index()


def month_ends(index: pd.DatetimeIndex, start: str, end: str | None) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(index).sort_values()
    idx = idx[idx >= pd.Timestamp(start)]
    if end:
        idx = idx[idx <= pd.Timestamp(end)]
    series = idx.to_series(index=idx)
    return pd.DatetimeIndex(series.groupby(idx.to_period("M")).last().to_list())


def next_trading_day(index: pd.DatetimeIndex, dt: pd.Timestamp) -> pd.Timestamp | None:
    pos = index.searchsorted(pd.Timestamp(dt), side="right")
    if pos >= len(index):
        return None
    return pd.Timestamp(index[pos])


def load_support(params: ScreenParams):
    price = load_matrix(MAT_CLOSE, start=params.direction_start, end=params.end).astype(float)
    months = month_ends(price.index, params.direction_start, params.end)
    entry_dates: dict[pd.Timestamp, pd.Timestamp] = {}
    for m in months:
        nxt = next_trading_day(price.index, m)
        if nxt is not None:
            entry_dates[pd.Timestamp(m)] = nxt
    ret_rows = []
    ret_index = []
    for m0, m1 in zip(months[:-1], months[1:]):
        e0 = entry_dates.get(pd.Timestamp(m0))
        e1 = entry_dates.get(pd.Timestamp(m1))
        if e0 is None or e1 is None:
            continue
        ret_rows.append(price.loc[e1] / price.loc[e0] - 1.0)
        ret_index.append(pd.Timestamp(m0))
    monthly_returns = pd.DataFrame(ret_rows, index=pd.DatetimeIndex(ret_index), columns=price.columns)

    memberships = {}
    for pool, matrix_name in POOLS.items():
        mem = load_matrix(matrix_name, start=params.direction_start, end=params.end)
        mem = mem.reindex(index=price.index).ffill().reindex(columns=price.columns).fillna(0.0)
        memberships[pool] = mem.astype(float).ne(0.0)
    return price, months, monthly_returns, memberships, entry_dates


def chunks(xs: list[str], size: int) -> Iterable[list[str]]:
    for i in range(0, len(xs), size):
        yield xs[i : i + size]


def cmd_fetch_monthly(args: argparse.Namespace) -> None:
    params = ScreenParams(direction_start=args.start, end=args.end)
    rq = init_rq()
    _, months, _, memberships, _ = load_support(params)
    all_symbols = memberships["all"].columns[memberships["all"].any(axis=0)].tolist()
    rq_ids = [std_to_rq(code) for code in all_symbols]
    if args.max_symbols:
        rq_ids = rq_ids[: args.max_symbols]

    if RQ_CANDIDATE_PATH.exists() and not args.refresh_candidates:
        candidates = json.loads(RQ_CANDIDATE_PATH.read_text(encoding="utf-8"))["factors"]
    else:
        candidates = factor_names(rq, include_statement=args.include_statement)
    if args.max_factors:
        candidates = candidates[: args.max_factors]

    PANEL_DIR.mkdir(parents=True, exist_ok=True)
    selected_months = [m for m in months if pd.Timestamp(args.start) <= m]
    if args.end:
        selected_months = [m for m in selected_months if m <= pd.Timestamp(args.end)]

    print(f"fetching {len(candidates)} factors x {len(rq_ids)} symbols x {len(selected_months)} month-ends")
    for dt in selected_months:
        dt_dir = PANEL_DIR / dt.strftime("%Y-%m-%d")
        dt_dir.mkdir(parents=True, exist_ok=True)
        for chunk_id, facs in enumerate(chunks(candidates, args.factor_chunk_size)):
            out_path = dt_dir / f"chunk_{chunk_id:04d}.parquet"
            if out_path.exists() and not args.force:
                continue
            if args.dry_run:
                print(f"dry-run fetch {dt.date()} chunk={chunk_id} n_factors={len(facs)}")
                continue
            df = rq.get_factor(
                rq_ids,
                facs,
                start_date=dt.date().isoformat(),
                end_date=dt.date().isoformat(),
                expect_df=True,
            )
            if df is None or len(df) == 0:
                pd.DataFrame(index=pd.Index([], name="secu_code"), columns=facs).to_parquet(out_path)
                continue
            frame = df.reset_index()
            code_col = "order_book_id" if "order_book_id" in frame.columns else frame.columns[0]
            frame["secu_code"] = frame[code_col].astype(str).map(std_to_rq)
            value_cols = [c for c in facs if c in frame.columns]
            panel = frame.set_index("secu_code")[value_cols].sort_index()
            panel.to_parquet(out_path)
            print(f"wrote {out_path} shape={panel.shape}")


def read_factor_panel(dt: pd.Timestamp, panel_dir: Path = PANEL_DIR) -> pd.DataFrame:
    dt_dir = panel_dir / pd.Timestamp(dt).strftime("%Y-%m-%d")
    files = sorted(dt_dir.glob("chunk_*.parquet"))
    if not files:
        return pd.DataFrame()
    panels = [pd.read_parquet(p) for p in files]
    panel = pd.concat(panels, axis=1).sort_index()
    panel.index = pd.Index([std_to_rq(str(code)) for code in panel.index], name=panel.index.name)
    if panel.index.has_duplicates:
        panel = panel.groupby(level=0).last()
    return panel


def _dedupe_columns(df: pd.DataFrame) -> pd.DataFrame:
    if not df.columns.has_duplicates:
        return df
    return df.T.groupby(level=0, sort=False).last().T


def _local_score_monthly_panel(candidate: dict, months: list[pd.Timestamp]) -> pd.DataFrame:
    path = PROJECT_ROOT / candidate["score_path"]
    df = pd.read_parquet(path)
    if df.empty:
        return pd.DataFrame()
    if not isinstance(df.index, pd.DatetimeIndex):
        df = df.copy()
        df.index = pd.to_datetime(df.index)
    df = df.sort_index()
    df.columns = [std_to_rq(str(code)) for code in df.columns]
    df = _dedupe_columns(df)
    month_index = pd.DatetimeIndex(months)
    combined_index = df.index.union(month_index).sort_values()
    return df.reindex(combined_index).ffill().reindex(month_index)


def read_local_factor_panels(
    candidates: list[dict],
    months: list[pd.Timestamp],
) -> dict[pd.Timestamp, pd.DataFrame]:
    month_values: dict[pd.Timestamp, dict[str, pd.Series]] = {
        pd.Timestamp(m): {} for m in months
    }
    for idx, candidate in enumerate(candidates, start=1):
        factor_code = str(candidate["factor_code"])
        try:
            monthly = _local_score_monthly_panel(candidate, months)
        except Exception as exc:  # noqa: BLE001 - exploration script reports and skips bad cache files.
            print(f"skip {factor_code}: failed to read {candidate['score_path']}: {exc}")
            continue
        valid_months = 0
        for m in monthly.index:
            row = monthly.loc[m].replace([np.inf, -np.inf], np.nan)
            if row.notna().sum() < 30:
                continue
            month_values[pd.Timestamp(m)][factor_code] = row
            valid_months += 1
        print(f"loaded local cache {idx}/{len(candidates)} {factor_code} valid_months={valid_months}")

    panels: dict[pd.Timestamp, pd.DataFrame] = {}
    for month, values in month_values.items():
        if values:
            panels[month] = pd.DataFrame(values).sort_index()
    return panels


def spearman(x: pd.Series, y: pd.Series, mask: pd.Series) -> float:
    idx = mask[mask].index
    xs = x.reindex(idx)
    ys = y.reindex(idx)
    valid = xs.notna() & ys.notna()
    if valid.sum() < 30:
        return np.nan
    return float(xs[valid].rank().corr(ys[valid].rank()))


def factor_direction(
    factor: str,
    pool: str,
    dt: pd.Timestamp,
    factor_cache: dict[pd.Timestamp, pd.DataFrame],
    monthly_returns: pd.DataFrame,
    memberships: dict[str, pd.DataFrame],
    months: list[pd.Timestamp],
    params: ScreenParams,
) -> float:
    hist = [m for m in months if m < dt and m in monthly_returns.index]
    ics = []
    for m in hist:
        panel = factor_cache.get(m)
        if panel is None or factor not in panel.columns:
            continue
        mask = memberships[pool].loc[m].reindex(monthly_returns.columns, fill_value=False).astype(bool)
        x = panel[factor]
        y = monthly_returns.loc[m]
        ics.append(spearman(x, y, mask))
    vals = pd.Series(ics).dropna()
    if len(vals) < params.min_ic_months:
        return np.nan
    mean_ic = float(vals.mean())
    if not np.isfinite(mean_ic) or mean_ic == 0:
        return np.nan
    return 1.0 if mean_ic > 0 else -1.0


def top_group_weights(score: pd.Series, mask: pd.Series, n_groups: int, max_names: int) -> pd.Series:
    idx = mask[mask].index
    values = score.reindex(idx).replace([np.inf, -np.inf], np.nan).dropna()
    if len(values) < n_groups:
        return pd.Series(dtype=float)
    n_long = max(1, min(max_names, int(math.ceil(len(values) / n_groups))))
    selected = values.sort_values(ascending=False).head(n_long).index
    return pd.Series(1.0 / len(selected), index=selected)


def append_compounded_return(out: dict[pd.Timestamp, float], dt: pd.Timestamp, ret: float) -> None:
    if not np.isfinite(ret):
        return
    dt = pd.Timestamp(dt)
    if dt in out:
        out[dt] = (1.0 + out[dt]) * (1.0 + float(ret)) - 1.0
    else:
        out[dt] = float(ret)


def long_returns_for_factor(
    factor: str,
    pool: str,
    eval_dt: pd.Timestamp,
    factor_cache: dict[pd.Timestamp, pd.DataFrame],
    price: pd.DataFrame,
    monthly_returns: pd.DataFrame,
    memberships: dict[str, pd.DataFrame],
    entry_dates: dict[pd.Timestamp, pd.Timestamp],
    months: list[pd.Timestamp],
    params: ScreenParams,
    direction_func=None,
) -> pd.Series:
    window = [m for m in months if m < eval_dt and m in monthly_returns.index][-params.window_months :]
    month_pos = {pd.Timestamp(m): i for i, m in enumerate(months)}
    prev_w = pd.Series(dtype=float)
    out = {}
    for m in window:
        panel = factor_cache.get(m)
        if panel is None or factor not in panel.columns:
            continue
        if direction_func is None:
            direction = factor_direction(factor, pool, m, factor_cache, monthly_returns, memberships, months, params)
        else:
            direction = direction_func(factor, pool, m)
        if not np.isfinite(direction):
            continue
        mask = memberships[pool].loc[m].reindex(panel.index, fill_value=False).astype(bool)
        weights = top_group_weights(direction * panel[factor], mask, params.n_groups, params.max_long_names)
        if weights.empty:
            continue
        idx = month_pos.get(pd.Timestamp(m))
        next_m = months[idx + 1] if idx is not None and idx + 1 < len(months) else None
        e0 = entry_dates.get(pd.Timestamp(m))
        e1 = entry_dates.get(pd.Timestamp(next_m)) if next_m is not None else None
        if e0 is None or e1 is None:
            continue
        union = weights.index.union(prev_w.index)
        turnover = float((weights.reindex(union, fill_value=0.0) - prev_w.reindex(union, fill_value=0.0)).abs().sum())
        append_compounded_return(out, e0, -params.cost_rate * turnover)
        period_prices = price.loc[(price.index >= e0) & (price.index <= e1), weights.index]
        daily_returns = period_prices.pct_change(fill_method=None).iloc[1:]
        for d, row in daily_returns.iterrows():
            gross = float((weights * row.reindex(weights.index).fillna(0.0)).sum())
            append_compounded_return(out, pd.Timestamp(d), gross)
        prev_w = weights
    return pd.Series(out).sort_index()


def calmar(daily_ret: pd.Series, min_months: int) -> float:
    r = daily_ret.dropna()
    min_days = max(1, min_months * 15)
    if len(r) < min_days:
        return np.nan
    nav = (1.0 + r).cumprod()
    ann = float(nav.iloc[-1] ** (252.0 / len(nav)) - 1.0)
    dd = float((1.0 - nav / nav.cummax()).max())
    if dd == 0:
        return 1e6 if ann > 0 else np.nan
    return ann / dd


def mean_abs_corr(
    factor_a: str,
    factor_b: str,
    pool: str,
    eval_dt: pd.Timestamp,
    dirs: dict[str, float],
    factor_cache: dict[pd.Timestamp, pd.DataFrame],
    memberships: dict[str, pd.DataFrame],
    months: list[pd.Timestamp],
    params: ScreenParams,
) -> float:
    window = [m for m in months if m < eval_dt][-params.window_months :]
    corrs = []
    for m in window:
        panel = factor_cache.get(m)
        if panel is None or factor_a not in panel.columns or factor_b not in panel.columns:
            continue
        mask = memberships[pool].loc[m].reindex(panel.index, fill_value=False).astype(bool)
        idx = mask[mask].index
        a = dirs[factor_a] * panel[factor_a].reindex(idx)
        b = dirs[factor_b] * panel[factor_b].reindex(idx)
        valid = a.notna() & b.notna()
        if valid.sum() < 30:
            continue
        corrs.append(float(a[valid].rank().corr(b[valid].rank())))
    vals = pd.Series(corrs).dropna()
    if vals.empty:
        return np.nan
    return abs(float(vals.mean()))


def precompute_direction_cache(
    factors: list[str],
    pools: list[str],
    factor_cache: dict[pd.Timestamp, pd.DataFrame],
    monthly_returns: pd.DataFrame,
    memberships: dict[str, pd.DataFrame],
    months: list[pd.Timestamp],
    params: ScreenParams,
) -> dict[tuple[str, str, pd.Timestamp], float]:
    """Vectorized PIT direction cache.

    Direction semantics match factor_direction(): for date T, use only IC samples
    from months strictly before T, and require at least min_ic_months non-null ICs.
    """

    direction_cache: dict[tuple[str, str, pd.Timestamp], float] = {}
    ic_months = [pd.Timestamp(m) for m in months if pd.Timestamp(m) in monthly_returns.index]
    for pool in pools:
        ic_frame = pd.DataFrame(index=pd.DatetimeIndex(ic_months), columns=factors, dtype=float)
        for idx, month in enumerate(ic_months, start=1):
            panel = factor_cache.get(month)
            if panel is None:
                continue
            available = [factor for factor in factors if factor in panel.columns]
            if not available:
                continue
            mask = memberships[pool].loc[month].reindex(panel.index, fill_value=False).astype(bool)
            symbol_index = mask[mask].index
            if len(symbol_index) < 30:
                continue
            y = monthly_returns.loc[month].reindex(symbol_index).replace([np.inf, -np.inf], np.nan)
            valid_y = y.notna()
            if int(valid_y.sum()) < 30:
                continue
            valid_index = y[valid_y].index
            x = panel[available].reindex(valid_index).replace([np.inf, -np.inf], np.nan)
            counts = x.notna().sum(axis=0)
            usable = counts[counts >= 30].index.tolist()
            if not usable:
                continue
            x_ranked = x[usable].rank()
            y_ranked = y.loc[valid_index].rank()
            ic_frame.loc[month, usable] = x_ranked.corrwith(y_ranked)
            if idx % 24 == 0 or idx == len(ic_months):
                print(f"precomputed IC pool={pool} months={idx}/{len(ic_months)}", flush=True)

        mean_ic = ic_frame.expanding(min_periods=params.min_ic_months).mean().shift(1)
        signs = np.sign(mean_ic).replace(0.0, np.nan)
        for factor in factors:
            series = signs[factor].dropna()
            for month, value in series.items():
                direction_cache[(pool, factor, pd.Timestamp(month))] = 1.0 if float(value) > 0 else -1.0
        print(
            f"precomputed PIT directions pool={pool} entries="
            f"{sum(1 for key in direction_cache if key[0] == pool)}",
            flush=True,
        )
    return direction_cache


def cmd_screen(args: argparse.Namespace) -> None:
    params = ScreenParams(
        direction_start=args.direction_start,
        backtest_start=args.backtest_start,
        end=args.end,
        window_months=args.window_months,
        n_selected=args.n_selected,
        max_abs_corr=args.max_abs_corr,
        cost_rate=args.cost_rate,
    )
    price, months_idx, monthly_returns, memberships, entry_dates = load_support(params)
    months = [pd.Timestamp(m) for m in months_idx if pd.Timestamp(m) in monthly_returns.index]
    eval_months = [m for m in months if m >= pd.Timestamp(params.backtest_start)]

    candidate_meta: dict[str, dict] = {}
    cache_plus_legacy_match = CACHE_PLUS_LEGACY_SOURCE_RE.fullmatch(args.source)
    if args.source in {"local", "legacy_plus_standard"} or cache_plus_legacy_match:
        if args.source == "local":
            candidates = local_factor_candidates()
        elif args.source == "legacy_plus_standard":
            candidates = legacy_plus_standard_candidates()
        else:
            candidates = cache_plus_legacy_candidates(cache_plus_legacy_match.group(1))
        if args.max_factors:
            candidates = candidates[: args.max_factors]
        if not candidates:
            raise SystemExit(f"no {args.source} factor cache candidates found")
        candidate_meta = {str(row["factor_code"]): row for row in candidates}
        factor_cache = read_local_factor_panels(candidates, months)
        if not factor_cache:
            raise SystemExit(f"no usable {args.source} factor cache panels found")
        factors = sorted(candidate_meta)
    elif args.source == "api":
        available_months = []
        factor_cache: dict[pd.Timestamp, pd.DataFrame] = {}
        for m in months:
            panel = read_factor_panel(m)
            if not panel.empty:
                factor_cache[m] = panel
                available_months.append(m)
        if not available_months:
            raise SystemExit(f"no API factor panels found under {PANEL_DIR}; run fetch-monthly first")
        factors = sorted(set().union(*(set(p.columns) for p in factor_cache.values())))
        if args.max_factors:
            factors = factors[: args.max_factors]
    else:
        raise SystemExit(
            f"unknown --source {args.source!r}; expect local | api | legacy_plus_standard | cache_plus_legacy_r{{N}}"
        )

    print(f"screening source={args.source} factors={len(factors)} eval_months={len(eval_months)}")

    all_rows = []
    composite_scores: dict[str, dict[pd.Timestamp, pd.Series]] = {pool: {} for pool in args.pools}
    direction_cache = precompute_direction_cache(
        factors, args.pools, factor_cache, monthly_returns, memberships, months, params
    )

    def cached_direction(factor: str, pool: str, dt: pd.Timestamp) -> float:
        key = (pool, factor, pd.Timestamp(dt))
        return direction_cache.get(key, np.nan)

    for pool in args.pools:
        for eval_dt in eval_months:
            eval_panel = factor_cache.get(eval_dt)
            if eval_panel is None:
                continue
            eval_mask = memberships[pool].loc[eval_dt].reindex(eval_panel.index, fill_value=False).astype(bool)
            metrics = []
            dirs: dict[str, float] = {}
            for factor in factors:
                if factor not in eval_panel.columns:
                    continue
                if eval_panel[factor].reindex(eval_mask[eval_mask].index).notna().sum() < 30:
                    continue
                direction = cached_direction(factor, pool, eval_dt)
                if not np.isfinite(direction):
                    continue
                dirs[factor] = direction
                lr = long_returns_for_factor(
                    factor, pool, eval_dt, factor_cache, price, monthly_returns, memberships, entry_dates, months, params,
                    direction_func=cached_direction,
                )
                c = calmar(lr, params.min_window_months)
                if np.isfinite(c):
                    metrics.append((factor, float(c)))
            metrics.sort(key=lambda x: x[1], reverse=True)

            selected: list[tuple[str, float]] = []
            for factor, c in metrics:
                too_corr = False
                for chosen, _ in selected:
                    corr = mean_abs_corr(
                        factor, chosen, pool, eval_dt, dirs, factor_cache, memberships, months, params
                    )
                    if np.isfinite(corr) and corr > params.max_abs_corr:
                        too_corr = True
                        break
                if not too_corr:
                    selected.append((factor, c))
                if len(selected) >= params.n_selected:
                    break
            positives = np.array([max(c, 0.0) for _, c in selected], dtype=float)
            if len(selected) == 0:
                continue
            if positives.sum() > 0:
                weights = positives / positives.sum()
            else:
                weights = np.full(len(selected), 1.0 / len(selected))
            if eval_panel is not None:
                idx = eval_mask[eval_mask].index
                components = []
                for (factor, _), weight in zip(selected, weights):
                    if factor not in eval_panel.columns:
                        continue
                    oriented = dirs[factor] * eval_panel[factor].reindex(idx)
                    rank_pct = oriented.rank(pct=True)
                    components.append(float(weight) * rank_pct)
                if components:
                    composite = pd.concat(components, axis=1).sum(axis=1, min_count=1)
                    composite_scores[pool][eval_dt] = composite.rename(f"{args.source}_{pool}")
            for rank, ((factor, c), weight) in enumerate(zip(selected, weights), start=1):
                all_rows.append(
                    {
                        "source": args.source,
                        "pool": pool,
                        "eval_date": eval_dt.date().isoformat(),
                        "rank": rank,
                        "factor": factor,
                        "factor_name": candidate_meta.get(factor, {}).get("factor_name"),
                        "style": candidate_meta.get(factor, {}).get("style"),
                        "score_path": candidate_meta.get(factor, {}).get("score_path"),
                        "direction": dirs[factor],
                        "calmar": c,
                        "weight": float(weight),
                    }
                )
            print(f"{pool} {eval_dt.date()} selected={len(selected)}")

    out = pd.DataFrame(all_rows)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / f"selected_factors_{args.source}.parquet"
    out.to_parquet(out_path)
    union = sorted(out["factor"].dropna().unique().tolist()) if not out.empty else []
    (RESULTS_DIR / f"selected_factor_union_{args.source}.json").write_text(
        json.dumps(
            {
                "source": args.source,
                "factor_count": len(union),
                "factors": union,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    composite_manifest = {"source": args.source, "pools": {}}
    for pool, rows in composite_scores.items():
        if not rows:
            continue
        score = pd.DataFrame(rows).T.sort_index()
        score.index.name = "date"
        score_path = RESULTS_DIR / f"composite_score_{args.source}_{pool}.parquet"
        score.to_parquet(score_path)
        composite_manifest["pools"][pool] = {
            "path": str(score_path.relative_to(PROJECT_ROOT)),
            "rows": int(score.shape[0]),
            "columns": int(score.shape[1]),
            "start": score.index.min().date().isoformat(),
            "end": score.index.max().date().isoformat(),
        }
    (RESULTS_DIR / f"composite_score_manifest_{args.source}.json").write_text(
        json.dumps(composite_manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"wrote {out_path} rows={len(out)} union={len(union)}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("list-factors")
    p.add_argument("--include-statement", action="store_true")
    p.set_defaults(func=cmd_list_factors)

    p = sub.add_parser("list-local-factors")
    p.add_argument("--max-factors", type=int)
    p.set_defaults(func=cmd_list_local_factors)

    p = sub.add_parser("list-legacy-plus-standard-factors")
    p.add_argument("--max-factors", type=int)
    p.set_defaults(func=cmd_list_legacy_plus_standard_factors)

    p = sub.add_parser("list-cache-plus-legacy-factors", aliases=["list-cache-plus-legacy-r109-factors"])
    p.add_argument("--legacy-round", default="r109", help="legacy_single_factors_daily 轮次, 如 r109/r111")
    p.add_argument("--max-factors", type=int)
    p.set_defaults(func=cmd_list_cache_plus_legacy_factors)

    p = sub.add_parser("fetch-monthly")
    p.add_argument("--start", default="2010-01-01")
    p.add_argument("--end")
    p.add_argument("--include-statement", action="store_true")
    p.add_argument("--refresh-candidates", action="store_true")
    p.add_argument("--factor-chunk-size", type=int, default=40)
    p.add_argument("--max-factors", type=int)
    p.add_argument("--max-symbols", type=int)
    p.add_argument("--force", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_fetch_monthly)

    p = sub.add_parser("screen")
    p.add_argument(
        "--source",
        default="local",
        help="local | api | legacy_plus_standard | cache_plus_legacy_r{N} (如 cache_plus_legacy_r111)",
    )
    p.add_argument("--direction-start", default="2010-01-01")
    p.add_argument("--backtest-start", default="2018-01-01")
    p.add_argument("--end")
    p.add_argument("--window-months", type=int, default=12)
    p.add_argument("--n-selected", type=int, default=10)
    p.add_argument("--max-abs-corr", type=float, default=0.6)
    p.add_argument("--cost-rate", type=float, default=0.002)
    p.add_argument("--max-factors", type=int)
    p.add_argument("--pools", nargs="+", default=list(POOLS), choices=list(POOLS))
    p.set_defaults(func=cmd_screen)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
