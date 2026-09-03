"""WRDS CRSP 公共 Demo 与 FMP 现金全收益链的弱锚点审计。

公共 Demo 是固定输出，不响应查询表单选择。它只有 IBM/MSFT 的 2006 月末
PRC 和 DISTCD，没有个股 RET/RETX/DIVAMT/CFACPR，因此本工具只验证：
1. FMP full close 的月末价格相对变化与 CRSP PRC 一致；
2. FMP adjusted cash dividend 的事件月份与 CRSP DISTCD 一致。

本工具不得把结果写成“WRDS 个股全收益数值对齐通过”。
"""

from __future__ import annotations

import argparse
import json
import re
import urllib.request
from html import unescape
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

DEMO_DATA_URL = "https://wrds-www.wharton.upenn.edu/demo/crsp/data/"
CLOSE_MATRIX = "fmp_us_acs_eod_1d_close"
CASH_MATRIX = "fmp_us_acs_distribution_1d_adj_cash_dividend"
EXPECTED_TICKERS = ("IBM", "MSFT")
EXPECTED_COLUMNS = (
    "PERMNO",
    "DATE",
    "COMNAM",
    "TICKER",
    "SHRCD",
    "TSYMBOL",
    "PRC",
    "SHROUT",
    "DLSTCD",
    "DISTCD",
    "NMSIND",
    "vwretd",
)


def fetch_demo_html(url: str = DEMO_DATA_URL) -> str:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "AlchemistQuantHub WRDS Demo audit/1.0"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f"WRDS Demo HTTP {response.status}")
        return response.read().decode("utf-8")


