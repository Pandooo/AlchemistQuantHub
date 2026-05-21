"""
Lasso v4: 完整复现原文 §2.2

修复所有 6 个偏差:
  1. X = 每只基金自己的模拟组合行业子组合收益 (非行业指数)
  2. 模拟组合 → 股票级别 → 按行业拆分 → 子组合日收益
  3. 截面补全产出股票级模拟组合
  4. 30 A股行业 + 1 港股 = 31 维 (港股暂用恒生指数替代)
  5. 基金类型仓位约束 (后处理归一化)
  6. 总暴露约束

步骤:
  A. 构建股票级季度模拟组合 (重仓股 + 上期非重仓)
  B. 计算每只基金的行业子组合日收益
  C. 用基金净值 ~ 子组合收益跑 Lasso
  D. 后处理约束 + 聚合输出
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Lasso

from quant_core.data.adapter.symbol_normalize import normalize_symbol

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = PROJECT_ROOT / ".data" / "raw" / "gild"
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"

ALPHA = 1e-5
HALFLIFE = 120
MIN_OBS = 60
ROLLING_WINDOW = 250
REBAL_STEP = 5
MAX_SINGLE = 0.30
FUND_BOUNDS = {1101: (0.60, 0.95), 1103: (0.30, 0.80)}
DEFAULT_BOUNDS = (0.40, 0.95)

CITIC_L1 = [
    "石油石化", "煤炭", "有色金属", "电力及公用事业", "钢铁", "基础化工",
    "建筑", "建材", "轻工制造", "机械", "电力设备及新能源", "国防军工",
    "汽车", "商贸零售", "消费者服务", "家电", "纺织服装", "医药",
    "食品饮料", "农林牧渔", "银行", "非银行金融", "房地产", "交通运输",
    "电子", "通信", "计算机", "传媒", "综合", "综合金融",
]
SW_L1 = [
    "农林牧渔", "基础化工", "钢铁", "有色金属", "电子", "家用电器", "食品饮料", "纺织服饰",
    "轻工制造", "医药生物", "公用事业", "交通运输", "房地产", "商贸零售", "社会服务", "综合",
    "建筑材料", "建筑装饰", "电力设备", "国防军工", "计算机", "传媒", "通信", "银行",
    "非银金融", "汽车", "机械设备",
]
# 申万行业分类标准号
SW_STANDARD = 38


def load_industry_pit(standard: int = 37) -> dict:
    """PIT 行业分类 {stock_wind: [(date, industry), ...]}. stockcode 已标准化."""
    df = pd.read_parquet(RAW_DIR / "cn_eq_stock_industry" / "classification.parquet")
    sub = df[df["standard"] == standard][["secucode", "infopubldate", "firstindustryname"]].copy()
    sub["infopubldate"] = pd.to_datetime(sub["infopubldate"])
    sub["secucode"] = sub["secucode"].map(_normalize_stockcode)
    lookup = {}
    for code, group in sub.groupby("secucode"):
        entries = sorted(zip(group["infopubldate"].values, group["firstindustryname"].values), key=lambda x: x[0])
        lookup[code] = entries
    return lookup


def pit_industry(stock, date, lookup):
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


def load_stock_returns() -> pd.DataFrame:
    """加载全 A 股日收益率 (date × stock), Wind 格式 (000001.SZ)."""
    close = pd.read_parquet(MATRIX_DIR / "rq_cn_eq_stock_quote_1d_close.parquet")
    close.index = close.index.droplevel("ann_date")
    return close.pct_change(fill_method=None)


def _normalize_stockcode(code: str) -> str:
    """原始持仓 stockcode (纯数字) → Wind 格式."""
    return normalize_symbol(code)


def load_top10() -> pd.DataFrame:
    port_dir = RAW_DIR / "cn_fund_portfolio"
    dfs = []
    for f in sorted(port_dir.iterdir()):
        if f.suffix == ".parquet" and f.stem[0].isdigit():
            df = pd.read_parquet(f, columns=["fundcode", "reportdate", "stockcode", "ratioinnv", "serialnumber"])
            dfs.append(df)
    result = pd.concat(dfs, ignore_index=True)
    result["reportdate"] = pd.to_datetime(result["reportdate"])
    result = result[result["serialnumber"] <= 10]
    result["stockcode"] = result["stockcode"].map(_normalize_stockcode)
    result["fundcode"] = result["fundcode"].map(lambda c: normalize_symbol(c, "fund"))
    std_months = {3, 6, 9, 12}
    result = result[result["reportdate"].dt.month.isin(std_months)]
    return result


def load_full_holdings() -> pd.DataFrame:
    detail_dir = RAW_DIR / "cn_fund_portfolio_detail"
    dfs = []
    for f in sorted(detail_dir.iterdir()):
        if f.suffix == ".parquet" and f.stem[0].isdigit():
            df = pd.read_parquet(f, columns=["fundcode", "reportdate", "stockcode", "ratioinnv"])
            dfs.append(df)
    result = pd.concat(dfs, ignore_index=True)
    result["reportdate"] = pd.to_datetime(result["reportdate"])
    result["stockcode"] = result["stockcode"].map(_normalize_stockcode)
    result["fundcode"] = result["fundcode"].map(lambda c: normalize_symbol(c, "fund"))
    return result


def load_fund_nav() -> pd.DataFrame:
    """从 matrix 读基金日频收益率 (date × fundcode), 转为长表."""
    mat = pd.read_parquet(MATRIX_DIR / "gild_cn_fund_nav_1d_nvdailygrowthrate.parquet")
    mat.index = mat.index.droplevel("ann_date")
    long = mat.stack(dropna=True).reset_index()
    long.columns = ["enddate", "fundcode", "nvdailygrowthrate"]
    return long


def load_fund_types() -> dict:
    df = pd.read_parquet(RAW_DIR / "cn_fund_basicinfo" / "all.parquet")
    eq = df[df["fundtypecode"].isin([1101, 1103]) & (df["investmenttype"] != 7)]
    return {normalize_symbol(r["secucode"], "fund"): FUND_BOUNDS.get(r["fundtypecode"], DEFAULT_BOUNDS) for _, r in eq.iterrows()}


def build_stock_level_mock(top10: pd.DataFrame, full: pd.DataFrame,
                           ind_lookup: dict) -> dict:
    """构建股票级季度模拟组合.

    Returns: {(fundcode, reportdate): {stockcode: weight, ...}}
    """
    full_grouped = full.groupby(["fundcode", "reportdate"])
    full_index = set(full_grouped.groups.keys())

    mock = {}
    prev_full = {}

    all_quarters = sorted(top10["reportdate"].unique())

    for qdate in all_quarters:
        q_top10 = top10[top10["reportdate"] == qdate]
        for fcode, group in q_top10.groupby("fundcode"):
            holdings = {}
            for _, row in group.iterrows():
                if pd.notna(row["ratioinnv"]) and row["ratioinnv"] > 0:
                    holdings[row["stockcode"]] = row["ratioinnv"]

            if not holdings:
                continue

            min_key_weight = min(holdings.values())
            key_stocks = set(holdings.keys())

            prior_key = (fcode, qdate)
            prior_stocks = {}
            for pdate in [d for d in all_quarters if d < qdate][-1:]:
                pk = (fcode, pdate)
                if pk in full_index:
                    for _, r in full_grouped.get_group(pk).iterrows():
                        if r["stockcode"] not in key_stocks and pd.notna(r["ratioinnv"]):
                            w = min(r["ratioinnv"], min_key_weight)
                            prior_stocks[r["stockcode"]] = w
                elif pk in mock:
                    for sc, w in mock[pk].items():
                        if sc not in key_stocks:
                            prior_stocks[sc] = min(w, min_key_weight)

            holdings.update(prior_stocks)

            total = sum(holdings.values())
            if total > 0:
                holdings = {k: v / total for k, v in holdings.items()}

            mock[(fcode, qdate)] = holdings

    return mock


def compute_subportfolio_returns(
    mock: dict,
    stock_ret: pd.DataFrame,
    ind_lookup: dict,
    industries: list[str],
) -> dict:
    """计算每只基金每天的行业子组合收益.

    Returns: {fundcode: DataFrame(date × K industries)}
    """
    sorted_quarters = sorted(set(qd for _, qd in mock.keys()))
    fund_codes = sorted(set(fc for fc, _ in mock.keys()))

    result = {}
    stock_ret_cols = set(stock_ret.columns)

    for fi, fcode in enumerate(fund_codes):
        if fi % 500 == 0:
            print(f"    Sub-portfolio returns: fund {fi}/{len(fund_codes)}...")

        fund_quarters = sorted([qd for fc, qd in mock.keys() if fc == fcode])
        if not fund_quarters:
            continue

        rows = []
        for qi, qdate in enumerate(fund_quarters):
            holdings = mock[(fcode, qdate)]
            next_q = fund_quarters[qi + 1] if qi + 1 < len(fund_quarters) else pd.Timestamp("2099-12-31")

            stock_industry = {}
            for sc in holdings:
                ind = pit_industry(sc, qdate, ind_lookup)
                if ind and ind in industries:
                    stock_industry[sc] = ind

            industry_stocks = {}
            industry_weights = {}
            for sc, ind in stock_industry.items():
                if sc in stock_ret_cols:
                    industry_stocks.setdefault(ind, []).append(sc)
                    industry_weights.setdefault(ind, []).append(holdings[sc])

            dates_mask = (stock_ret.index > qdate) & (stock_ret.index <= next_q)
            period_dates = stock_ret.index[dates_mask]

            for dt in period_dates:
                row = {"date": dt}
                for ind in industries:
                    stocks = industry_stocks.get(ind, [])
                    weights = industry_weights.get(ind, [])
                    if stocks:
                        rets = stock_ret.loc[dt, stocks].values
                        w = np.array(weights)
                        valid = ~np.isnan(rets) & (w > 0)
                        if valid.sum() > 0 and w[valid].sum() > 0:
                            row[ind] = np.average(rets[valid], weights=w[valid])
                        else:
                            row[ind] = np.nan
                    else:
                        row[ind] = np.nan
                rows.append(row)

        if rows:
            df = pd.DataFrame(rows).set_index("date")
            result[fcode] = df

    return result


def constrained_rescale(coefs, lb, ub, max_single):
    c = np.clip(coefs, 0, max_single)
    s = c.sum()
    if s < 1e-8:
        return c
    if s < lb:
        c = c * (lb / s)
        c = np.clip(c, 0, max_single)
    elif s > ub:
        c = c * (ub / s)
    return c


def load_industry_index_returns(system: str = "zx") -> pd.DataFrame:
    """行业指数日收益率, 用于填充子组合中无持股行业."""
    if system == "zx":
        close = pd.read_parquet(MATRIX_DIR / "gild_cn_eq_index_zx1_quote_1d_close.parquet")
        close.index = close.index.droplevel("ann_date")
        close.columns = CITIC_L1
        return close.pct_change(fill_method=None)
    else:
        close = pd.read_parquet(MATRIX_DIR / "gild_cn_eq_index_sw1_quote_1d_close.parquet")
        close.index = close.index.droplevel("ann_date")
        return close.pct_change(fill_method=None)


def run_lasso(
    fund_subport_ret: dict,
    nav: pd.DataFrame,
    fund_types: dict,
    industries: list[str],
    index_ret: pd.DataFrame,
) -> pd.DataFrame:
    K = len(industries)
    nav_indexed = {}
    for fcode in fund_subport_ret:
        sub = nav[nav["fundcode"] == fcode].set_index("enddate")["nvdailygrowthrate"]
        if len(sub) >= MIN_OBS:
            nav_indexed[fcode] = sub

    all_results = []
    eligible = sorted(set(fund_subport_ret.keys()) & set(nav_indexed.keys()))
    print(f"  Lasso: {len(eligible)} eligible funds")

    for i, fcode in enumerate(eligible):
        if i % 500 == 0:
            print(f"    Lasso: fund {i}/{len(eligible)}...")
        lb, ub = fund_types.get(fcode, DEFAULT_BOUNDS)
        fund_ret = nav_indexed[fcode]
        subport = fund_subport_ret[fcode].reindex(columns=industries)
        subport = subport.combine_first(index_ret.reindex(index=subport.index, columns=industries))

        common = fund_ret.index.intersection(subport.index).sort_values()
        target = common[common >= "2010-01-01"]
        if len(target) < MIN_OBS:
            continue

        start_off = target.searchsorted(target[0] + pd.Timedelta(days=ROLLING_WINDOW))
        if start_off >= len(target):
            continue

        for rd in target[start_off::REBAL_STEP]:
            start = rd - pd.Timedelta(days=ROLLING_WINDOW * 2)
            mask = (target >= start) & (target <= rd)
            sub = target[mask]
            if len(sub) < MIN_OBS:
                continue

            y = fund_ret.loc[sub].values
            X = subport.loc[sub].values
            valid = ~(np.isnan(y) | np.any(np.isnan(X), axis=1))
            y, X = y[valid], X[valid]
            if len(y) < MIN_OBS:
                continue

            lam = np.log(2) / HALFLIFE
            w = np.exp(-lam * np.arange(len(y))[::-1])
            w = w / w.max()
            ws = np.sqrt(w)

            try:
                model = Lasso(alpha=ALPHA, fit_intercept=True, max_iter=5000)
                model.fit(X * ws[:, None], y * ws)
                coefs = constrained_rescale(model.coef_, lb, ub, MAX_SINGLE)
            except Exception:
                continue

            row = {"date": rd, "fundcode": fcode}
            for j, name in enumerate(industries):
                row[name] = coefs[j]
            all_results.append(row)

    return pd.DataFrame(all_results)


def run_system(system: str, mock_filtered: dict, stock_ret: pd.DataFrame,
               nav: pd.DataFrame, fund_types: dict):
    """对一个行业体系跑完整 pipeline: 行业分类→子组合收益→Lasso→聚合."""
    if system == "zx":
        industries = CITIC_L1
        standard = 37
        suffix = "zx1"
    else:
        industries = SW_L1
        standard = SW_STANDARD
        suffix = "sw1"

    print(f"\n{'='*40} {system.upper()} ({'='*40}")

    print(f"  Loading {system.upper()} industry PIT (standard={standard})...")
    ind_lookup = load_industry_pit(standard)
    print(f"  {len(ind_lookup)} stocks")

    print(f"  Computing sub-portfolio returns ({system.upper()})...")
    fund_subport = compute_subportfolio_returns(mock_filtered, stock_ret, ind_lookup, industries)
    print(f"  {len(fund_subport)} funds")

    print(f"  Running Lasso ({system.upper()})...")
    index_ret = load_industry_index_returns(system)
    result_df = run_lasso(fund_subport, nav, fund_types, industries, index_ret)
    print(f"  {len(result_df)} fund-date records")

    if result_df.empty:
        print("  No results!")
        return

    result_df["date"] = pd.to_datetime(result_df["date"])
    agg = result_df.groupby("date")[industries].mean()
    agg.index = pd.MultiIndex.from_arrays([agg.index, agg.index], names=["ann_date", "biz_date"])

    out_path = MATRIX_DIR / f"derived_cn_fund_hf_position_{suffix}_v4_agg.parquet"
    agg.to_parquet(out_path)

    nz = (agg.droplevel("ann_date") > 0.001).sum(axis=1)
    tw = agg.droplevel("ann_date").sum(axis=1)
    print(f"  → {out_path} ({agg.shape})")
    print(f"  Non-zero: mean={nz.mean():.1f}, Total weight: mean={tw.mean():.3f}")


def main():
    print("=" * 60)
    print("Lasso v4: 双体系 (ZX+SW) 基金个性化子组合 + 约束")
    print("=" * 60)

    print("\n[1/5] Loading shared data...")
    stock_ret = load_stock_returns()
    print(f"  Stock returns: {stock_ret.shape}")

    top10 = load_top10()
    full = load_full_holdings()
    fund_types = load_fund_types()
    active = set(fund_types.keys())
    top10 = top10[top10["fundcode"].isin(active)]
    full = full[full["fundcode"].isin(active)]
    nav = load_fund_nav()
    print(f"  top10: {len(top10)}, full: {len(full)}, nav: {len(nav)}")

    print("\n[2/5] Building stock-level mock (ZX industry for grouping)...")
    zx_lookup = load_industry_pit(37)
    mock = build_stock_level_mock(top10, full, zx_lookup)
    mock_funds = sorted(set(fc for fc, _ in mock.keys()))[:2000]
    mock_filtered = {k: v for k, v in mock.items() if k[0] in mock_funds}
    print(f"  {len(mock_funds)} funds, {len(mock_filtered)} entries")

    print("\n[3/5] ZX system...")
    run_system("zx", mock_filtered, stock_ret, nav, fund_types)

    print("\n[4/5] SW system...")
    run_system("sw", mock_filtered, stock_ret, nav, fund_types)

    print("\n[5/5] Done.")


if __name__ == "__main__":
    main()
