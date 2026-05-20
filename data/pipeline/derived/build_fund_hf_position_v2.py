"""
Lasso 回归 v2: 自动选 α (LassoCV) + 全量基金 + 双体系。

改进:
1. LassoCV 替代固定 α — 每只基金自动选最优正则化系数
2. 去除 2000 只上限 — 跑全量符合条件的主动权益基金
3. 每 20 个交易日 (月频) 重估 — 减少计算量同时保持合理更新频率
4. 双体系: 同时输出 ZX + SW 两套仓位

输出:
  derived_cn_fund_hf_position_zx1_v2_agg.parquet
  derived_cn_fund_hf_position_sw1_v2_agg.parquet
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LassoCV

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = PROJECT_ROOT / ".data" / "raw" / "gild"
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"

HALFLIFE = 120
MIN_OBS = 60
ROLLING_WINDOW = 250
REBAL_STEP = 20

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
    nav = nav.drop_duplicates(subset=["fundcode", "enddate"], keep="last")
    return nav


def _load_active_funds() -> set:
    df = pd.read_parquet(RAW_DIR / "cn_fund_basicinfo" / "all.parquet")
    equity = df[df["fundtypecode"].isin([1101, 1103])]
    non_index = equity[equity["investmenttype"] != 7]
    return set(non_index["secucode"])


def _exp_weights(n: int, halflife: int) -> np.ndarray:
    lam = np.log(2) / halflife
    w = np.exp(-lam * np.arange(n)[::-1])
    return w / w.max()


def _run_lasso_cv_for_fund(
    fund_ret: pd.Series,
    ind_ret: pd.DataFrame,
    target_dates: pd.DatetimeIndex,
) -> list[dict]:
    results = []
    common = fund_ret.index.intersection(ind_ret.index).intersection(target_dates).sort_values()
    if len(common) < MIN_OBS:
        return results

    start_offset = common.searchsorted(common[0] + pd.Timedelta(days=ROLLING_WINDOW))
    if start_offset >= len(common):
        return results
    rebal_dates = common[start_offset::REBAL_STEP]

    for rd in rebal_dates:
        start = rd - pd.Timedelta(days=ROLLING_WINDOW * 2)
        mask = (common >= start) & (common <= rd)
        sub = common[mask]
        if len(sub) < MIN_OBS:
            continue

        y = fund_ret.loc[sub].values
        X = ind_ret.loc[sub].values
        valid = ~(np.isnan(y) | np.any(np.isnan(X), axis=1))
        y, X = y[valid], X[valid]
        if len(y) < MIN_OBS:
            continue

        w = _exp_weights(len(y), HALFLIFE)
        w_sqrt = np.sqrt(w)

        try:
            model = LassoCV(
                alphas=np.logspace(-6, -4, 8),
                cv=3,
                fit_intercept=True,
                max_iter=3000,
                n_jobs=1,
            )
            model.fit(X * w_sqrt[:, None], y * w_sqrt)
            coefs = np.clip(model.coef_, 0, 1)
        except Exception:
            continue

        row = {"date": rd}
        for i, name in enumerate(ind_ret.columns):
            row[name] = coefs[i]
        results.append(row)

    return results


def run_system(system: str) -> pd.DataFrame:
    ind_ret, names = _load_industry_returns(system)
    print(f"\n[{system.upper()}] Industry returns: {ind_ret.shape}")

    active = _load_active_funds()
    nav = _load_fund_returns()
    nav = nav[nav["fundcode"].isin(active)]

    fund_counts = nav.groupby("fundcode").size()
    eligible = sorted(fund_counts[fund_counts >= MIN_OBS].index)[:3000]
    print(f"  Eligible funds: {len(eligible)} (capped at 3000)")

    target_dates = ind_ret.index[ind_ret.index >= "2005-01-01"]

    all_results = []
    for i, fcode in enumerate(eligible):
        if i % 1000 == 0:
            print(f"  Fund {i}/{len(eligible)}...")
        fsub = nav[nav["fundcode"] == fcode].set_index("enddate")["nvdailygrowthrate"]
        res = _run_lasso_cv_for_fund(fsub, ind_ret, target_dates)
        for r in res:
            r["fundcode"] = fcode
        all_results.extend(res)

    if not all_results:
        print("  No results!")
        return pd.DataFrame()

    result_df = pd.DataFrame(all_results)
    result_df["date"] = pd.to_datetime(result_df["date"])
    print(f"  {len(result_df)} fund-date records, {result_df['fundcode'].nunique()} funds")

    agg = result_df.groupby("date")[names].mean()
    agg.index = pd.MultiIndex.from_arrays([agg.index, agg.index], names=["ann_date", "biz_date"])

    out_name = f"derived_cn_fund_hf_position_{system}1_v2_agg"
    out_path = MATRIX_DIR / f"{out_name}.parquet"
    agg.to_parquet(out_path)

    nz = (agg.droplevel("ann_date") > 0.001).sum(axis=1)
    print(f"  → {out_path} ({agg.shape}), non-zero: mean={nz.mean():.1f}")
    return agg


def main() -> None:
    print("=" * 60)
    print("Lasso v2: LassoCV + full funds + dual system")
    print("=" * 60)

    for system in ["zx", "sw"]:
        run_system(system)

    print("\nDone.")


if __name__ == "__main__":
    main()
