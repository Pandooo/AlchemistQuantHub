"""CRSP/WRDS 官方公开示例与 FMP 现金全收益链的多样本审计。

公开材料能提供 37 条可数值复核的观测，但只覆盖 IBM/MSFT 两只证券：

1. WRDS CRSP Demo：22 条月末价格相对变化；
2. CRSPAccess 官方手册：11 条 IBM 日度全收益指数水平；
3. CRSPAccess 官方手册：4 条 IBM 现金分红金额与除息日。

脚本使用固定随机种子无放回抽取至少 20 条观测，同时也检查全部 37 条候选。
这不是“20 只股票的 CRSP 对齐”，更不是完整 CRSP 生产库替代验证。
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

from agent.skills.data.crsp.scripts.wrds_demo_audit import (
    CASH_MATRIX,
    CLOSE_MATRIX,
    DEMO_DATA_URL,
    EXPECTED_TICKERS,
    fetch_demo_html,
    parse_demo_table,
)

TOTAL_RETURN_PRICE_MATRIX = "fmp_us_acs_stock_return_1d_total_return_price"
CRSP_ACCESS_GUIDE_URL = (
    "https://wrds-www.wharton.upenn.edu/documents/415/"
    "CRSPAccess_Software_Guide_CCM_part.pdf"
)
CRSP_SAMPLE_GUIDE_URL = (
    "https://www.crsp.org/wp-content/uploads/2023/09/"
    "CRSP_Sample_Data_and_Software_Guide.pdf"
)
DEFAULT_SAMPLE_SIZE = 20
DEFAULT_RANDOM_SEED = 20260826

# CRSPAccess 官方手册 p.47：IBM(PERMNO 12490)调整后分配事件。
# FMP full close/adjDividend 采用同一历史缩放基准，因此金额比较前需乘以
# FMP full close / CRSP PRC 的 IBM 稳定价格尺度。
IBM_CASH_DISTRIBUTION_EXAMPLES = (
    ("2007-08-08", 0.40000),
    ("2007-11-07", 0.40000),
    ("2008-02-06", 0.40000),
    ("2008-05-07", 0.50000),
)

# CRSPAccess 官方手册 p.51：IBM(PERMNO 12490)，2008-06-05=100。
# 该短区间 TLvl==ALvl，没有除息事件；它验证全收益价格的日度链式递推，
# 但不能单独证明现金分红已经加入。
IBM_TOTAL_RETURN_LEVEL_EXAMPLES = (
    ("2008-05-30", 129.42999, 100.75, 100.75),
    ("2008-06-02", 127.36000, 99.14, 99.14),
    ("2008-06-03", 127.84000, 99.51, 99.51),
    ("2008-06-04", 127.55000, 99.28, 99.28),
    ("2008-06-05", 128.47000, 100.00, 100.00),
    ("2008-06-06", 124.94000, 97.25, 97.25),
    ("2008-06-09", 125.86000, 97.97, 97.97),
    ("2008-06-10", 125.94000, 98.03, 98.03),
    ("2008-06-11", 123.25000, 95.94, 95.94),
    ("2008-06-12", 123.85000, 96.40, 96.40),
    ("2008-06-13", 126.15000, 98.19, 98.19),
)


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


def _price_scale_by_ticker(demo: pd.DataFrame, close: pd.DataFrame) -> dict[str, float]:
    scales: dict[str, float] = {}
    for ticker in EXPECTED_TICKERS:
        rows = demo.loc[demo["TICKER"] == ticker].sort_values("DATE")
        dates = pd.DatetimeIndex(rows["DATE"])
        fmp = close.loc[dates, ticker].to_numpy(dtype="float64")
        crsp = rows["PRC"].to_numpy(dtype="float64")
        ratio = fmp / crsp
        if not np.isfinite(ratio).all() or (ratio <= 0).any():
            raise ValueError(f"{ticker} 价格尺度含无效值")
        scales[ticker] = float(np.median(ratio))
    return scales


def _monthly_relative_candidates(
    demo: pd.DataFrame,
    close: pd.DataFrame,
    *,
    tolerance: float,
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for ticker in EXPECTED_TICKERS:
        rows = demo.loc[demo["TICKER"] == ticker].sort_values("DATE")
        dates = pd.DatetimeIndex(rows["DATE"])
        crsp_price = rows["PRC"].to_numpy(dtype="float64")
        fmp_price = close.loc[dates, ticker].to_numpy(dtype="float64")
        for i in range(1, len(rows)):
            crsp_return = float(crsp_price[i] / crsp_price[i - 1] - 1.0)
            fmp_return = float(fmp_price[i] / fmp_price[i - 1] - 1.0)
            error = fmp_return - crsp_return
            date = pd.Timestamp(dates[i]).date().isoformat()
            candidates.append(
                {
                    "sample_id": f"wrds_monthly_price_relative:{ticker}:{date}",
                    "sample_type": "monthly_price_relative",
                    "official_source": DEMO_DATA_URL,
                    "official_locator": "CRSP Monthly Stock Demo 固定输出",
                    "ticker": ticker,
                    "date": date,
                    "crsp_value": crsp_return,
                    "fmp_value": fmp_return,
                    "error": float(error),
                    "absolute_error": float(abs(error)),
                    "tolerance": float(tolerance),
                    "pass": bool(abs(error) <= tolerance),
                }
            )
    return candidates


def _total_return_level_candidates(
    total_return_price: pd.DataFrame,
    *,
    tolerance: float,
) -> list[dict[str, Any]]:
    base_date = pd.Timestamp("2008-06-05")
    base_value = float(total_return_price.loc[base_date, "IBM"])
    if not np.isfinite(base_value) or base_value <= 0:
        raise ValueError("IBM 全收益价格在 2008-06-05 缺有效基准值")

    candidates: list[dict[str, Any]] = []
    for date_text, crsp_price, crsp_total_level, crsp_price_level in IBM_TOTAL_RETURN_LEVEL_EXAMPLES:
        date = pd.Timestamp(date_text)
        fmp_level = float(total_return_price.loc[date, "IBM"] / base_value * 100.0)
        error = fmp_level - crsp_total_level
        candidates.append(
            {
                "sample_id": f"crsp_access_total_return_level:IBM:{date_text}",
                "sample_type": "total_return_level",
                "official_source": CRSP_ACCESS_GUIDE_URL,
                "official_locator": "p.51 Price and Index Levels",
                "ticker": "IBM",
                "date": date_text,
                "crsp_prc": float(crsp_price),
                "crsp_value": float(crsp_total_level),
                "crsp_price_level": float(crsp_price_level),
                "fmp_value": fmp_level,
                "error": float(error),
                "absolute_error": float(abs(error)),
                "tolerance": float(tolerance),
                "pass": bool(abs(error) <= tolerance),
                "cash_component_identifiable": bool(crsp_total_level != crsp_price_level),
            }
        )
    return candidates


def _cash_distribution_candidates(
    cash_dividend: pd.DataFrame,
    *,
    ibm_price_scale: float,
    tolerance: float,
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for date_text, crsp_cash in IBM_CASH_DISTRIBUTION_EXAMPLES:
        fmp_cash = float(cash_dividend.loc[pd.Timestamp(date_text), "IBM"])
        expected_fmp_basis = float(crsp_cash * ibm_price_scale)
        error = fmp_cash - expected_fmp_basis
        candidates.append(
            {
                "sample_id": f"crsp_access_cash_dividend:IBM:{date_text}",
                "sample_type": "cash_dividend_scaled",
                "official_source": CRSP_ACCESS_GUIDE_URL,
                "official_locator": "p.47 Adjusted Distributions",
                "ticker": "IBM",
                "date": date_text,
                "crsp_value": float(crsp_cash),
                "fmp_value": fmp_cash,
                "fmp_expected_on_full_price_basis": expected_fmp_basis,
                "fmp_to_crsp_cash_ratio": float(fmp_cash / crsp_cash),
                "ibm_price_scale": float(ibm_price_scale),
                "error": float(error),
                "absolute_error": float(abs(error)),
                "tolerance": float(tolerance),
                "pass": bool(abs(error) <= tolerance),
            }
        )
    return candidates


def build_public_examples_report(
    demo: pd.DataFrame,
    close: pd.DataFrame,
    cash_dividend: pd.DataFrame,
    total_return_price: pd.DataFrame,
    *,
    sample_size: int = DEFAULT_SAMPLE_SIZE,
    random_seed: int = DEFAULT_RANDOM_SEED,
    monthly_return_tolerance: float = 5e-4,
    total_return_level_tolerance: float = 2e-2,
    cash_basis_tolerance: float = 5e-5,
) -> dict[str, Any]:
    """构建固定随机样本与全部候选的官方公开示例审计报告。"""
    if sample_size < 20:
        raise ValueError("公开示例随机样本不得少于 20 条")

    close_flat = _flat_daily(close, CLOSE_MATRIX)
    cash_flat = _flat_daily(cash_dividend, CASH_MATRIX)
    trp_flat = _flat_daily(total_return_price, TOTAL_RETURN_PRICE_MATRIX)
    if not close_flat.columns.equals(cash_flat.columns) or not close_flat.columns.equals(trp_flat.columns):
        raise ValueError("FMP close/cash/total-return-price 证券轴不一致")

    price_scales = _price_scale_by_ticker(demo, close_flat)
    candidates = [
        *_monthly_relative_candidates(
            demo,
            close_flat,
            tolerance=monthly_return_tolerance,
        ),
        *_total_return_level_candidates(
            trp_flat,
            tolerance=total_return_level_tolerance,
        ),
        *_cash_distribution_candidates(
            cash_flat,
            ibm_price_scale=price_scales["IBM"],
            tolerance=cash_basis_tolerance,
        ),
    ]
    if sample_size > len(candidates):
        raise ValueError(f"样本数 {sample_size} 超过候选数 {len(candidates)}")

    rng = np.random.default_rng(random_seed)
    selected_positions = sorted(
        int(position)
        for position in rng.choice(len(candidates), size=sample_size, replace=False)
    )
    selected = [candidates[position] for position in selected_positions]
    selected_type_counts = dict(sorted(Counter(row["sample_type"] for row in selected).items()))
    full_type_counts = dict(sorted(Counter(row["sample_type"] for row in candidates).items()))
    selected_pass = all(bool(row["pass"]) for row in selected)
    full_candidate_pass = all(bool(row["pass"]) for row in candidates)

    type_metrics: dict[str, dict[str, Any]] = {}
    for sample_type in full_type_counts:
        rows = [row for row in candidates if row["sample_type"] == sample_type]
        type_metrics[sample_type] = {
            "count": len(rows),
            "pass_count": sum(bool(row["pass"]) for row in rows),
            "max_absolute_error": float(max(row["absolute_error"] for row in rows)),
            "mean_absolute_error": float(np.mean([row["absolute_error"] for row in rows])),
        }

    cash_ratios = [
        row["fmp_to_crsp_cash_ratio"]
        for row in candidates
        if row["sample_type"] == "cash_dividend_scaled"
    ]
    status = (
        "PASS_PUBLIC_EXAMPLE_AUDIT"
        if selected_pass and full_candidate_pass
        else "FAIL"
    )
    return {
        "status": status,
        "sample_design": {
            "method": "numpy.random.default_rng(seed).choice without replacement",
            "random_seed": int(random_seed),
            "selected_sample_size": int(sample_size),
            "candidate_observation_count": int(len(candidates)),
            "selected_positions_zero_based": selected_positions,
            "selected_type_counts": selected_type_counts,
            "full_type_counts": full_type_counts,
        },
        "official_sources": {
            "wrds_crsp_monthly_demo": DEMO_DATA_URL,
            "crsp_access_guide": CRSP_ACCESS_GUIDE_URL,
            "crsp_25_security_sample_guide": CRSP_SAMPLE_GUIDE_URL,
        },
        "coverage": {
            "numeric_tickers": list(EXPECTED_TICKERS),
            "numeric_ticker_count": len(EXPECTED_TICKERS),
            "numeric_metric_types": list(full_type_counts),
            "crsp_sample_guide_stated_security_count": 25,
            "crsp_sample_files_publicly_downloadable": False,
            "crsp_sample_files_access_note": "官方指南要求联系 CRSP 申请 SAS/ASCII 样本文件。",
        },
        "claim_boundary": (
            "20 条是从 37 条官方公开数值观测中固定随机抽出的证券-日期-指标样本，"
            "只覆盖 IBM/MSFT，不等于 20 只独立股票。公开样本仍不能验证退市收益、"
            "非现金分配、全市场永久证券身份或完整 CRSP 累计复权因子。"
        ),
        "selected_sample_pass": bool(selected_pass),
        "full_candidate_pass": bool(full_candidate_pass),
        "price_scale_by_ticker": price_scales,
        "ibm_cash_scale_ratio_median": float(np.median(cash_ratios)),
        "ibm_cash_vs_price_scale_absolute_error": float(
            abs(np.median(cash_ratios) - price_scales["IBM"])
        ),
        "type_metrics": type_metrics,
        "selected_samples": selected,
        "all_candidates": candidates,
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
    parser = argparse.ArgumentParser(description="CRSP/WRDS 官方公开示例 vs FMP 多样本审计")
    parser.add_argument("--matrix-root", default=".data/matrix")
    parser.add_argument("--demo-html", default=None, help="可选：已下载的 WRDS Demo HTML")
    parser.add_argument("--output", default=None, help="可选：JSON 报告路径")
    parser.add_argument("--sample-size", type=int, default=DEFAULT_SAMPLE_SIZE)
    parser.add_argument("--random-seed", type=int, default=DEFAULT_RANDOM_SEED)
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
    matrices = {
        name: adapter.get_matrix(
            name,
            start="2006-01-01",
            end="2008-06-15",
            columns=list(EXPECTED_TICKERS),
            keep_ann=False,
            warn_stale=False,
        )
        for name in (CLOSE_MATRIX, CASH_MATRIX, TOTAL_RETURN_PRICE_MATRIX)
    }
    report = build_public_examples_report(
        demo,
        matrices[CLOSE_MATRIX],
        matrices[CASH_MATRIX],
        matrices[TOTAL_RETURN_PRICE_MATRIX],
        sample_size=args.sample_size,
        random_seed=args.random_seed,
    )
    if args.output:
        atomic_write_json(Path(args.output), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "PASS_PUBLIC_EXAMPLE_AUDIT" else 1


if __name__ == "__main__":
    raise SystemExit(main())
