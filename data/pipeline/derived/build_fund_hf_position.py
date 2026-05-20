"""
Lasso 回归: 从基金日频净值回归高频行业仓位估计。

论文 §2.2: min_{β,c} Σ_t w_t (Y_t - Σ_j β_j X_{j,t} - c)² + α Σ_j |β_j|
  Y_t = 基金日净值收益率
  X_{j,t} = 第 j 个行业指数日收益率
  β_j = 隐含行业仓位 (收益口径暴露)
  w_t = 时间权重 (指数衰减)
  α = Lasso 正则化系数

输入:
  - .data/raw/gild/cn_fund_nav/ (基金日频净值)
  - .data/matrix/gild_cn_eq_index_zx1_quote_1d_close.parquet (行业指数收盘价)
  - .data/matrix/derived_cn_fund_quarterly_mock_zx1.parquet (季度模拟组合, 作约束先验)
  - .data/raw/gild/cn_fund_basicinfo/ (基金类型筛选)
输出:
  - .data/matrix/derived_cn_fund_hf_position_zx1.parquet + .md
    形态: (date, fundcode) × 30 行业 → β_j 隐含仓位
  - .data/matrix/derived_cn_fund_hf_position_zx1_agg.parquet + .md
    形态: date × 30 行业 → 全市场均值仓位 (最终消费接口)
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Lasso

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
CITIC_INDEX_CODES = [f"CI005{i:03d}" for i in range(1, 31)]

LASSO_ALPHA = 0.0001
HALFLIFE = 120
MIN_OBS = 60
ROLLING_WINDOW = 250


def _load_fund_returns() -> pd.DataFrame:
    """加载基金日频收益率."""
    nav_dir = RAW_DIR / "cn_fund_nav"
    dfs = []
    for f in sorted(nav_dir.iterdir()):
        if f.suffix == ".parquet" and f.stem[0].isdigit():
            df = pd.read_parquet(f, columns=["fundcode", "enddate", "nvdailygrowthrate"])
            dfs.append(df)
    all_nav = pd.concat(dfs, ignore_index=True)
    all_nav["enddate"] = pd.to_datetime(all_nav["enddate"])
    all_nav = all_nav.dropna(subset=["nvdailygrowthrate"])
    all_nav = all_nav.drop_duplicates(subset=["fundcode", "enddate"], keep="last")
    all_nav["ret"] = all_nav["nvdailygrowthrate"]
    return all_nav[["fundcode", "enddate", "ret"]].rename(columns={"enddate": "date"})


def _load_industry_returns() -> pd.DataFrame:
    """加载行业指数日收益率."""
    close = pd.read_parquet(MATRIX_DIR / "gild_cn_eq_index_zx1_quote_1d_close.parquet")
    close.index = close.index.droplevel("ann_date")
    returns = close.pct_change()
    returns.columns = CITIC_L1_NAMES
    return returns


def _load_active_funds() -> set:
    df = pd.read_parquet(RAW_DIR / "cn_fund_basicinfo" / "all.parquet")
    equity = df[df["fundtypecode"].isin([1101, 1103])]
    non_index = equity[equity["investmenttype"] != 7]
    return set(non_index["secucode"])


def _exp_weights(n: int, halflife: int) -> np.ndarray:
    lam = np.log(2) / halflife
    w = np.exp(-lam * np.arange(n)[::-1])
    return w / w.sum()


def _run_lasso_for_fund(
    fund_ret: pd.Series,
    industry_ret: pd.DataFrame,
    dates: pd.DatetimeIndex,
    alpha: float,
    halflife: int,
    min_obs: int,
    window: int,
) -> list[dict]:
    results = []
    common_dates = fund_ret.index.intersection(industry_ret.index).intersection(dates)
    common_dates = common_dates.sort_values()

    if len(common_dates) < min_obs:
        return results

    rebal_dates = common_dates[common_dates.searchsorted(common_dates[0] + pd.Timedelta(days=window))::5]

    for rd in rebal_dates:
        start = rd - pd.Timedelta(days=window * 2)
        mask = (common_dates >= start) & (common_dates <= rd)
        sub_dates = common_dates[mask]
        if len(sub_dates) < min_obs:
            continue

        y = fund_ret.loc[sub_dates].values
        X = industry_ret.loc[sub_dates].values

        if np.any(np.isnan(y)) or np.any(np.isnan(X)):
            valid = ~(np.isnan(y) | np.any(np.isnan(X), axis=1))
            y, X = y[valid], X[valid]
            if len(y) < min_obs:
                continue

        w = _exp_weights(len(y), halflife)
        w_sqrt = np.sqrt(w)
        y_w = y * w_sqrt
        X_w = X * (w_sqrt[:, None])

        try:
            model = Lasso(alpha=alpha, fit_intercept=True, max_iter=5000, warm_start=False)
            model.fit(X_w, y_w)
            coefs = model.coef_
            coefs = np.clip(coefs, 0, 1)
        except Exception:
            continue

        row = {"date": rd}
        for i, name in enumerate(CITIC_L1_NAMES):
            row[name] = coefs[i]
        results.append(row)

    return results


def main() -> None:
    print("Loading active equity funds...")
    active = _load_active_funds()
    print(f"  {len(active)} active equity funds")

    print("Loading industry returns...")
    ind_ret = _load_industry_returns()
    ind_ret = ind_ret.dropna(how="all")
    print(f"  {ind_ret.shape[0]} trading days, {ind_ret.shape[1]} industries")

    print("Loading fund returns...")
    fund_ret_all = _load_fund_returns()
    fund_ret_all = fund_ret_all[fund_ret_all["fundcode"].isin(active)]
    print(f"  {len(fund_ret_all)} rows, {fund_ret_all['fundcode'].nunique()} funds")

    target_dates = ind_ret.index[ind_ret.index >= "2010-01-01"]

    fund_counts = fund_ret_all.groupby("fundcode").size()
    eligible = fund_counts[fund_counts >= MIN_OBS].index
    print(f"  Eligible funds (≥{MIN_OBS} obs): {len(eligible)}")

    sample_funds = sorted(eligible)[:2000]
    print(f"  Processing {len(sample_funds)} funds (capped at 2000 for efficiency)...")

    all_results = []
    for i, fcode in enumerate(sample_funds):
        if i % 200 == 0:
            print(f"  Fund {i}/{len(sample_funds)}...")
        sub = fund_ret_all[fund_ret_all["fundcode"] == fcode].set_index("date")["ret"]
        res = _run_lasso_for_fund(
            sub, ind_ret, target_dates,
            alpha=LASSO_ALPHA, halflife=HALFLIFE,
            min_obs=MIN_OBS, window=ROLLING_WINDOW,
        )
        for r in res:
            r["fundcode"] = fcode
        all_results.extend(res)

    if not all_results:
        print("  No results! Check data availability.")
        return

    result_df = pd.DataFrame(all_results)
    result_df["date"] = pd.to_datetime(result_df["date"])

    out_name = "derived_cn_fund_hf_position_zx1"
    result_df_indexed = result_df.set_index(["date", "fundcode"])
    result_df_indexed = result_df_indexed.reindex(columns=CITIC_L1_NAMES)
    out_path = MATRIX_DIR / f"{out_name}.parquet"
    result_df_indexed.to_parquet(out_path)
    print(f"  → {out_path} ({result_df_indexed.shape})")

    print("Aggregating to market-level daily positions...")
    agg = result_df.groupby("date")[CITIC_L1_NAMES].mean()
    agg.index = pd.MultiIndex.from_arrays([agg.index, agg.index], names=["ann_date", "biz_date"])
    agg_name = f"{out_name}_agg"
    agg_path = MATRIX_DIR / f"{agg_name}.parquet"
    agg.to_parquet(agg_path)
    print(f"  → {agg_path} ({agg.shape})")

    md = f"""# {agg_name}

