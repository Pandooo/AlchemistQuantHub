"""
构建宽基指数日行情 matrix (沪深300 + 中证500 + 中证全指)。

输入: .data/raw/gild/cn_eq_index_quote/
输出: .data/matrix/gild_cn_eq_index_broad_quote_1d_close.parquet + .md
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = PROJECT_ROOT / ".data" / "raw" / "gild" / "cn_eq_index_quote"
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"

BROAD_INDICES = {
    "000300": "沪深300",
    "000905": "中证500",
    "000985": "中证全指",
}


def _load_raw() -> pd.DataFrame:
    codes = set(BROAD_INDICES.keys())
    dfs = []
    for f in sorted(RAW_DIR.iterdir()):
        if f.suffix == ".parquet" and (f.stem[0].isdigit() or f.stem == "incr"):
            df = pd.read_parquet(f, columns=["secu_code", "trading_day", "close_price", "change_pct"])
            df = df[df["secu_code"].isin(codes)]
            if len(df):
                dfs.append(df)
    all_data = pd.concat(dfs, ignore_index=True)
    all_data = all_data.drop_duplicates(subset=["secu_code", "trading_day"], keep="last")
    all_data["trading_day"] = pd.to_datetime(all_data["trading_day"])
    return all_data.sort_values(["secu_code", "trading_day"])


def main() -> None:
    print("Loading raw broad index quote data...")
    raw = _load_raw()
    print(f"  {len(raw)} rows, {raw['secu_code'].nunique()} indices, "
          f"{raw['trading_day'].min().date()} ~ {raw['trading_day'].max().date()}")

    for field, raw_col in [("close", "close_price"), ("change_pct", "change_pct")]:
        name = f"gild_cn_eq_index_broad_quote_1d_{field}"
        pivot = raw.pivot(index="trading_day", columns="secu_code", values=raw_col)
        pivot = pivot.reindex(columns=list(BROAD_INDICES.keys()))
        pivot.index = pd.MultiIndex.from_arrays(
            [pivot.index, pivot.index], names=["ann_date", "biz_date"]
        )
        out_path = MATRIX_DIR / f"{name}.parquet"
        pivot.to_parquet(out_path)
        print(f"  → {out_path} ({pivot.shape})")

        date_range = (str(pivot.index.get_level_values("biz_date").min().date()),
                      str(pivot.index.get_level_values("biz_date").max().date()))
        idx_list = "\n".join(f"| `{k}` | {v} |" for k, v in BROAD_INDICES.items())
        md = f"""# {name}

> 上游: [[raw/gild/cn_eq_index_quote/README|gild 指数日行情]]

## 1. 数据说明

宽基指数日频 {field} 数据。

- **形态**: date × index (MultiIndex: ann_date=biz_date=trading_day)
- **来源**: gild `QT_IndexQuote`

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 时间 | {date_range[0]} ~ {date_range[1]} |
| 频率 | 日频 |

## 3. 列定义

| 列名 | 指数名称 |
|---|---|
{idx_list}

## 4. 使用限制

- 万得全A (881001) 为 Wind 专有, 此处用 000985 中证全指替代
- change_pct 为百分比
"""
        (MATRIX_DIR / f"{name}.md").write_text(md, encoding="utf-8")

    print("Done.")


if __name__ == "__main__":
    main()
