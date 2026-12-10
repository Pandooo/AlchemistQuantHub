"""short_leg_overlay.py — 两仪四象空头腿研究叠加 (SPEC.4.5)

★ 研究用临时脚本, 不入回测引擎 / 不入库 (引擎不支持期货 instrument)。

标准版 (走引擎) 只做"多/平": LYSX>0 满仓 ETF, ≤0 清仓持现金。
本脚本解析法构建"完整多空"研究 NAV: LYSX>0 做多对应宽基 ETF, ≤0 做空对应股指期货
连续合约 (IF/IC/IM, prev_close_spread), 与买入持有 + 长/平标准版对比, 验证空头腿价值。

时点 (与引擎 P13 一致): 第 t 日持仓由 handle_bar(t-1) 用信号 LYSX[t-2] 决定 (T0=t-2 出信号
→ t-1 收盘建仓 → 第 t 日收益) → held_long[t] = LYSX[t-2] > 0。脚本用 shift 实现并与
rqalpha 长/平 NAV 交叉校验 (确认 lag)。
费率: 多/平切换单边千1.5; 多空切换 (平多+开空) round-trip 千3。中证1000 空头仅 IM 上市
(2022-07) 后有效, 之前 ≤0 退化为持现金 (无法做空)。

用法: .venv/bin/python3 strategy/panyue/timing/liangyi_sixiang_cta/exploration/short_leg_overlay.py
输出: exploration/overlay_results/{TAG}_combined_nav.csv + 控制台对比表
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from quant_core.data.matrix import MatrixAdapter  # noqa: E402
from strategy import compute_lysx_series  # noqa: E402

ETF_CLOSE = "ricequant_cn_etf_quote_1d_close"
ETF_VOL = "ricequant_cn_etf_quote_1d_volume"
FUT_CLOSE = "ricequant_cn_fut_index_continuous_1d_close"
START, END = "2015-01-01", "2025-12-31"
N1, N2 = 12, 20
SINGLE = 0.0015          # 单边费率 (P13)
TD = 252
LEGS = {  # tag: (etf_obid, futures_underlying)
    "HS300": ("510300.XSHG", "IF"),
    "CSI500": ("510500.XSHG", "IC"),
    "CSI1000": ("512100.XSHG", "IM"),
}
OUT = Path(__file__).resolve().parent / "overlay_results"
OUT.mkdir(exist_ok=True)


def metrics(r: pd.Series) -> dict:
    r = r.dropna()
    if len(r) < 20:
        return {"ann": np.nan, "sharpe": np.nan, "mdd": np.nan, "calmar": np.nan}
    nav = (1 + r).cumprod()
    ann = nav.iloc[-1] ** (TD / len(r)) - 1
    vol = r.std() * np.sqrt(TD)
    sh = (r.mean() * TD) / vol if vol > 1e-12 else np.nan
    mdd = (nav / nav.cummax() - 1).min()
    return {"ann": ann, "sharpe": sh, "mdd": mdd, "calmar": ann / abs(mdd) if mdd < -1e-9 else np.nan}


def fmt(m: dict) -> str:
    return f"ann={m['ann']:+.1%} sharpe={m['sharpe']:+.2f} mdd={m['mdd']:.1%} calmar={m['calmar']:+.2f}"


def main() -> None:
    ma = MatrixAdapter(str(ROOT / ".data/matrix"))
    etf_c = ma.load_panel(ETF_CLOSE)
    etf_v = ma.load_panel(ETF_VOL)
    fut_c = ma.get_matrix(FUT_CLOSE)
    # 期货 matrix 是双 index, 取 biz_date 层
    if isinstance(fut_c.index, pd.MultiIndex):
        fut_c = fut_c.copy()
        fut_c.index = fut_c.index.get_level_values(-1)

    summary_rows = []
    for tag, (obid, fsym) in LEGS.items():
        c = etf_c[obid].dropna()
        v = etf_v[obid].reindex(c.index)
        lysx = compute_lysx_series(c.to_numpy(), v.to_numpy(), N1, N2)
        lysx.index = c.index

        # 回测窗口
        mask = (c.index >= START) & (c.index <= END)
        dates = c.index[mask]
        r_etf = c.pct_change().reindex(dates)
        fut = fut_c[fsym].reindex(dates) if fsym in fut_c.columns else pd.Series(np.nan, index=dates)
        r_fut = fut.pct_change()

        # 持仓 (T+1 timing): held_long[t] = LYSX[t-2] > 0
        held_long = (lysx.shift(2) > 0).reindex(dates).fillna(False)
        short_avail = r_fut.notna() & (fut.shift(1).reindex(dates).notna())

        # ── 多/平 (标准版口径, 解析复算, 用于与 rqalpha 交叉校验) ──
        r_lf = pd.Series(0.0, index=dates)
        r_lf[held_long] = r_etf[held_long]
        sw_lf = held_long.astype(int).diff().abs().fillna(0) > 0   # 进出场
        r_lf[sw_lf] -= SINGLE

        # ── 完整多空 (研究叠加): >0 多ETF / ≤0 空期货 (无期货则持现金) ──
        r_cb = pd.Series(0.0, index=dates)
        r_cb[held_long] = r_etf[held_long]
        short_days = (~held_long) & short_avail
        r_cb[short_days] = -r_fut[short_days]                       # 做空期货
        # 状态: +1 多 / -1 空 / 0 现金(无期货时的 ≤0)
        state = pd.Series(0, index=dates)
        state[held_long] = 1
        state[short_days] = -1
        sw_cb = state.diff().abs().fillna(0)                        # 切换幅度 (0/1/2)
        # 多↔空 = 2 (round-trip 双腿千3); 与现金间 = 1 (单边千1.5)
        r_cb -= sw_cb * SINGLE

        # ── 买入持有 ──
        r_bh = r_etf.copy()

        m_bh, m_lf, m_cb = metrics(r_bh), metrics(r_lf), metrics(r_cb)
        n_short = int(short_days.sum())
        n_cash = int(((~held_long) & ~short_avail).sum())
        print(f"\n=== {tag} ({obid} 多 / {fsym} 空) {dates.min().date()}~{dates.max().date()} "
              f"[{len(dates)}d, 多{int(held_long.sum())} 空{n_short} 现金{n_cash}] ===")
        print(f"  买入持有 : {fmt(m_bh)}")
        print(f"  多/平     : {fmt(m_lf)}   (rqalpha 标准版交叉校验)")
        print(f"  完整多空  : {fmt(m_cb)}   ★ 研究叠加")

        nav_df = pd.DataFrame({
            "buyhold": (1 + r_bh.fillna(0)).cumprod(),
            "long_flat": (1 + r_lf).cumprod(),
            "long_short": (1 + r_cb).cumprod(),
        }, index=dates)
        nav_df.to_csv(OUT / f"{tag}_combined_nav.csv")
        for label, m in [("buyhold", m_bh), ("long_flat", m_lf), ("long_short", m_cb)]:
            summary_rows.append({"tag": tag, "variant": label, **{k: round(v, 4) for k, v in m.items()},
                                 "short_days": n_short, "cash_days": n_cash})

    summ = pd.DataFrame(summary_rows)
    summ.to_csv(OUT / "_overlay_summary.csv", index=False)
    print("\n=== 汇总 (exploration/overlay_results/_overlay_summary.csv) ===")
    print(summ.to_string(index=False))


if __name__ == "__main__":
    main()
