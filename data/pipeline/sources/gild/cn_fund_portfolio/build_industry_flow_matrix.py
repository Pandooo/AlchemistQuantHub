"""Build TEAM fund portfolio industry flow matrices from Gild raw holdings."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.adapter import MatrixAdapter, raw_to_matrix


ROOT = Path(__file__).resolve().parents[5]
RAW_PORTFOLIO_DIR = ROOT / ".data" / "raw" / "gild" / "cn_fund_portfolio"
RAW_BASICINFO = ROOT / ".data" / "raw" / "gild" / "cn_fund_basicinfo" / "all.parquet"
MATRIX_ROOT = ROOT / ".data" / "matrix"

INDUSTRY_STATE_MATRIX = "gild_cn_eq_stock_industry_zx1_firstindustrycode"
INDEX_INDUSTRY_MAP_MATRIX = "gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode"

MATRIX_BUY_RATIO = "gild_cn_eq_industry_fund_portfolio_quarterly_buy_ratio"
MATRIX_N_COUNT = "gild_cn_eq_industry_fund_portfolio_quarterly_n_count"

ACTIVE_EQUITY_FUND_TYPES = {1101, 1103}  # 股票型, 混合型
NON_INDEX_INVESTMENT_TYPE = 16
SIGNIFICANT_DELTA_THRESHOLD = 0.05


def _load_active_equity_funds() -> set[str]:
    if not RAW_BASICINFO.exists():
        raise FileNotFoundError(f"missing raw file: {RAW_BASICINFO}")
    cols = ["secucode", "fundtypecode", "investmenttype"]
    basic = pd.read_parquet(RAW_BASICINFO, columns=cols)
    active = basic.loc[
        basic["fundtypecode"].isin(ACTIVE_EQUITY_FUND_TYPES)
        & (basic["investmenttype"] == NON_INDEX_INVESTMENT_TYPE),
        "secucode",
    ]
    return set(active.astype(str).str.zfill(6))


def _load_portfolio(active_funds: set[str]) -> pd.DataFrame:
    paths = sorted(RAW_PORTFOLIO_DIR.glob("*.parquet"))
    if not paths:
        raise FileNotFoundError(f"missing parquet files: {RAW_PORTFOLIO_DIR}")
    cols = [
        "fundcode",
        "stockcode",
        "reportdate",
        "infopubldate",
        "ratioinnv",
        "sharesholding",
        "changeofsharesholding",
    ]
    frames = []
    for path in paths:
        part = pd.read_parquet(path, columns=cols)
        part["fundcode"] = part["fundcode"].astype(str).str.zfill(6)
        part = part[part["fundcode"].isin(active_funds)]
        if not part.empty:
            frames.append(part)

    if not frames:
        return pd.DataFrame(columns=cols)
    df = pd.concat(frames, ignore_index=True)
    if df.empty:
        return df
    df["stockcode"] = df["stockcode"].astype(str).str.zfill(6)
    df["reportdate"] = pd.to_datetime(df["reportdate"], errors="coerce").dt.normalize()
    df["infopubldate"] = pd.to_datetime(df["infopubldate"], errors="coerce").dt.normalize()
    df["ratioinnv"] = pd.to_numeric(df["ratioinnv"], errors="coerce")
    df["sharesholding"] = pd.to_numeric(df["sharesholding"], errors="coerce")
    df["changeofsharesholding"] = pd.to_numeric(
        df["changeofsharesholding"], errors="coerce"
    )
    df = df.dropna(subset=["fundcode", "stockcode", "reportdate", "infopubldate", "ratioinnv"])
    df = df[df["stockcode"].str.fullmatch(r"\d{6}")]

    # Rare duplicate rows can appear through multiple disclosure dimensions.
    grouped = (
        df.groupby(["fundcode", "reportdate", "infopubldate", "stockcode"], as_index=False)
        .agg(
            ratioinnv=("ratioinnv", "sum"),
            sharesholding=("sharesholding", "sum"),
            changeofsharesholding=("changeofsharesholding", "sum"),
        )
        .sort_values(["fundcode", "reportdate", "infopubldate", "stockcode"])
    )
    return grouped


def _build_deltas(holdings: pd.DataFrame) -> pd.DataFrame:
    rows: list[pd.DataFrame] = []
    for fundcode, fund_df in holdings.groupby("fundcode", sort=False):
        periods = (
            fund_df[["reportdate", "infopubldate"]]
            .drop_duplicates()
            .sort_values(["reportdate", "infopubldate"])
        )
        prev: pd.Series | None = None
        prev_shares: pd.Series | None = None
        for period in periods.itertuples(index=False):
            mask = (fund_df["reportdate"] == period.reportdate) & (
                fund_df["infopubldate"] == period.infopubldate
            )
            current_df = fund_df.loc[mask, ["stockcode", "ratioinnv", "sharesholding"]]
            current = current_df.set_index("stockcode")["ratioinnv"]
            current_shares = current_df.set_index("stockcode")["sharesholding"]
            if prev is None:
                prev = current
                prev_shares = current_shares
                continue

            stocks = current.index.union(prev.index)
            cur = current.reindex(stocks).fillna(0.0)
            prv = prev.reindex(stocks).fillna(0.0)
            delta = cur - prv

            cur_shares = current_shares.reindex(stocks).fillna(0.0)
            prv_shares = (
                prev_shares.reindex(stocks).fillna(0.0)
                if prev_shares is not None
                else pd.Series(0.0, index=stocks)
            )
            share_delta = cur_shares - prv_shares

            out = pd.DataFrame(
                {
                    "fundcode": fundcode,
                    "reportdate": period.reportdate,
                    "infopubldate": period.infopubldate,
                    "stockcode": stocks.astype(str),
                    "delta_ratioinnv": delta.to_numpy(dtype="float64"),
                    "delta_sharesholding": share_delta.to_numpy(dtype="float64"),
                }
            )
            rows.append(out)
            prev = current
            prev_shares = current_shares

    if not rows:
        return pd.DataFrame(
            columns=[
                "fundcode",
                "reportdate",
                "infopubldate",
                "stockcode",
                "delta_ratioinnv",
                "delta_sharesholding",
            ]
        )
    deltas = pd.concat(rows, ignore_index=True)
    deltas = deltas[deltas["delta_ratioinnv"].abs() >= SIGNIFICANT_DELTA_THRESHOLD]
    deltas = deltas[deltas["delta_ratioinnv"] != 0]
    deltas["delta_w"] = (deltas["delta_ratioinnv"] > 0).map({True: 1.0, False: -1.0})
    return deltas


def _industry_code_to_index_symbol() -> dict[int, str]:
    path = MATRIX_ROOT / f"{INDEX_INDUSTRY_MAP_MATRIX}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"missing matrix: {path}")
    mapping = pd.read_parquet(path).iloc[0]
    out = {}
    for index_symbol, industry_code in mapping.dropna().items():
        out[int(industry_code)] = str(index_symbol)
    return out


def _attach_industry(deltas: pd.DataFrame) -> pd.DataFrame:
    if deltas.empty:
        return deltas.assign(industry_index_code=pd.Series(dtype="object"))

    dates = pd.DatetimeIndex(deltas["infopubldate"].drop_duplicates().sort_values())
    stocks = sorted(deltas["stockcode"].drop_duplicates().astype(str))
    adapter = MatrixAdapter(MATRIX_ROOT, code_style="secucode", auto_update=False)
    industry_panel = adapter.load_state_panel(
        INDUSTRY_STATE_MATRIX,
        calendar=dates,
        universe=stocks,
    )
    industry_panel = industry_panel.dropna(axis=1, how="all")

    long_industry = (
        industry_panel.stack(future_stack=True)
        .rename("firstindustrycode")
        .reset_index()
    )
    long_industry.columns = ["infopubldate", "stockcode", "firstindustrycode"]
    long_industry["firstindustrycode"] = pd.to_numeric(
        long_industry["firstindustrycode"], errors="coerce"
    )
    code_to_index = _industry_code_to_index_symbol()
    long_industry["industry_index_code"] = (
        long_industry["firstindustrycode"].round().astype("Int64").map(code_to_index)
    )

    merged = deltas.merge(long_industry, on=["infopubldate", "stockcode"], how="left")
    merged = merged.dropna(subset=["industry_index_code"])
    return merged


def build_long_frame() -> tuple[pd.DataFrame, dict[str, object]]:
    active_funds = _load_active_equity_funds()
    holdings = _load_portfolio(active_funds)
    deltas = _build_deltas(holdings)
    mapped = _attach_industry(deltas)

    if mapped.empty:
        long = pd.DataFrame(
            columns=[
                "infopubldate",
                "reportdate",
                "industry_index_code",
                "buy_ratio",
                "n_count",
            ]
        )
    else:
        grouped = (
            mapped.groupby(["infopubldate", "reportdate", "industry_index_code"])
            .agg(
                buy_ratio=("delta_w", lambda s: float((s > 0).mean())),
                n_count=("delta_w", "size"),
            )
            .reset_index()
        )
        long = grouped.sort_values(["infopubldate", "industry_index_code"])

    conflict_mask = (
        mapped["delta_sharesholding"].notna()
        & (mapped["delta_sharesholding"] != 0)
        & (mapped["delta_sharesholding"].map(lambda v: 1 if v > 0 else -1) != mapped["delta_w"])
        if not mapped.empty
        else pd.Series(dtype=bool)
    )
    summary = {
        "active_fund_count": len(active_funds),
        "holding_rows": int(len(holdings)),
        "delta_rows": int(len(deltas)),
        "mapped_delta_rows": int(len(mapped)),
        "share_delta_direction_conflicts": int(conflict_mask.sum()) if len(conflict_mask) else 0,
        "long_rows": int(len(long)),
        "start": str(long["infopubldate"].min().date()) if len(long) else None,
        "end": str(long["infopubldate"].max().date()) if len(long) else None,
        "industry_count": int(long["industry_index_code"].nunique()) if len(long) else 0,
    }
    return long, summary


def _md_meta(field_name: str, today: str) -> dict[str, object]:
    return {
        "matrix_source": "gild.cn_fund_portfolio + gild.cn_fund_basicinfo + gild stock industry ZX1",
        "transform_desc": (
            "active equity fund key holdings -> quarter-over-quarter ratioinnv delta "
            f"filtered by abs(delta)>=0.05 -> industry {field_name}"
        ),
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "TEAM industry rotation fund flow data repair",
        "raw_path": ".data/raw/gild/cn_fund_portfolio/",
        "raw_fields": [
            "fundcode",
            "stockcode",
            "reportdate",
            "infopubldate",
            "ratioinnv",
            "sharesholding",
            "changeofsharesholding",
        ],
        "extract_snippet": (
            "active equity funds from cn_fund_basicinfo where fundtypecode in "
            "(1101,1103) and investmenttype=16; compare current/previous "
            "top holdings by fund-stock; new entries use previous weight 0, exits "
            "use current weight 0; map stocks to ZX1 industry by infopubldate."
        ),
        "scope": "中信一级行业指数 CI005001-CI005030",
        "time_range": "",
        "adjusted": "not applicable",
        "frequency": "quarterly disclosure event OTV",
        "known_limitations": [
            "基金基本信息为 snapshot, active equity 样本无法历史回溯基金类型迁移",
            "季报仅前十大重仓股, 退出前十大按本期权重 0 处理",
            "该产物只统计调仓方向, 未包含报告 p21 的基金 T(跨期领先效应)因子分数",
        ],
    }


def write_matrices(long: pd.DataFrame) -> list[Path]:
    today = datetime.now(UTC).date().isoformat()
    symbols = [f"CI005{i:03d}" for i in range(1, 31)]
    paths: list[Path] = []
    for matrix_name, field in (
        (MATRIX_BUY_RATIO, "buy_ratio"),
        (MATRIX_N_COUNT, "n_count"),
    ):
        paths.extend(
            raw_to_matrix(
                raw_df=long,
                matrix_name=matrix_name,
                form="OTV",
                fields_spec={
                    "date_col": "infopubldate",
                    "ann_date_col": "infopubldate",
                    "biz_date_col": "reportdate",
                    "symbol_col": "industry_index_code",
                    "field": field,
                    "symbols": symbols,
                },
                md_meta=_md_meta(field, today),
                matrix_root=MATRIX_ROOT,
                user="agent",
                version="v1",
            )
        )
    return paths


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    long, summary = build_long_frame()
    for key, value in summary.items():
        print(f"{key}: {value}")
    if args.dry_run:
        return
    paths = write_matrices(long)
    for path in paths:
        print(f"wrote: {path}")


if __name__ == "__main__":
    main()