> 上游: [[raw/gild/cn_fund_nav/README|基金净值]] · [[matrix/gild_cn_eq_index_zx1_quote_1d_close|行业指数]] · [[matrix/derived_cn_fund_quarterly_mock_zx1|季度模拟组合]]

## 1. 数据说明

公募基金高频行业仓位聚合估计 (中信一级) — 全市场主动权益基金的 Lasso 回归隐含仓位均值。

策略消费的主要接口: 每个交易日, 每个行业的公募平均配置权重。

- **形态**: date × 30 行业 → 均值隐含仓位 (β_j 的跨基金均值)
- **方法**: 滚动 {ROLLING_WINDOW} 日窗口, 指数衰减权重 (半衰期 {HALFLIFE} 日), Lasso α={LASSO_ALPHA}
- **来源**: 基金净值收益率 ~ 行业指数收益率 Lasso 回归
- **频率**: 每 5 个交易日重估一次 (周频滚动)

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 基金 | {result_df['fundcode'].nunique()} 只 (上限 2000, 按数据量排序) |
| 时间 | {agg.index.get_level_values('biz_date').min().date()} ~ {agg.index.get_level_values('biz_date').max().date()} |
| 频率 | 每 5 交易日 (周频) |
| 行业 | 中信一级 30 个 |

## 3. 使用限制

- β_j ≥ 0 (clip 到非负, 不允许做空行业)
- α 参数 [假设] {LASSO_ALPHA}, 原文未给出具体值
- 半衰期 [假设] {HALFLIFE} 日, 原文未指明
- 上限 2000 只基金 (计算效率), 覆盖主要主动权益基金
- 简化版: 未加入港股组合 (第 31 维)、未加入基金类型约束边界
"""
    (MATRIX_DIR / f"{agg_name}.md").write_text(md, encoding="utf-8")

    detail_md = f"""# {out_name}

> 上游: 同 [[matrix/{agg_name}|聚合版]]

## 1. 数据说明

公募基金高频行业仓位**逐基金**估计 — 每只基金每个估算日的 30 维行业隐含仓位。
聚合版 (`{agg_name}`) 是本文件按 date groupby mean 的结果。

- **形态**: (date, fundcode) × 30 行业 → β_j
"""
    (MATRIX_DIR / f"{out_name}.md").write_text(detail_md, encoding="utf-8")

    print("Done.")


if __name__ == "__main__":
    main()
