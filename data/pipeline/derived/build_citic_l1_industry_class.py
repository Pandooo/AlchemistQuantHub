"""
构建中信一级行业分类 PIT matrix。

输入: .data/raw/gild/cn_eq_stock_industry/classification.parquet (standard=37)
输出: .data/matrix/gild_cn_eq_stock_industry_zx1_firstindustryname.parquet + .md

PIT 逻辑: infopubldate 为生效日, ifperformed=1 为当前生效, =2 为历史。
展开为 交易日 × 个股 matrix, 值为中信一级行业名。
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = PROJECT_ROOT / ".data" / "raw" / "gild" / "cn_eq_stock_industry"
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"
TRADING_DAYS_SRC = PROJECT_ROOT / ".data" / "raw" / "gild" / "cn_eq_index_quote"

STANDARD_ZX1 = 37


def _load_trading_days() -> pd.DatetimeIndex:
    dfs = []
    for f in sorted(TRADING_DAYS_SRC.iterdir()):
        if f.suffix == ".parquet" and f.stem[0].isdigit():
            df = pd.read_parquet(f, columns=["trading_day"])
            dfs.append(df)
    td = pd.concat(dfs)["trading_day"].drop_duplicates().sort_values()
    return pd.DatetimeIndex(td)


def _load_zx1_classification() -> pd.DataFrame:
    df = pd.read_parquet(RAW_DIR / "classification.parquet")
    zx1 = df[df["standard"] == STANDARD_ZX1].copy()
    zx1["infopubldate"] = pd.to_datetime(zx1["infopubldate"])
    zx1 = zx1.sort_values(["secucode", "infopubldate"])
    return zx1[["secucode", "infopubldate", "firstindustryname", "ifperformed"]]


def main() -> None:
    print("Loading trading days...")
    trading_days = _load_trading_days()
    print(f"  {len(trading_days)} trading days: {trading_days[0].date()} ~ {trading_days[-1].date()}")

    print("Loading ZX1 classification (standard=37)...")
    zx1 = _load_zx1_classification()
    print(f"  {len(zx1)} records, {zx1['secucode'].nunique()} stocks")

    print("Expanding to PIT matrix (date × stock → industry)...")
    records = []
    for code, group in zx1.groupby("secucode"):
        group = group.sort_values("infopubldate")
        for i, row in group.iterrows():
            start = row["infopubldate"]
            records.append((code, start, row["firstindustryname"]))

    event_df = pd.DataFrame(records, columns=["secucode", "date", "industry"])
    event_df["date"] = pd.to_datetime(event_df["date"])

    all_stocks = sorted(event_df["secucode"].unique())
    td_min = trading_days[trading_days >= pd.Timestamp("2005-01-01")]

    result = pd.DataFrame(index=td_min, columns=all_stocks, dtype="object")

    for code, group in event_df.groupby("secucode"):
        group = group.sort_values("date")
        dates = group["date"].values
        industries = group["industry"].values
        idx = td_min.searchsorted(dates, side="right") - 1
        current_industry = None
        j = 0
        for i_td, td in enumerate(td_min):
            while j < len(dates) and pd.Timestamp(dates[j]) <= td:
                current_industry = industries[j]
                j += 1
            if current_industry is not None:
                result.at[td, code] = current_industry

    result.index = pd.MultiIndex.from_arrays(
        [result.index, result.index], names=["ann_date", "biz_date"]
    )

    out_name = "gild_cn_eq_stock_industry_zx1_firstindustryname"
    out_path = MATRIX_DIR / f"{out_name}.parquet"
    result.to_parquet(out_path)

    coverage = result.notna().sum().sum() / (result.shape[0] * result.shape[1])
    print(f"  → {out_path} ({result.shape}), coverage: {coverage:.4f}")

    md = f"""# {out_name}

> 上游: [[raw/gild/cn_eq_stock_industry/README|gild 行业分类历史]]

## 1. 数据说明

中信一级行业分类 (standard=37) PIT 展开 matrix。每个交易日, 每只股票映射到其当时生效的中信一级行业名称。

- **形态**: date × stock → 行业名称 (string)
- **PIT 逻辑**: 按 infopubldate 前向填充, 每只股票在生效日起赋值, 直到下次变更
- **来源**: gild `LC_ExgIndustry` + `LC_STIBExgIndustry` (standard=37 中信 2019)

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 全 A 股 ({result.shape[1]} 只) |
| 时间 | {td_min[0].date()} ~ {td_min[-1].date()} |
| 频率 | 日频 (交易日) |
| 行业数 | 30 个中信一级行业 |

## 3. 使用限制

- 值为中文行业名称 (string), 非数值型
- 2005 年前数据极稀疏
- 部分新股上市初期可能无行业分类 (NaN)
- 中信 2019 版与旧版有行业名变更 (如 "电力设备" → "电力设备及新能源")
"""
    (MATRIX_DIR / f"{out_name}.md").write_text(md, encoding="utf-8")
    print("Done.")


if __name__ == "__main__":
    main()
