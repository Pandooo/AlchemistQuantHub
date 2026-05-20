"""
约束 Lasso v3: scipy.optimize + 仓位上下界 + 总和约束。

原文 p10 关键约束:
  1. 基金类型设置权益仓位约束 (股票型 60-95%, 混合型 30-80%)
  2. 单行业暴露上限 (≤30%)
  3. 总暴露不超过可解释仓位边界

实现: SLSQP 优化
  minimize Σ w_t (y_t - Σ β_j x_{j,t} - c)² + α Σ β_j
  s.t. 0 ≤ β_j ≤ 0.30
       lb_total ≤ Σ β_j ≤ ub_total
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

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

CITIC_L1_NAMES = [
    "石油石化", "煤炭", "有色金属", "电力及公用事业", "钢铁", "基础化工",
    "建筑", "建材", "轻工制造", "机械", "电力设备及新能源", "国防军工",
    "汽车", "商贸零售", "消费者服务", "家电", "纺织服装", "医药",
    "食品饮料", "农林牧渔", "银行", "非银行金融", "房地产", "交通运输",
    "电子", "通信", "计算机", "传媒", "综合", "综合金融",
]
SW_L1_NAMES = [
    '农林牧渔','基础化工','钢铁','有色金属','电子','家用电器','食品饮料','纺织服饰',
    '轻工制造','医药生物','公用事业','交通运输','房地产','商贸零售','社会服务','综合',
    '建筑材料','建筑装饰','电力设备','国防军工','计算机','传媒','通信','银行',
    '非银金融','汽车','机械设备',
]


def _load_industry_returns(system: str) -> tuple[pd.DataFrame, list[str]]:
    if system == "zx":
        df = pd.read_parquet(MATRIX_DIR / "gild_cn_eq_index_zx1_quote_1d_close.parquet")
        df.index = df.index.droplevel("ann_date")
        df.columns = CITIC_L1_NAMES
        return df.pct_change().dropna(how="all"), CITIC_L1_NAMES
    else:
        df = pd.read_parquet(MATRIX_DIR / "gild_cn_eq_index_sw1_quote_1d_close.parquet")
        df.index = df.index.droplevel("ann_date")
        return df.pct_change().dropna(how="all"), SW_L1_NAMES


def _load_fund_returns() -> pd.DataFrame:
    dfs = []
    for f in sorted((RAW_DIR / "cn_fund_nav").iterdir()):
        if f.suffix == ".parquet" and f.stem[0].isdigit():
            df = pd.read_parquet(f, columns=["fundcode", "enddate", "nvdailygrowthrate"])
            dfs.append(df)
    nav = pd.concat(dfs, ignore_index=True)
    nav["enddate"] = pd.to_datetime(nav["enddate"])
    nav = nav.dropna(subset=["nvdailygrowthrate"])
    return nav.drop_duplicates(subset=["fundcode", "enddate"], keep="last")


def _load_fund_types() -> dict[str, tuple[float, float]]:
    df = pd.read_parquet(RAW_DIR / "cn_fund_basicinfo" / "all.parquet")
    equity = df[df["fundtypecode"].isin([1101, 1103]) & (df["investmenttype"] != 7)]
    result = {}
    for _, row in equity.iterrows():
        bounds = FUND_BOUNDS.get(row["fundtypecode"], DEFAULT_BOUNDS)
        result[row["secucode"]] = bounds
    return result


def _exp_weights(n: int) -> np.ndarray:
    lam = np.log(2) / HALFLIFE
    w = np.exp(-lam * np.arange(n)[::-1])
    return w / w.max()


def _constrained_lasso(y: np.ndarray, X: np.ndarray, w: np.ndarray,
                       alpha: float, lb_total: float, ub_total: float,
                       max_single: float, K: int) -> np.ndarray | None:
    w_sqrt = np.sqrt(w)
    yw = y * w_sqrt
    Xw = X * w_sqrt[:, None]

    def objective(params):
        beta = params[:K]
        c = params[K]
        residual = yw - Xw @ beta - c * w_sqrt
        mse = np.sum(residual ** 2) / len(yw)
        l1 = alpha * np.sum(beta)
        return mse + l1

    x0 = np.zeros(K + 1)
    x0[:K] = ub_total / K
    bounds = [(0, max_single)] * K + [(-0.1, 0.1)]
    constraints = [
        {"type": "ineq", "fun": lambda p: np.sum(p[:K]) - lb_total},
        {"type": "ineq", "fun": lambda p: ub_total - np.sum(p[:K])},
    ]

    try:
        res = minimize(objective, x0, method="SLSQP", bounds=bounds,
                       constraints=constraints, options={"maxiter": 200, "ftol": 1e-10})
        if res.success:
            return res.x[:K]
    except Exception:
        pass
    return None


def run_system(system: str, fund_types: dict, nav: pd.DataFrame) -> pd.DataFrame:
    ind_ret, names = _load_industry_returns(system)
    K = len(names)
    print(f"\n[{system.upper()}] {K} industries, {ind_ret.shape[0]} days")

    active_funds = set(fund_types.keys())
    nav_active = nav[nav["fundcode"].isin(active_funds)]
    fund_counts = nav_active.groupby("fundcode").size()
    eligible = sorted(fund_counts[fund_counts >= MIN_OBS].index)[:2000]
    print(f"  {len(eligible)} eligible funds")

    target_dates = ind_ret.index[ind_ret.index >= "2010-01-01"]
    all_results = []

    for i, fcode in enumerate(eligible):
        if i % 500 == 0:
            print(f"  Fund {i}/{len(eligible)}...")
        lb, ub = fund_types.get(fcode, DEFAULT_BOUNDS)
        fsub = nav_active[nav_active["fundcode"] == fcode].set_index("enddate")["nvdailygrowthrate"]
        common = fsub.index.intersection(ind_ret.index).intersection(target_dates).sort_values()
        if len(common) < MIN_OBS:
            continue

        start_offset = common.searchsorted(common[0] + pd.Timedelta(days=ROLLING_WINDOW))
        if start_offset >= len(common):
            continue
        rebal_dates = common[start_offset::REBAL_STEP]

        for rd in rebal_dates:
            start = rd - pd.Timedelta(days=ROLLING_WINDOW * 2)
            mask = (common >= start) & (common <= rd)
            sub = common[mask]
            if len(sub) < MIN_OBS:
                continue

            y_raw = fsub.loc[sub].values
            X_raw = ind_ret.loc[sub].values
            valid = ~(np.isnan(y_raw) | np.any(np.isnan(X_raw), axis=1))
            y_raw, X_raw = y_raw[valid], X_raw[valid]
            if len(y_raw) < MIN_OBS:
                continue

            w = _exp_weights(len(y_raw))
            coefs = _constrained_lasso(y_raw, X_raw, w, ALPHA, lb, ub, MAX_SINGLE, K)
            if coefs is None:
                continue

            row = {"date": rd}
            for j, name in enumerate(names):
                row[name] = coefs[j]
            all_results.append(row)

    if not all_results:
        print("  No results!")
        return pd.DataFrame()

    result_df = pd.DataFrame(all_results)
    result_df["date"] = pd.to_datetime(result_df["date"])
    print(f"  {len(result_df)} records, {result_df['date'].nunique()} dates")

    agg = result_df.groupby("date")[names].mean()
    agg.index = pd.MultiIndex.from_arrays([agg.index, agg.index], names=["ann_date", "biz_date"])

    suffix = "zx1" if system == "zx" else "sw1"
    out_name = f"derived_cn_fund_hf_position_{suffix}_v3_agg"
    out_path = MATRIX_DIR / f"{out_name}.parquet"
    agg.to_parquet(out_path)

    nz = (agg.droplevel("ann_date") > 0.001).sum(axis=1)
    total_w = agg.droplevel("ann_date").sum(axis=1)
    print(f"  → {out_path} ({agg.shape})")
    print(f"  Non-zero: mean={nz.mean():.1f}, Total weight: mean={total_w.mean():.3f}")
    return agg


def main() -> None:
    print("=" * 60)
    print("Constrained Lasso v3: scipy SLSQP + fund type bounds")
    print("=" * 60)

    print("Loading fund types...")
    fund_types = _load_fund_types()
    print(f"  {len(fund_types)} active equity funds")

    print("Loading fund returns...")
    nav = _load_fund_returns()
    nav = nav[nav["fundcode"].isin(fund_types)]
    print(f"  {len(nav)} rows")

    for system in ["zx", "sw"]:
        run_system(system, fund_types, nav)

    print("\nDone.")


if __name__ == "__main__":
    main()
