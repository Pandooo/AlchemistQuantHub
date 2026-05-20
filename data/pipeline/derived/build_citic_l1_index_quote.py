"""
构建中信一级行业指数日行情 matrix (close + change_pct)。

输入: .data/raw/gild/cn_eq_index_quote/ (年度分区 + incr)
输出: .data/matrix/gild_cn_eq_index_zx1_quote_1d_close.parquet + .md
      .data/matrix/gild_cn_eq_index_zx1_quote_1d_change_pct.parquet + .md
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = PROJECT_ROOT / ".data" / "raw" / "gild" / "cn_eq_index_quote"
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"

CITIC_L1_CODES = [f"CI005{i:03d}" for i in range(1, 31)]

CITIC_L1_NAMES = {
    "CI005001": "石油石化", "CI005002": "煤炭", "CI005003": "有色金属",
    "CI005004": "电力及公用事业", "CI005005": "钢铁", "CI005006": "基础化工",
    "CI005007": "建筑", "CI005008": "建材", "CI005009": "轻工制造",
    "CI005010": "机械", "CI005011": "电力设备及新能源", "CI005012": "国防军工",
    "CI005013": "汽车", "CI005014": "商贸零售", "CI005015": "消费者服务",
    "CI005016": "家电", "CI005017": "纺织服装", "CI005018": "医药",
    "CI005019": "食品饮料", "CI005020": "农林牧渔", "CI005021": "银行",
    "CI005022": "非银行金融", "CI005023": "房地产", "CI005024": "交通运输",
    "CI005025": "电子", "CI005026": "通信", "CI005027": "计算机",
    "CI005028": "传媒", "CI005029": "综合", "CI005030": "综合金融",
}


def _load_raw() -> pd.DataFrame:
    dfs = []
    for f in sorted(RAW_DIR.iterdir()):
        if f.suffix == ".parquet" and (f.stem[0].isdigit() or f.stem == "incr"):
            df = pd.read_parquet(
                f, columns=["secu_code", "trading_day", "close_price", "prev_close", "change_pct"]
            )
            df = df[df["secu_code"].isin(CITIC_L1_CODES)]
            if len(df):
                dfs.append(df)
    all_data = pd.concat(dfs, ignore_index=True)
    all_data = all_data.drop_duplicates(subset=["secu_code", "trading_day"], keep="last")
    all_data["trading_day"] = pd.to_datetime(all_data["trading_day"])
    return all_data.sort_values(["secu_code", "trading_day"])


def _build_matrix(raw: pd.DataFrame, field: str) -> pd.DataFrame:
    pivot = raw.pivot(index="trading_day", columns="secu_code", values=field)
    pivot = pivot.reindex(columns=CITIC_L1_CODES)
    pivot.index = pd.MultiIndex.from_arrays(
        [pivot.index, pivot.index], names=["ann_date", "biz_date"]
    )
    return pivot


def _write_md(name: str, field: str, shape: tuple, date_range: tuple[str, str]) -> None:
    industry_list = "\n".join(
        f"| `{code}` | {CITIC_L1_NAMES[code]} |" for code in CITIC_L1_CODES
    )
    md = f"""# {name}

> 上游: [[raw/gild/cn_eq_index_quote/README|gild 指数日行情]] · [[raw/gild/cn_eq_index_basicinfo/README|指数基本信息]]

## 1. 数据说明

中信一级 30 个行业指数的日频 {field} 数据, 从 gild `cn_eq_index_quote` 筛选 CI005001-CI005030 后 pivot.

- **形态**: OTV pivot → date × industry (MultiIndex: ann_date=biz_date=trading_day)
- **来源**: gild `QT_IndexQuote` 筛 中信一级行业指数
- **字段**: `{field}`
- **shape**: {shape[0]} 交易日 × {shape[1]} 行业

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 中信一级行业指数 (30 个) |
| 时间 | {date_range[0]} ~ {date_range[1]} |
| 频率 | 日频 |

## 3. 列定义

| 列名 (secu_code) | 行业 |
|---|---|
{industry_list}

## 4. 使用限制

- 2005 年前部分行业指数无数据 (早期行业分类尚未建立)
- change_pct 为百分比 (如 1.5 表示 1.5%)
- 行业体系为中信 2019 版 (standard=37), 与旧版有行业名变更
"""
    (MATRIX_DIR / f"{name}.md").write_text(md, encoding="utf-8")


def main() -> None:
    print("Loading raw index quote data...")
    raw = _load_raw()
    print(f"  {len(raw)} rows, {raw['secu_code'].nunique()} indices, "
          f"{raw['trading_day'].min().date()} ~ {raw['trading_day'].max().date()}")

    for field, raw_col in [("close", "close_price"), ("change_pct", "change_pct")]:
        name = f"gild_cn_eq_index_zx1_quote_1d_{field}"
        print(f"Building {name}...")
        mat = _build_matrix(raw, raw_col)
        out_path = MATRIX_DIR / f"{name}.parquet"
        mat.to_parquet(out_path)
        date_range = (str(mat.index.get_level_values("biz_date").min().date()),
                      str(mat.index.get_level_values("biz_date").max().date()))
        _write_md(name, field, mat.shape, date_range)
        print(f"  → {out_path} ({mat.shape})")

    print("Done.")


if __name__ == "__main__":
    main()
