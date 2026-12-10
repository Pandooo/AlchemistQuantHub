#!/usr/bin/env python3
"""us_abcm r6 —— A/C/E 多年合并评价 (对 r3 同 seed 配对)。

## 为什么现在才做

此前只有单年结果, 而实测五变体的跨年排名 Spearman ρ≈0 (2019 vs 2020, 三个域)
—— 单年无法区分变体。本脚本做**多年合并**, 这是 SPEC 口径下真正的判据。

## ★ 修正: 风格通道的历史窗口

`factor_r1.build_style_channels` 的 mom 是 **12-1 动量 P[t-21]/P[t-252]-1**, 需要 252 个交易日历史;
beta/vol/ivol/liq 亦为 rolling。此前按年调用只喂 252 天价格, 导致 **mom 全年零方差 (退化为 0)**,
"剥离四风格"实际只剥了三个。本脚本统一在**向前扩展 300 个交易日**的价格轴上算风格,
再截取目标区间 —— 与 A9 口径一致且 mom 真实可用。

用法:
    python eval_r6_multiyear.py                 # 共同区间 (各变体都覆盖的年份)
    python eval_r6_multiyear.py --years 2020-2023
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_r6_diag2019 as EV  # noqa: E402
import factor_r1 as FM         # noqa: E402

R3_VAR = "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
LIVE = ("A", "C", "E")          # 仍在训练的三个变体 (B/D 已于 2026-09-08 停训)
DESC = {"r3": "r3 基线", "A": "A 市值残差", "C": "C 事前波动率残差", "E": "E 未来波动率残差"}
DOMS = ["宽域(全可建模池)", "S&P500", "NDX100"]
STYLE_LOOKBACK = 300            # > mom 所需的 252


def available_years(variant: str, round_name: str, stage: str) -> set[int]:
    root = EV.RESEARCH / "rounds" / round_name / "results" / stage / variant
    if not root.is_dir():
        return set()
    return {int(d.name) for d in root.iterdir()
            if d.name.isdigit() and (d / f"seed_{EV.SEED}_score.parquet").is_file()}


def build_styles_ext(dates: pd.DatetimeIndex, cols: list[str], dom: np.ndarray) -> np.ndarray:
    """在向前扩展 STYLE_LOOKBACK 个交易日的轴上算风格, 再截回 dates。

    扩展段的 domain 用 finite(close) 近似 —— 它只参与截面 rank 的取值范围,
    而我们只取目标区间的输出, 故不影响结论。
    """
    from quant_core.matrix import MatrixAdapter
    ad = MatrixAdapter()
    full = ad.get_matrix(EV.MX_CLOSE)
    idx = full.index
    if isinstance(idx, pd.MultiIndex):
        idx = idx.get_level_values("biz_date")
    idx = pd.DatetimeIndex(idx).normalize().drop_duplicates().sort_values()
    arr = idx.to_numpy()
    lo = max(0, int(np.searchsorted(arr, dates[0].to_datetime64())) - STYLE_LOOKBACK)
    hi = int(np.searchsorted(arr, dates[-1].to_datetime64(), side="right"))
    ext = idx[lo:hi]

    def w(n):
        return ad.get_matrix(n).reindex(index=ext, columns=cols).to_numpy(dtype="float64")

    cn = w(EV.MX_CLOSE)
    ca = cn * w(EV.MX_ADJ)
    dom_ext = np.isfinite(ca) & (ca > 0)
    take = pd.Index(ext).get_indexer(dates)
    ok = take >= 0
    dom_ext[take[ok]] = dom[ok]                       # 目标区间用真实域
    st, _ = FM.build_style_channels(
        ca, cn, w("gild_us_eq_stock_1d_volume"), w("gild_us_eq_stock_1d_market_cap"),
        w("gild_us_eq_stock_1d_adv252"), dom_ext, log=None)
    out = np.full((len(dates), len(cols), st.shape[2]), np.nan, dtype="float32")
    out[ok] = st[take[ok]]
    return out


def style_residual_ext(score: pd.DataFrame, st: np.ndarray, dom: np.ndarray) -> pd.DataFrame:
    """逐日截面对 vol/beta/size/mom 回归取残差 (A9 口径, 但 mom 真实可用)。"""
    keep = [FM.STYLE_FIELDS.index(k) for k in ("vol", "beta", "size", "mom")]
    X_all = st[:, :, keep]
    s = score.to_numpy(dtype="float64")
    out = np.full_like(s, np.nan)
    for t in range(s.shape[0]):
        m = dom[t] & np.isfinite(s[t]) & np.isfinite(X_all[t]).all(axis=1)
        n = int(m.sum())
        if n < 50:
            continue
        y = s[t][m]
        X = np.column_stack([np.ones(n), X_all[t][m]])
        try:
            beta, *_ = np.linalg.lstsq(X, y, rcond=None)
            out[t][m] = y - X @ beta
        except np.linalg.LinAlgError:
            continue
    return pd.DataFrame(out, index=score.index, columns=score.columns)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", default=None, help="如 2020-2023; 默认取各变体共同覆盖年份")
    ap.add_argument("--with-style", action="store_true",
                    help="额外算风格剥净 (慢; 默认关, 主判据是原始 IC 与多头收益)")
    a = ap.parse_args()

    avail = {v: available_years(f"us_abcm_weekly_r6_label_{v}", "r6", "stage1_serving") for v in LIVE}
    avail["r3"] = available_years(R3_VAR, "r3", "stage1_serving")
    for v, ys in avail.items():
        EV._log(f"  {v}: 已出分年份 {sorted(ys)}")
    if a.years:
        lo, hi = (int(x) for x in a.years.split("-"))
        years = tuple(range(lo, hi + 1))
    else:
        common = set.intersection(*(avail[v] for v in (*LIVE, "r3")))
        years = tuple(sorted(y for y in common if y >= 2020))
    if not years:
        raise SystemExit("无共同年份")
    EV._log(f"★ 评价区间: {years[0]}-{years[-1]} ({len(years)} 年)")

    sc = {v: EV.load_scores("r6", f"us_abcm_weekly_r6_label_{v}",
                            stage="stage1_serving", years=years) for v in LIVE}
    sc["r3"] = EV.load_scores("r3", R3_VAR, stage="stage1_serving", years=years)
    ref = sc["A"]
    for k in list(sc):
        sc[k] = sc[k].reindex(index=ref.index, columns=ref.columns)
    panel = EV.load_panel(ref.index, list(ref.columns))

    rows, rows_y, rows_pair = [], [], []
    for dom_name in DOMS:
        dom = panel["doms"][dom_name]
        st = None
        if a.with_style:
            st = build_styles_ext(ref.index, list(ref.columns), dom)
            momv = st[:, :, FM.STYLE_FIELDS.index("mom")]
            nz = np.array([momv[t][dom[t]].std() for t in range(len(ref.index))])
            EV._log(f"  [{dom_name}] mom 零方差天数 {(nz <= 0).sum()}/{len(nz)} (应接近 0)")

        for v in ("r3", *LIVE):
            m = EV.six_pack(sc[v], panel, dom_name)["metrics"]
            row = {"域": dom_name, "变体": DESC[v], "IC均值": m["IC均值"],
                   "IC胜率": m["IC胜率"], "IC有效日": m["IC有效日"],
                   "10组多头_相对年化%": m["10组多头_相对年化%"],
                   "20组多头_相对年化%": m["20组多头_相对年化%"],
                   "20组多头_绝对年化%": m["20组多头_绝对年化%"],
                   "20组多头_相对回撤%": m["20组多头_相对回撤%"]}
            extra = ""
            if st is not None:
                r = EV.six_pack(style_residual_ext(sc[v], st, dom), panel, dom_name)["metrics"]
                row["剥净IC"] = r["IC均值"]
                row["剥净20组多头相对%"] = r["20组多头_相对年化%"]
                extra = f" (剥净 {r['IC均值']:+.4f} / {r['20组多头_相对年化%']:+.2f}%)"
            rows.append(row)
            EV._log(f"  {dom_name:16s} {DESC[v]:14s} IC {m['IC均值']:+.4f} 胜率 {m['IC胜率']:.3f}"
                    f" | 20组多头相对 {m['20组多头_相对年化%']:+7.2f}%{extra}")
            # 逐年分解 —— 判断多年结论是靠某一年撑起来的, 还是逐年稳定
            for y in years:
                ym = ref.index.year == y
                if int(ym.sum()) < 30:
                    continue
                # 切片复用主 panel —— 逐年重新 load_panel 会重复读 5 张 matrix
                # (4 变体 x 4 年 x 3 域 = 48 次), 是纯浪费。
                sub = {"close": panel["close"][ym],
                       "doms": {k: vv[ym] for k, vv in panel["doms"].items()},
                       "bench": panel["bench"], "_dates": ref.index[ym]}
                my = EV.six_pack(sc[v].loc[ym], sub, dom_name)["metrics"]
                rows_y.append({"域": dom_name, "变体": DESC[v], "年": y,
                               "IC均值": my["IC均值"], "IC胜率": my["IC胜率"],
                               "20组多头_相对年化%": my["20组多头_相对年化%"]})
            if v != "r3":
                rows_pair.append({**EV.a7_pair(sc[v], sc["r3"], panel, dom_name), "变体": DESC[v]})

    tab = pd.DataFrame(rows)
    pair = pd.DataFrame(rows_pair)[["变体", "域", "r5_IC", "r4_IC", "IC差均值",
                                    "block_bootstrap_95CI", "配对日数", "判定"]]
    pair = pair.rename(columns={"r5_IC": "变体IC", "r4_IC": "r3基线IC"})
    out = EV.RESEARCH / "rounds" / "r6" / "eval"
    out.mkdir(parents=True, exist_ok=True)
    tag = f"{years[0]}_{years[-1]}"
    (out / f"multiyear_{tag}.json").write_text(
        json.dumps(tab.to_dict("records"), ensure_ascii=False, indent=2), encoding="utf-8")
    (out / f"multiyear_paired_{tag}.json").write_text(
        json.dumps(pair.to_dict("records"), ensure_ascii=False, indent=2), encoding="utf-8")
    EV._log("\n【多年合并六件套 + 风格剥净】\n" + tab.to_string(index=False))
    ty = pd.DataFrame(rows_y)
    (out / f"multiyear_byyear_{tag}.json").write_text(
        json.dumps(ty.to_dict("records"), ensure_ascii=False, indent=2), encoding="utf-8")
    EV._log("\n【对 r3 的 IC 配对检验】\n" + pair.to_string(index=False))
    EV._log("\n【逐年分解: IC】\n" +
            ty.pivot_table(index=["域", "变体"], columns="年", values="IC均值").to_string())
    EV._log("\n【逐年分解: 20组多头相对年化%】\n" +
            ty.pivot_table(index=["域", "变体"], columns="年",
                           values="20组多头_相对年化%").to_string())
    EV._log(f"\n产物: {out}/multiyear_{tag}.json · multiyear_paired_{tag}.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
