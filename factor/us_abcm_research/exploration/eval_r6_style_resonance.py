#!/usr/bin/env python3
"""us_abcm r6 —— 「市值暴露」到底是押大盘, 还是与其他风险共振?

## 两个竞争假说 (用户 2026-09-08 提出后者)

- **H1 押大盘**: 变体 A 的因子就是稳定地偏向大市值, 2020 大盘涨所以赢、2019 小盘占优所以输。
- **H2 共振**: 模型学的是**别的风险**, 只是那个风险在 2020 与市值的截面相关性升高了,
  于是"看起来"像市值暴露; 2019 年 A 并没有暴露过高的市值特征。

两者的预测不同, 可用三个判据区分:

| 判据 | H1 押大盘 | H2 共振 |
|---|---|---|
| ① A 的 score-size 相关, 2019 vs 2020 | **两年都高** | **2019 低、2020 高**(时变) |
| ② size 与其他风格的截面相关, 2019 vs 2020 | 无明显变化 | **2020 某风格与 size 相关显著上升** |
| ③ 控制其他 7 风格后, score 与 size 的**偏**相关 | **仍然高** | **大幅下降**(暴露是借来的) |

判据③ 是决定性的: 偏相关剔除了"通过其他风格间接沾上 size"的部分。

风格口径沿用 factor_r1.build_style_channels 的 8 通道 (mom/rev/vol/beta/ivol/size/liq/turn),
与 r5 输入端、A9 风格剥净完全同源, 保证可比。

用法: python eval_r6_style_resonance.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_r6_diag2019 as EV  # noqa: E402
import factor_r1 as FM        # noqa: E402  风格通道定义, 与 A9 剥净同源

ORDER = ["r3", "A", "B", "C", "D", "E"]
DESC = {"r3": "r3 基线", "A": "A 市值残差", "B": "B 事前Sharpe",
        "C": "C 事前波动率残差", "D": "D 未来Sharpe", "E": "E 未来波动率残差"}
DOMS = ["宽域(全可建模池)", "S&P500", "NDX100"]
SIZE_I = FM.STYLE_FIELDS.index("size")


def cs_corr(a: np.ndarray, b: np.ndarray, dom: np.ndarray) -> float:
    """逐日截面 Spearman 后对时间取均值。"""
    T = a.shape[0]
    out = np.full(T, np.nan)
    for t in range(T):
        m = dom[t] & np.isfinite(a[t]) & np.isfinite(b[t])
        if int(m.sum()) < 30:
            continue
        x = pd.Series(a[t][m]).rank().to_numpy()
        y = pd.Series(b[t][m]).rank().to_numpy()
        sx, sy = x.std(), y.std()
        if sx > 0 and sy > 0:
            out[t] = float(((x - x.mean()) * (y - y.mean())).mean() / (sx * sy))
    return float(np.nanmean(out))


def _resid(y: np.ndarray, X: np.ndarray) -> np.ndarray:
    """y 对 X(不含截距) 回归取残差; 输入已按同一 mask 取过子集。"""
    A = np.column_stack([np.ones(len(y)), X])
    try:
        beta, *_ = np.linalg.lstsq(A, y, rcond=None)
        return y - A @ beta
    except np.linalg.LinAlgError:
        return np.full_like(y, np.nan)


def partial_corr_vs_size(score: np.ndarray, st: np.ndarray, dom: np.ndarray) -> float:
    """控制其余 7 个风格后, score 与 size 的偏相关 (逐日截面, 再对时间平均)。"""
    others = [i for i in range(st.shape[2]) if i != SIZE_I]
    T = score.shape[0]
    out = np.full(T, np.nan)
    for t in range(T):
        m = dom[t] & np.isfinite(score[t]) & np.isfinite(st[t, :, SIZE_I])
        m &= np.isfinite(st[t][:, others]).all(axis=1)
        n = int(m.sum())
        if n < 50:
            continue
        X = st[t][m][:, others]
        ry = _resid(score[t][m], X)
        rs = _resid(st[t, :, SIZE_I][m], X)
        if not (np.isfinite(ry).all() and np.isfinite(rs).all()):
            continue
        a = pd.Series(ry).rank().to_numpy()
        b = pd.Series(rs).rank().to_numpy()
        sa, sb = a.std(), b.std()
        if sa > 0 and sb > 0:
            out[t] = float(((a - a.mean()) * (b - b.mean())).mean() / (sa * sb))
    return float(np.nanmean(out))


def build_styles(dates, cols, dom):
    from quant_core.matrix import MatrixAdapter
    ad = MatrixAdapter()

    def w(n):
        return ad.get_matrix(n).reindex(index=dates, columns=cols).to_numpy(dtype="float64")

    cn = w(EV.MX_CLOSE)
    ca = cn * w(EV.MX_ADJ)
    st, _ = FM.build_style_channels(
        ca, cn, w("gild_us_eq_stock_1d_volume"), w("gild_us_eq_stock_1d_market_cap"),
        w("gild_us_eq_stock_1d_adv252"), dom, log=None)
    return st


def main() -> int:
    rows_x, rows_s = [], []
    for year in (2019, 2020):
        EV._log(f"\n{'='*70}\n=== {year} ===")
        ch = EV.YEAR_CHANNEL[year]
        sc = {}
        for v in EV.VARIANTS:
            try:
                sc[v] = EV.load_scores("r6", f"us_abcm_weekly_r6_label_{v}",
                                       stage=ch["r6_stage"], years=(year,))
            except FileNotFoundError:
                pass
        sc["r3"] = EV.load_scores("r3", "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri",
                                  stage=ch["r3_stage"], years=(year,))
        ref = sc["A"]
        for k in list(sc):
            sc[k] = sc[k].reindex(index=ref.index, columns=ref.columns)
        panel = EV.load_panel(ref.index, list(ref.columns))
        dates, cols = ref.index, list(ref.columns)

        for dom_name in DOMS:
            dom = panel["doms"][dom_name]
            st = build_styles(dates, cols, dom)

            # 判据② size 与其他风格的截面相关
            for i, f in enumerate(FM.STYLE_FIELDS):
                if i == SIZE_I:
                    continue
                r = cs_corr(st[:, :, SIZE_I], st[:, :, i], dom)
                rows_s.append({"年": year, "域": dom_name, "风格": f,
                               "与size相关": round(r, 4)})

            # 判据①③ 各变体
            for v in ORDER:
                if v not in sc:
                    continue
                s = sc[v].to_numpy("float64")
                raw = cs_corr(s, st[:, :, SIZE_I], dom)
                par = partial_corr_vs_size(s, st, dom)
                rows_x.append({"年": year, "域": dom_name, "变体": DESC[v],
                               "score与size相关": round(raw, 4),
                               "控制其他7风格后的偏相关": round(par, 4),
                               "偏相关保留比": round(par / raw, 3) if abs(raw) > 1e-6 else None})
                EV._log(f"  {dom_name:16s} {DESC[v]:14s} size相关 {raw:+.4f} → 偏相关 {par:+.4f}")

    out = EV.RESEARCH / "rounds" / "r6" / "eval"
    out.mkdir(parents=True, exist_ok=True)
    tx, tsz = pd.DataFrame(rows_x), pd.DataFrame(rows_s)
    (out / "size_exposure_by_year.json").write_text(
        json.dumps(tx.to_dict("records"), ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "style_corr_with_size.json").write_text(
        json.dumps(tsz.to_dict("records"), ensure_ascii=False, indent=2), encoding="utf-8")

    EV._log("\n【判据①③ score 的 size 暴露与偏相关】")
    piv = tx.pivot_table(index=["域", "变体"], columns="年",
                         values=["score与size相关", "控制其他7风格后的偏相关"])
    EV._log(piv.to_string())
    EV._log("\n【判据② size 与其他风格的截面相关 (2019 vs 2020)】")
    p2 = tsz.pivot_table(index=["域", "风格"], columns="年", values="与size相关")
    p2["变化"] = (p2[2020] - p2[2019]).round(4)
    EV._log(p2.to_string())
    EV._log(f"\n产物: {out}/size_exposure_by_year.json · style_corr_with_size.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
