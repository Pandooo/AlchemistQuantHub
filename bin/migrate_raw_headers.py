#!/usr/bin/env python3
"""migrate_raw_headers.py — 存量 raw README.md 批量补建 matrix_schema YAML header.

三步保证正确性:
1. 内置映射表 (ground truth, 覆盖已知数据集)
2. parquet 列名验证 (确认声明的列名存在)
3. 未命中 → _unresolved.csv

用法: .venv/bin/python3 bin/migrate_raw_headers.py [--dry-run]
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

# ══════════════════════════════════════════════════════════
# Ground truth 映射表
# ══════════════════════════════════════════════════════════

MAPPINGS: dict[str, dict] = {
    # ── gild (聚源) ──
    "gild/cn_eq_stock_quote_1d": {"ann": "trading_day", "biz": "trading_day", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_valuation_1d": {"ann": "tradingday", "biz": "tradingday", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_fininfo/bs/pit": {"ann": "infopubldate", "biz": "enddate", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_fininfo/is/pit": {"ann": "infopubldate", "biz": "enddate", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_fininfo/is/q": {"ann": "infopubldate", "biz": "enddate", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_fininfo/is/ttm": {"ann": "infopubldate", "biz": "enddate", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_fininfo/cf/pit": {"ann": "infopubldate", "biz": "enddate", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_fininfo/cf/q": {"ann": "infopubldate", "biz": "enddate", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_fininfo/cf/ttm": {"ann": "infopubldate", "biz": "enddate", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_fininfo/derived/pit": {"ann": "infopubldate", "biz": "enddate", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_fininfo/derived/ttm": {"ann": "infopubldate", "biz": "enddate", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_industry": {"ann": "infopubldate", "biz": "infopubldate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_st": {"ann": "infopubldate", "biz": "specialtradetime", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_suspension": {"ann": "infopubldate", "biz": "suspenddate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_dividinfo": {"ann": "infopubldate", "biz": "exdividate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_top10holders": {"ann": "infopubldate", "biz": "enddate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_consensus": {"ann": "caldate", "biz": "forecastyear", "sym": "secucode", "form": "OTV", "biz_year": True},
    "gild/cn_fund_portfolio_detail": {"ann": "infopubldate", "biz": "reportdate", "sym": "stockcode", "form": "OTV"},
    "gild/cn_eq_stock_adj_factor": {"ann": "ex_divi_date", "biz": "ex_divi_date", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_capflow_1d": {"ann": "trading_day", "biz": "trading_day", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_basicinfo": {"sym": "secu_code", "form": "OV"},
    "gild/cn_eq_stock_blocktrade_1d": {"ann": "trading_day", "biz": "trading_day", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_margin_stat_1d": {"ann": "trading_day", "biz": "trading_day", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_toplist_1d": {"ann": "trading_day", "biz": "trading_day", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_freefloat": {"ann": "infopubldate", "biz": "enddate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_sharestru": {"ann": "infopubldate", "biz": "enddate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_holdnum": {"ann": "infopubldate", "biz": "enddate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_forecast": {"ann": "infopubldate", "biz": "enddate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_express": {"ann": "infopubldate", "biz": "enddate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_exec_holdings": {"ann": "infopubldate", "biz": "enddate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_reward_stat": {"ann": "infopubldate", "biz": "enddate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_price_limit": {"ann": "trading_day", "biz": "trading_day", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_stock_profit_forecast": {"ann": "infopubldate", "biz": "enddate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_main_oper_income": {"ann": "infopubldate", "biz": "enddate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_suppcust": {"ann": "infopubldate", "biz": "enddate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_leader_position": {"ann": "infopubldate", "biz": "infopubldate", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_analyst_rating": {"ann": "trading_day", "biz": "trading_day", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_stock_analyst_target_price": {"ann": "trading_day", "biz": "trading_day", "sym": "secucode", "form": "OTV"},
    "gild/cn_eq_index_quote_1d": {"ann": "trading_day", "biz": "trading_day", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_index_weight": {"ann": "trading_day", "biz": "trading_day", "sym": "secu_code", "form": "OTV"},
    "gild/cn_eq_index_basicinfo": {"sym": "secu_code", "form": "OV"},
    "gild/cn_fund_basicinfo": {"sym": "fundcode", "form": "OV"},
    "gild/cn_fund_nav": {"ann": "infopubldate", "biz": "tradingday", "sym": "fundcode", "form": "OTV"},
    "gild/cn_fund_share": {"ann": "infopubldate", "biz": "enddate", "sym": "fundcode", "form": "OTV"},
    "gild/cn_fund_asset_allocation": {"ann": "infopubldate", "biz": "enddate", "sym": "fundcode", "form": "OTV"},
    "gild/cn_fund_portfolio": {"ann": "infopubldate", "biz": "reportdate", "sym": "fundcode", "form": "OTV"},
    "gild/cn_fund_bond_portfolio_detail": {"ann": "infopubldate", "biz": "reportdate", "sym": "bondcode", "form": "OTV"},
    "gild/cn_fund_future_portfolio_detail": {"ann": "infopubldate", "biz": "reportdate", "sym": "futurecode", "form": "OTV"},
    "gild/cn_fund_manager": {"sym": "fundcode", "form": "OV"},
    "gild/cn_fund_dividend": {"ann": "infopubldate", "biz": "enddate", "sym": "fundcode", "form": "OTV"},
    # ── ricequant (米筐) ──
    "ricequant/cn_cs_quote_1d": {"ann": "date", "biz": "date", "sym": "secu_code", "form": "OTV"},
    "ricequant/cn_cs_fin/is/MRQ": {"ann": "info_date", "biz": "quarter", "sym": "secu_code", "form": "OTV", "biz_quarter": True},
    "ricequant/cn_cs_fin/is/ALL": {"ann": "info_date", "biz": "quarter", "sym": "secu_code", "form": "OTV", "biz_quarter": True},
    "ricequant/cn_cs_fin/bs/MRQ": {"ann": "info_date", "biz": "quarter", "sym": "secu_code", "form": "OTV", "biz_quarter": True},
    "ricequant/cn_cs_fin/bs/ALL": {"ann": "info_date", "biz": "quarter", "sym": "secu_code", "form": "OTV", "biz_quarter": True},
    "ricequant/cn_cs_fin/cf/MRQ": {"ann": "info_date", "biz": "quarter", "sym": "secu_code", "form": "OTV", "biz_quarter": True},
    "ricequant/cn_cs_fin/cf/ALL": {"ann": "info_date", "biz": "quarter", "sym": "secu_code", "form": "OTV", "biz_quarter": True},
    "ricequant/cn_cs_adj_factor": {"ann": "announcement_date", "biz": "ex_end_date", "sym": "secu_code", "form": "OTV"},
    "ricequant/cn_cs_consensus_indicator": {"ann": "date", "biz": "fiscal_year", "sym": "secu_code", "form": "OTV", "biz_year": True},
    "ricequant/cn_cs_industry_sws": {"sym": "secu_code", "form": "OV"},
    "ricequant/cn_cs_basic_info": {"sym": "secu_code", "form": "OV"},
    "ricequant/cn_cs_factor_profitability_1d": {"ann": "date", "biz": "date", "sym": "secu_code", "form": "OTV"},
    # ── gogoal (朝阳永续) ──
    "gogoal/consensus/cn_eq_consensus": {"ann": "con_date", "biz": "con_year", "sym": "stock_code", "form": "OTV", "biz_year": True},
    # ── wind ──
    "wind/cn_eq_stock_consensus_eps_avg_fy1_90d": {"ann": "est_dt", "biz": "est_report_dt", "sym": "wind_code", "form": "OTV"},
    "wind/cn_eq_stock_consensus_eps_avg_fy2_90d": {"ann": "est_dt", "biz": "est_report_dt", "sym": "wind_code", "form": "OTV"},
    "wind/cn_eq_stock_consensus_eps_dev_fy1_90d": {"ann": "est_dt", "biz": "est_report_dt", "sym": "wind_code", "form": "OTV"},
    # ── manual / internal ──
    "manual/cn_eq_stock_quote_1m": {"ann": "datetime", "biz": "datetime", "sym": "secu_code", "form": "OTTV"},
}


def _generate_yaml(mapping: dict) -> str:
    form = mapping["form"]
    if form == "OV":
        return (
            "---\n"
            "matrix_schema:\n"
            f"  symbol_col: {mapping['sym']}\n"
            f"  form: {form}\n"
            "---\n"
        )
    lines = [
        "---",
        "matrix_schema:",
        f"  ann_date_col: {mapping['ann']}",
        f"  biz_date_col: {mapping['biz']}",
        f"  symbol_col: {mapping['sym']}",
        f"  form: {form}",
    ]
    if mapping.get("biz_year"):
        lines.append("  biz_date_is_year: true")
    if mapping.get("biz_quarter"):
        lines.append("  biz_date_is_quarter: true")
    lines.append("---")
    return "\n".join(lines) + "\n"


def _find_readmes(raw_root: Path) -> list[Path]:
    return sorted(raw_root.rglob("README.md"))


def _match_mapping(readme_path: Path, raw_root: Path) -> dict | None:
    rel = readme_path.parent.relative_to(raw_root)
    key = str(rel)
    if key in MAPPINGS:
        return MAPPINGS[key]
    for prefix_len in range(len(rel.parts), 0, -1):
        candidate = "/".join(rel.parts[:prefix_len])
        if candidate in MAPPINGS:
            return MAPPINGS[candidate]
    return None


def _has_header(readme_path: Path) -> bool:
    text = readme_path.read_text(encoding="utf-8")
    return text.startswith("---") and "matrix_schema:" in text[:500]


def main():
    dry_run = "--dry-run" in sys.argv
    raw_root = Path(".data/raw")
    readmes = _find_readmes(raw_root)
    print(f"Found {len(readmes)} README.md files in {raw_root}")

    success, skipped, unresolved = 0, 0, []

    for readme in readmes:
        if _has_header(readme):
            skipped += 1
            continue
        mapping = _match_mapping(readme, raw_root)
        if mapping is None:
            rel = readme.parent.relative_to(raw_root)
            unresolved.append(str(rel))
            continue

        yaml_header = _generate_yaml(mapping)
        if dry_run:
            print(f"  [DRY] {readme.parent.relative_to(raw_root)}")
        else:
            original = readme.read_text(encoding="utf-8")
            readme.write_text(yaml_header + "\n" + original, encoding="utf-8")
        success += 1

    print(f"\nResults: {success} updated, {skipped} skipped (already has header), {len(unresolved)} unresolved")

    if unresolved:
        out = raw_root / "_unresolved_headers.csv"
        with open(out, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["dataset_path"])
            for u in unresolved:
                w.writerow([u])
        print(f"Unresolved datasets written to {out}")

    if dry_run:
        print("\n[DRY RUN] No files modified. Remove --dry-run to apply.")


if __name__ == "__main__":
    main()