def parse_demo_table(html_text: str) -> pd.DataFrame:
    match = re.search(r"<pre[^>]*>(.*?)</pre>", html_text, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        raise ValueError("WRDS Demo 页面缺 <pre> 数据表")
    table_text = unescape(match.group(1))
    lines = [line.rstrip() for line in table_text.splitlines() if line.strip()]
    if len(lines) < 2:
        raise ValueError("WRDS Demo 数据表为空")

    names = tuple(re.split(r"\s{2,}", lines[0].strip()))
    if names != EXPECTED_COLUMNS:
        raise ValueError(f"WRDS Demo 字段漂移: {names}")

    records: list[dict[str, str]] = []
    for line_number, line in enumerate(lines[1:], start=2):
        values = re.split(r"\s{2,}", line.strip())
        if len(values) != len(names):
            raise ValueError(
                f"WRDS Demo 第 {line_number} 行列数漂移: "
                f"expected={len(names)} actual={len(values)} values={values}"
            )
        records.append(dict(zip(names, values, strict=True)))
    frame = pd.DataFrame(records)
    frame["DATE"] = pd.to_datetime(frame["DATE"], format="%Y%m%d", errors="raise")
    frame["PRC"] = pd.to_numeric(frame["PRC"], errors="raise")
    frame["TICKER"] = frame["TICKER"].astype(str).str.strip().str.upper()
    frame["DISTCD"] = frame["DISTCD"].astype(str).str.strip()

    counts = frame.groupby("TICKER").size().to_dict()
    if set(counts) != set(EXPECTED_TICKERS) or any(counts[ticker] != 12 for ticker in EXPECTED_TICKERS):
        raise ValueError(f"WRDS Demo 固定样本漂移: {counts}")
    if not frame["DATE"].between("2006-01-01", "2006-12-31").all():
        raise ValueError("WRDS Demo 日期不再是 2006 固定样本")
    return frame.sort_values(["TICKER", "DATE"]).reset_index(drop=True)


def _flat_daily(frame: pd.DataFrame, name: str) -> pd.DataFrame:
    if isinstance(frame.index, pd.MultiIndex) and frame.index.nlevels == 2:
        ann = pd.DatetimeIndex(frame.index.get_level_values("ann_date")).normalize()
        biz = pd.DatetimeIndex(frame.index.get_level_values("biz_date")).normalize()
        if not ann.equals(biz) or biz.has_duplicates:
            raise ValueError(f"{name} 必须满足 ann_date==biz_date 且日期唯一")
        flat = frame.copy()
        flat.index = biz
        return flat
    dates = pd.DatetimeIndex(frame.index).normalize()
    if dates.has_duplicates:
        raise ValueError(f"{name} 日期轴重复")
    flat = frame.copy()
    flat.index = dates
    return flat


def build_demo_report(
    demo: pd.DataFrame,
    close: pd.DataFrame,
    cash_dividend: pd.DataFrame,
    *,
    relative_return_tolerance: float = 5e-4,
) -> dict[str, Any]:
    close_flat = _flat_daily(close, CLOSE_MATRIX)
    cash_flat = _flat_daily(cash_dividend, CASH_MATRIX)
    if not close_flat.index.equals(cash_flat.index) or not close_flat.columns.equals(cash_flat.columns):
        raise ValueError("FMP close 与 cash dividend 日期/证券轴不一致")

    rows: list[dict[str, Any]] = []
    ticker_metrics: dict[str, dict[str, float]] = {}
    for ticker in EXPECTED_TICKERS:
        sample = demo.loc[demo["TICKER"] == ticker].copy()
        dates = pd.DatetimeIndex(sample["DATE"])
        if ticker not in close_flat.columns:
            raise ValueError(f"FMP close 缺 Demo ticker={ticker}")
        fmp_price = close_flat.loc[dates, ticker].to_numpy(dtype="float64")
        if not np.isfinite(fmp_price).all() or (fmp_price <= 0).any():
            raise ValueError(f"FMP close {ticker} Demo 日期含无效值")
        wrds_price = sample["PRC"].to_numpy(dtype="float64")
        ratio = fmp_price / wrds_price
        fmp_relative = fmp_price[1:] / fmp_price[:-1] - 1.0
        wrds_relative = wrds_price[1:] / wrds_price[:-1] - 1.0
        errors = fmp_relative - wrds_relative
        metrics = {
            "price_level_ratio_median": float(np.median(ratio)),
            "price_level_ratio_max_relative_deviation": float(
                np.max(np.abs(ratio / np.median(ratio) - 1.0))
            ),
            "monthly_relative_return_mae": float(np.mean(np.abs(errors))),
            "monthly_relative_return_max_abs_error": float(np.max(np.abs(errors))),
        }
        ticker_metrics[ticker] = metrics
        for date, wrds_value, fmp_value, ratio_value in zip(
            dates,
            wrds_price,
            fmp_price,
            ratio,
            strict=True,
        ):
            rows.append(
                {
                    "ticker": ticker,
                    "date": date.date().isoformat(),
                    "wrds_prc": float(wrds_value),
                    "fmp_full_close": float(fmp_value),
                    "fmp_to_wrds_level_ratio": float(ratio_value),
                }
            )

    demo_distribution_months = sorted(
        {
            (str(row.TICKER), pd.Timestamp(row.DATE).strftime("%Y-%m"))
            for row in demo.itertuples(index=False)
            if str(row.DISTCD) != "."
        }
    )
    cash_2006 = cash_flat.loc[
        (cash_flat.index >= pd.Timestamp("2006-01-01"))
        & (cash_flat.index <= pd.Timestamp("2006-12-31")),
        list(EXPECTED_TICKERS),
    ]
    fmp_distribution_months = sorted(
        {
            (str(ticker), pd.Timestamp(date).strftime("%Y-%m"))
            for date, row in cash_2006.iterrows()
            for ticker, value in row.items()
            if pd.notna(value) and float(value) > 0
        }
    )
    relative_errors = [
        metrics["monthly_relative_return_max_abs_error"]
        for metrics in ticker_metrics.values()
    ]
    price_relative_pass = max(relative_errors) <= relative_return_tolerance
    distribution_month_pass = demo_distribution_months == fmp_distribution_months

    return {
        "status": "PASS_WEAK_ANCHOR" if price_relative_pass and distribution_month_pass else "FAIL",
        "wrds_demo_url": DEMO_DATA_URL,
        "wrds_demo_rows": int(len(demo)),
        "wrds_demo_tickers": list(EXPECTED_TICKERS),
        "wrds_individual_total_return_numeric_available": False,
        "wrds_missing_required_fields": ["RET", "RETX", "DIVAMT", "CFACPR", "CFACSHR"],
        "claim_boundary": (
            "只验证月末价格相对变化和现金分红月份；不能验证 WRDS 个股全收益金额、"
            "退市收益或累计复权因子。"
        ),
        "relative_return_tolerance": float(relative_return_tolerance),
        "price_relative_pass": bool(price_relative_pass),
        "distribution_month_pass": bool(distribution_month_pass),
        "ticker_metrics": ticker_metrics,
        "demo_distribution_months": [list(item) for item in demo_distribution_months],
        "fmp_distribution_months": [list(item) for item in fmp_distribution_months],
        "price_rows": rows,
    }


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description="WRDS CRSP Demo vs FMP 弱锚点审计")
    parser.add_argument("--matrix-root", default=".data/matrix")
    parser.add_argument("--demo-html", default=None, help="可选：已下载的WRDS Demo HTML")
    parser.add_argument("--output", default=None, help="可选：JSON报告路径")
    parser.add_argument("--relative-return-tolerance", type=float, default=5e-4)
    args = parser.parse_args()

    html_text = (
        Path(args.demo_html).read_text(encoding="utf-8")
        if args.demo_html
        else fetch_demo_html()
    )
    demo = parse_demo_table(html_text)
    adapter = MatrixAdapter(
        matrix_root=Path(args.matrix_root),
        code_style="wind",
        auto_update=False,
    )
    close = adapter.get_matrix(
        CLOSE_MATRIX,
        start="2006-01-01",
        end="2006-12-31",
        columns=list(EXPECTED_TICKERS),
        keep_ann=False,
        warn_stale=False,
    )
    cash = adapter.get_matrix(
        CASH_MATRIX,
        start="2006-01-01",
        end="2006-12-31",
        columns=list(EXPECTED_TICKERS),
        keep_ann=False,
        warn_stale=False,
    )
    report = build_demo_report(
        demo,
        close,
        cash,
        relative_return_tolerance=args.relative_return_tolerance,
    )
    if args.output:
        atomic_write_json(Path(args.output), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "PASS_WEAK_ANCHOR" else 1


if __name__ == "__main__":
    raise SystemExit(main())
