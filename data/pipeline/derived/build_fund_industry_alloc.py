"""
构建基金行业配置 matrix — 用全持仓+中信行业分类近似计算 (替代 MF_IndustryDistribution)。

输入:
  - .data/raw/gild/cn_fund_portfolio_detail/ (半年报+年报全持仓, 有 infopubldate)
  - .data/raw/gild/cn_fund_portfolio/ (季报前10重仓)
  - .data/raw/gild/cn_eq_stock_industry/classification.parquet (standard=37, 中信一级)
输出:
  - .data/matrix/derived_cn_fund_industry_alloc_zx1.parquet + .md
    形态: MultiIndex(ann_date=infopubldate, biz_date=reportdate), columns=30 个中信一级行业, values=ratioinnv 聚合

逻辑:
  - 半年报/年报: 全持仓 + PIT 行业分类 → 精确行业配置
  - 季报: 仅前10重仓 + PIT 行业分类 → 重仓覆盖部分的行业配置 (非全部)
  - 合并后按 (fundcode, reportdate) 去重, 优先用全持仓版本
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = PROJECT_ROOT / ".data" / "raw" / "gild"
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"

CITIC_L1_NAMES = [
    "石油石化", "煤炭", "有色金属", "电力及公用事业", "钢铁", "基础化工",
    "建筑", "建材", "轻工制造", "机械", "电力设备及新能源", "国防军工",
    "汽车", "商贸零售", "消费者服务", "家电", "纺织服装", "医药",
    "食品饮料", "农林牧渔", "银行", "非银行金融", "房地产", "交通运输",
    "电子", "通信", "计算机", "传媒", "综合", "综合金融",
]


def _load_industry_map() -> pd.DataFrame:
    """加载中信一级行业分类 PIT 映射 (standard=37)."""
    df = pd.read_parquet(RAW_DIR / "cn_eq_stock_industry" / "classification.parquet")
    zx1 = df[df["standard"] == 37][["secucode", "infopubldate", "firstindustryname", "ifperformed"]].copy()
    zx1["infopubldate"] = pd.to_datetime(zx1["infopubldate"])
    zx1 = zx1.sort_values(["secucode", "infopubldate"])
    return zx1


def _get_industry_at_date(stock: str, date: pd.Timestamp, ind_map: pd.DataFrame) -> str | None:
    """PIT 查询: 股票在 date 时点的中信一级行业."""
    sub = ind_map[ind_map["secucode"] == stock]
    valid = sub[sub["infopubldate"] <= date]
    if valid.empty:
        return None
    return valid.iloc[-1]["firstindustryname"]


def _build_industry_lookup(ind_map: pd.DataFrame) -> dict:
    """预构建 {stock: [(date, industry), ...]} 用于批量查询."""
    lookup = {}
    for code, group in ind_map.groupby("secucode"):
        entries = list(zip(group["infopubldate"].values, group["firstindustryname"].values))
        lookup[code] = sorted(entries, key=lambda x: x[0])
    return lookup


def _lookup_industry(stock: str, date, lookup: dict) -> str | None:
    entries = lookup.get(stock)
    if not entries:
        return None
    result = None
    for d, ind in entries:
        if pd.Timestamp(d) <= pd.Timestamp(date):
            result = ind
        else:
            break
    return result


def _load_portfolio_detail() -> pd.DataFrame:
    """加载全持仓 (半年报+年报)."""
    detail_dir = RAW_DIR / "cn_fund_portfolio_detail"
    dfs = []
    for f in sorted(detail_dir.iterdir()):
        if f.suffix == ".parquet" and f.stem[0].isdigit():
            df = pd.read_parquet(f, columns=["fundcode", "infopubldate", "reportdate", "stockcode", "ratioinnv"])
            dfs.append(df)
    if not dfs:
        return pd.DataFrame()
    result = pd.concat(dfs, ignore_index=True)
    result["reportdate"] = pd.to_datetime(result["reportdate"])
    result["infopubldate"] = pd.to_datetime(result["infopubldate"])
    return result


def _load_portfolio_top10() -> pd.DataFrame:
    """加载季报前10重仓."""
    port_dir = RAW_DIR / "cn_fund_portfolio"
    dfs = []
    for f in sorted(port_dir.iterdir()):
        if f.suffix == ".parquet" and f.stem[0].isdigit():
            df = pd.read_parquet(f, columns=["fundcode", "reportdate", "stockcode", "ratioinnv", "serialnumber"])
            dfs.append(df)
    if not dfs:
        return pd.DataFrame()
    result = pd.concat(dfs, ignore_index=True)
    result["reportdate"] = pd.to_datetime(result["reportdate"])
    result = result[result["serialnumber"] <= 10]
    return result


def _aggregate_by_industry(
    holdings: pd.DataFrame,
    lookup: dict,
    source_label: str,
) -> pd.DataFrame:
    """将持仓按行业聚合, 返回 (fundcode, reportdate, ann_date, industry) → ratio."""
    holdings = holdings.dropna(subset=["ratioinnv"])
    holdings["industry"] = holdings.apply(
        lambda r: _lookup_industry(r["stockcode"], r["reportdate"], lookup), axis=1
    )
    unmatched = holdings["industry"].isna().sum()
    total = len(holdings)
    print(f"  [{source_label}] {total} holdings, {unmatched} unmatched ({unmatched/max(total,1)*100:.1f}%)")

    holdings = holdings.dropna(subset=["industry"])

    ann_col = "infopubldate" if "infopubldate" in holdings.columns else None
    group_cols = ["fundcode", "reportdate"]
    if ann_col:
        group_cols.append(ann_col)

    agg = holdings.groupby(group_cols + ["industry"])["ratioinnv"].sum().reset_index()
    agg["source"] = source_label
    return agg


def main() -> None:
    print("Loading industry classification map...")
    ind_map = _load_industry_map()
    lookup = _build_industry_lookup(ind_map)
    print(f"  {len(lookup)} stocks in lookup")

    print("Loading fund portfolio detail (全持仓)...")
    detail = _load_portfolio_detail()
    print(f"  {len(detail)} rows, {detail['fundcode'].nunique()} funds")

    print("Loading fund portfolio top10 (季报重仓)...")
    top10 = _load_portfolio_top10()
    print(f"  {len(top10)} rows, {top10['fundcode'].nunique()} funds")

    print("Aggregating by industry (全持仓)...")
    agg_detail = _aggregate_by_industry(detail, lookup, "detail")

    print("Aggregating by industry (重仓)...")
    top10["infopubldate"] = top10["reportdate"] + pd.Timedelta(days=45)
    agg_top10 = _aggregate_by_industry(top10, lookup, "top10")

    all_agg = pd.concat([agg_detail, agg_top10], ignore_index=True)
    all_agg = all_agg.sort_values(["fundcode", "reportdate", "source"])
    all_agg = all_agg.drop_duplicates(subset=["fundcode", "reportdate", "industry"], keep="first")

    print(f"Total aggregated: {len(all_agg)} rows")
    print(f"  Funds: {all_agg['fundcode'].nunique()}")
    print(f"  Report dates: {all_agg['reportdate'].nunique()}")

    pivot = all_agg.pivot_table(
        index=["infopubldate", "reportdate", "fundcode"],
        columns="industry",
        values="ratioinnv",
        aggfunc="sum",
        fill_value=0,
    )
    pivot = pivot.reindex(columns=[c for c in CITIC_L1_NAMES if c in pivot.columns])

    out_name = "derived_cn_fund_industry_alloc_zx1"
    out_path = MATRIX_DIR / f"{out_name}.parquet"
    pivot.to_parquet(out_path)
    print(f"  → {out_path} ({pivot.shape})")

    md = f"""# {out_name}

