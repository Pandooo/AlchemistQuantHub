#!/usr/bin/env python3
"""us_abcm r6 —— 「市值中性化是不是真的正贡献」的归因检验。

## 为什么要做

变体 A (标签对 log 市值取 OLS 残差) 在 2020 的 NDX100 域 IC +0.0987 (基线 −0.0058, 改进显著),
但 `eval_r6_size_exposure.py` 实测发现它的 **score 与 log(市值) 的截面相关从 r3 的 +0.18 升到 +0.55**
—— 因子变得更偏大市值了。而 2020 恰是大盘科技股暴涨年、2019 相反。

于是必须排除一个致命的替代解释: **A 的优势是不是只是"押注大盘"这个风格暴露, 而非真正的 alpha?**
若成立, 则"市值中性化是正贡献"这个前提不成立, 后续一切基于它的推理都要重来。

## 两个检验

① **市值风格自身的年度方向**: 把 log(市值) 直接当因子, 算它在各域各年的 IC 与多空收益。
   这给出"押大盘"在 2019/2020 分别值多少钱 —— 是解释变量。
② **风格剥净前后的对比**: 用 `style_residual` (逐日截面对 vol/beta/size/mom 四风格回归取残差)
   把各变体的风格暴露剥掉, 看 IC 还剩多少。**优势若在剥净后消失, 即证实是风格暴露。**

用法: python eval_r6_size_attribution.py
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

MX_MKTCAP = "gild_us_eq_stock_1d_market_cap"
ORDER = ["r3", "A", "B", "C", "D", "E"]
DESC = {"r3": "r3 基线", "A": "A 市值残差", "B": "B 事前Sharpe",
        "C": "C 事前波动率残差", "D": "D 未来Sharpe", "E": "E 未来波动率残差"}
DOMS = ["宽域(全可建模池)", "S&P500", "NDX100"]


def load_year(year: int) -> tuple[dict[str, pd.DataFrame], dict]:
    ch = EV.YEAR_CHANNEL[year]
    sc = {}
    for v in EV.VARIANTS:
        try:
            sc[v] = EV.load_scores("r6", f"us_abcm_weekly_r6_label_{v}",
                                   stage=ch["r6_stage"], years=(year,))
        except FileNotFoundError:
            pass
    try:
        sc["r3"] = EV.load_scores("r3", "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri",
                                  stage=ch["r3_stage"], years=(year,))
    except FileNotFoundError:
        pass
    ref = sc["A"]
    for k in list(sc):
        sc[k] = sc[k].reindex(index=ref.index, columns=ref.columns)
    return sc, EV.load_panel(ref.index, list(ref.columns))


def main() -> int:
    rows_style, rows_var = [], []
    for year in (2019, 2020):
        EV._log(f"\n{'='*66}\n=== {year} ===")
        sc, panel = load_year(year)
        dates, cols = sc["A"].index, list(sc["A"].columns)
        from quant_core.matrix import MatrixAdapter
        cap = MatrixAdapter().get_matrix(MX_MKTCAP).reindex(index=dates, columns=cols)
        capv = cap.to_numpy(dtype="float64")
        logcap = pd.DataFrame(
            np.where(np.isfinite(capv) & (capv > 0), np.log(np.maximum(capv, 1e-9)), np.nan),
            index=dates, columns=cols)

        # ── 检验① 市值风格自身值多少钱 ───────────────────────────────
        EV._log(f"--- ① log(市值) 直接当因子 (正 IC = 大盘占优) ---")
        for dom in DOMS:
            m = EV.six_pack(logcap, panel, dom)["metrics"]
            rows_style.append({"年": year, "域": dom, "IC均值": m["IC均值"],
                               "IC胜率": m["IC胜率"],
                               "10组多头_相对年化%": m["10组多头_相对年化%"],
                               "20组多头_相对年化%": m["20组多头_相对年化%"]})
            EV._log(f"  {dom:16s} IC {m['IC均值']:+.4f} 胜率 {m['IC胜率']:.3f} "
                    f"| 10组多头(=最大市值组)相对 {m['10组多头_相对年化%']:+.2f}%")

        # ── 检验② 剥净前后 ───────────────────────────────────────────
        EV._log(f"--- ② 各变体: 原始 IC vs 剥掉 vol/beta/size/mom 后 ---")
        for dom in DOMS:
            for v in ORDER:
                if v not in sc:
                    continue
                raw = EV.six_pack(sc[v], panel, dom)["metrics"]
                res = EV.six_pack(EV.style_residual(sc[v], panel, dom), panel, dom)["metrics"]
                keep = (res["IC均值"] / raw["IC均值"]) if abs(raw["IC均值"]) > 1e-6 else np.nan
                rows_var.append({
                    "年": year, "域": dom, "变体": DESC[v],
                    "原始IC": raw["IC均值"], "剥净IC": res["IC均值"],
                    "剥净后保留比": round(float(keep), 3) if np.isfinite(keep) else None,
                    "原始20组多头相对%": raw["20组多头_相对年化%"],
                    "剥净20组多头相对%": res["20组多头_相对年化%"],
                })
                EV._log(f"  {dom:16s} {DESC[v]:14s} IC {raw['IC均值']:+.4f} → {res['IC均值']:+.4f}"
                        f"  | 20组多头相对 {raw['20组多头_相对年化%']:+7.2f}% → {res['20组多头_相对年化%']:+7.2f}%")

    out = EV.RESEARCH / "rounds" / "r6" / "eval"
    out.mkdir(parents=True, exist_ok=True)
    ts, tv = pd.DataFrame(rows_style), pd.DataFrame(rows_var)
    (out / "size_style_by_year.json").write_text(
        json.dumps(ts.to_dict("records"), ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "style_stripped_ic.json").write_text(
        json.dumps(tv.to_dict("records"), ensure_ascii=False, indent=2), encoding="utf-8")
    EV._log("\n【市值风格自身】\n" + ts.to_string(index=False))
    EV._log(f"\n产物: {out}/size_style_by_year.json · style_stripped_ic.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
