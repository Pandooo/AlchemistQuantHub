"""
截面补全法: 从基金季报前10重仓股 → 季度模拟组合 (行业级权重)。

论文 §2.1 四步法 (简化版, 跳过港股处理):
  1. 筛选合格样本基金
  2. 计算非重仓行业缺口: W_i^nonkey = max(W_i^fund - W_i^key, 0)
  3. 约束非重仓个股权重 (本简化版直接用行业指数补)
  4. (港股简化: 暂不处理)

输入:
  - .data/raw/gild/cn_fund_portfolio/ (季报前10重仓)
  - .data/raw/gild/cn_fund_portfolio_detail/ (半年报/年报全持仓)
  - .data/matrix/derived_cn_fund_industry_alloc_zx1.parquet (已构建的行业配置)
  - .data/raw/gild/cn_fund_basicinfo/ (基金类型筛选)
  - .data/matrix/gild_cn_eq_stock_industry_zx1_firstindustryname.parquet (行业分类PIT)
输出:
  - .data/matrix/derived_cn_fund_quarterly_mock_zx1.parquet + .md
    形态: (reportdate, fundcode) × 30 行业 → 模拟组合行业权重
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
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

STD_QUARTER_MONTHS = {3, 6, 9, 12}


def _load_fund_basic() -> pd.DataFrame:
    df = pd.read_parquet(RAW_DIR / "cn_fund_basicinfo" / "all.parquet")
    equity = df[df["fundtypecode"].isin([1101, 1103])]
    non_index = equity[equity["investmenttype"] != 7]
    return non_index[["secucode", "establishmentdate"]].rename(columns={"secucode": "fundcode", "establishmentdate": "establishment_date"})


def _load_top10() -> pd.DataFrame:
    port_dir = RAW_DIR / "cn_fund_portfolio"
    dfs = []
    for f in sorted(port_dir.iterdir()):
        if f.suffix == ".parquet" and f.stem[0].isdigit():
            df = pd.read_parquet(f, columns=["fundcode", "reportdate", "stockcode", "ratioinnv", "serialnumber"])
            dfs.append(df)
    result = pd.concat(dfs, ignore_index=True)
    result["reportdate"] = pd.to_datetime(result["reportdate"])
    result = result[result["serialnumber"] <= 10]
    result = result[result["reportdate"].dt.month.isin(STD_QUARTER_MONTHS)]
    return result


def _load_industry_alloc() -> pd.DataFrame:
    df = pd.read_parquet(MATRIX_DIR / "derived_cn_fund_industry_alloc_zx1.parquet")
    return df


def _load_industry_pit() -> dict:
    df = pd.read_parquet(RAW_DIR / "cn_eq_stock_industry" / "classification.parquet")
    zx1 = df[df["standard"] == 37][["secucode", "infopubldate", "firstindustryname"]].copy()
    zx1["infopubldate"] = pd.to_datetime(zx1["infopubldate"])
    lookup = {}
    for code, group in zx1.groupby("secucode"):
        entries = sorted(zip(group["infopubldate"].values, group["firstindustryname"].values), key=lambda x: x[0])
        lookup[code] = entries
    return lookup


def _pit_industry(stock: str, date: pd.Timestamp, lookup: dict) -> str | None:
    entries = lookup.get(stock)
    if not entries:
        return None
    result = None
    for d, ind in entries:
        if pd.Timestamp(d) <= date:
            result = ind
        else:
            break
    return result


def _compute_key_weights(top10_group: pd.DataFrame, date: pd.Timestamp, lookup: dict) -> dict[str, float]:
    """计算重仓股在各行业的合计权重 W_i^key."""
    weights = {}
    for _, row in top10_group.iterrows():
        ind = _pit_industry(row["stockcode"], date, lookup)
        if ind and pd.notna(row["ratioinnv"]):
            weights[ind] = weights.get(ind, 0) + row["ratioinnv"]
    return weights


def main() -> None:
    print("Loading fund basic info (equity active only)...")
    basics = _load_fund_basic()
    active_funds = set(basics["fundcode"])
    print(f"  {len(active_funds)} active equity funds")

    print("Loading top10 holdings...")
    top10 = _load_top10()
    top10 = top10[top10["fundcode"].isin(active_funds)]
    print(f"  {len(top10)} rows, {top10['fundcode'].nunique()} funds, "
          f"{top10['reportdate'].nunique()} report dates")

    print("Loading industry allocation (W_i^fund)...")
    alloc = _load_industry_alloc()
    alloc_lookup = {}
    for idx_tuple, row in alloc.iterrows():
        _, rdate, fcode = idx_tuple
        alloc_lookup[(fcode, pd.Timestamp(rdate))] = row.to_dict()
    print(f"  {len(alloc_lookup)} (fund, date) entries")

    print("Loading industry PIT lookup...")
    ind_lookup = _load_industry_pit()
    print(f"  {len(ind_lookup)} stocks")

    print("Computing quarterly mock portfolios...")
    results = []
    grouped = top10.groupby(["fundcode", "reportdate"])
    total = len(grouped)

    for i, ((fcode, rdate), group) in enumerate(grouped):
        if i % 10000 == 0:
            print(f"  Processing {i}/{total}...")

        w_key = _compute_key_weights(group, rdate, ind_lookup)
        w_fund = alloc_lookup.get((fcode, rdate), {})

        mock = {}
        for ind in CITIC_L1_NAMES:
            wf = w_fund.get(ind, 0)
            wk = w_key.get(ind, 0)
            w_nonkey = max(wf - wk, 0)
            mock[ind] = wk + w_nonkey

        total_w = sum(mock.values())
        if total_w > 0:
            mock = {k: v / total_w for k, v in mock.items()}

        results.append({"fundcode": fcode, "reportdate": rdate, **mock})

    result_df = pd.DataFrame(results)
    result_df["reportdate"] = pd.to_datetime(result_df["reportdate"])
    result_df = result_df.set_index(["reportdate", "fundcode"])
    result_df = result_df.reindex(columns=CITIC_L1_NAMES)

    out_name = "derived_cn_fund_quarterly_mock_zx1"
    out_path = MATRIX_DIR / f"{out_name}.parquet"
    result_df.to_parquet(out_path)

    print(f"  → {out_path} ({result_df.shape})")
    print(f"  Funds: {result_df.index.get_level_values('fundcode').nunique()}")
    print(f"  Report dates: {result_df.index.get_level_values('reportdate').nunique()}")

    md = f"""# {out_name}