> 上游: [[raw/gild/cn_fund_portfolio_detail/README|基金全持仓]] · [[raw/gild/cn_fund_portfolio/README|基金重仓]] · [[raw/gild/cn_eq_stock_industry/README|行业分类]]

## 1. 数据说明

基金行业配置 (中信一级) — 用全持仓 (半年报/年报) + 季报前10重仓股, 结合中信一级行业分类 PIT 聚合计算。
替代 MF_IndustryDistribution (证监会行业配置比例), 用于策略族 fund_consensus_family 的截面补全法。

- **形态**: MultiIndex(infopubldate, reportdate, fundcode) × 30 个行业 → ratioinnv 聚合
- **来源**: 全持仓优先, 季报重仓补充; PIT 行业分类 (standard=37)
- **口径**: ratioinnv = 股票市值/基金净值, 聚合后为各行业占净值合计比

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 基金数 | {all_agg['fundcode'].nunique()} |
| 报告期数 | {all_agg['reportdate'].nunique()} |
| 时间 | {all_agg['reportdate'].min().date()} ~ {all_agg['reportdate'].max().date()} |
| 行业 | 中信一级 30 个 |

## 3. 使用限制

- 季报期间仅有前10重仓的行业配置, 非完整行业分布 (轻仓行业可能为 0)
- 港股持仓未覆盖 (gild cn_fund_portfolio_detail 仅 A 股)
- ratioinnv 口径: 小数 (0.05 = 5%)
- 全持仓仅半年报+年报, 季报期间为重仓近似
"""
    (MATRIX_DIR / f"{out_name}.md").write_text(md, encoding="utf-8")
    print("Done.")


if __name__ == "__main__":
    main()