> 上游: [[raw/gild/cn_fund_portfolio/README|基金重仓]] · [[matrix/derived_cn_fund_industry_alloc_zx1|基金行业配置]] · [[raw/gild/cn_eq_stock_industry/README|行业分类]]

## 1. 数据说明

基金季度模拟组合 (中信一级行业权重) — 截面补全法简化版。

对每只基金每个季度:
1. 用重仓股+PIT行业分类计算 W_i^key (重仓覆盖的行业权重)
2. 从已有行业配置 (derived_cn_fund_industry_alloc_zx1) 获取 W_i^fund
3. 非重仓缺口: W_i^nonkey = max(W_i^fund - W_i^key, 0)
4. 模拟组合: W_i^mock = W_i^key + W_i^nonkey, 归一化

- **形态**: (reportdate, fundcode) × 30 行业 → 归一化行业权重
- **来源**: 截面补全法 (论文 §2.1 简化版, 跳过港股处理)
- **频率**: 季度 (3/6/9/12 月末)
- **筛选**: 仅主动权益基金 (股票型+混合型, 非指数)

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 基金 | {result_df.index.get_level_values('fundcode').nunique()} 只 |
| 报告期 | {result_df.index.get_level_values('reportdate').nunique()} 个 |
| 行业 | 中信一级 30 个 |

## 3. 使用限制

- 简化版: 未处理港股 (恒生成分补填)
- W_i^fund 来自近似计算 (全持仓+行业分类聚合), 非直接披露值
- 季报期 W_i^fund 仅有重仓覆盖部分, 可能低估实际行业配置
- 归一化后权重和 = 1.0
"""
    (MATRIX_DIR / f"{out_name}.md").write_text(md, encoding="utf-8")
    print("Done.")


if __name__ == "__main__":
    main()
