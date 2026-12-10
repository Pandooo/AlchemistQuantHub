#!/usr/bin/env python3
"""状态触发 + 固定持有期 的事件驱动策略 (用户 2026-09-07)。

【中文对照】个股均分=某股当天96个alpha头打分均值; 全域均分=域内所有股票均分的平均;
            截面离散度=域内"个股均分"的标准差; 环比=全域均分的60日差分。

【为什么是这个结构】三次实验证明: 状态变量本身有信息 (离散度控制波动率后 t=−4.00;
环比最高档中性化 IC +0.0476 vs 全样本 +0.0094), 但把状态变量**乘/除进因子**全部无效 ——
乘除当日标量不改变当天排序, 只改变时间平滑权重, 且被极小值绑架。
故改为**用状态决定何时持有 alpha 组合**: 触发日起持有 H 个交易日, 非触发期**持基准**
(此前测过非触发期空仓 = 相对 −15.6%, 因错过市场上涨, 故必须持基准而非现金)。

触发候选: 截面离散度低 / 环比高 / 两者交集; 阈值 10%,20%,30%; 持有期 H ∈ {20,40,60}。
口径: 月末调仓 T+1 建仓, 单边千 1.5, S&P500 PIT 域, 基准 ^SP500TR。
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, COST          # noqa: E402

ROOT = HERE.parent / "rounds/r4/stage2_timing"


def mdd(n): return float((n / n.cummax() - 1).min() * 100)
def ann(n):
    y = (n.index[-1] - n.index[0]).days / 365.25
    return float((n.iloc[-1] ** (1 / y) - 1) * 100)


def main() -> int:
    ev = SP500Evaluator(ROOT / "r3_weekly"); T = ev.T
    mw = json.loads((ROOT / "r3_weekly/meta.json").read_text())
    md = json.loads((ROOT / "r3_daily/meta.json").read_text())
    aw = np.array(["_a" in n for n in mw["names"]]); ad = np.array(["_a" in n for n in md["names"]])
    X = np.concatenate([np.load(ROOT / "r3_daily/expo.npy")[:, :, ad],
                        np.load(ROOT / "r3_weekly/expo.npy")[:, :, aw]], axis=2)
    per = np.where(ev.elig, np.nanmean(np.where(np.isfinite(X), X, np.nan), axis=2), np.nan)
    del X
    mean_all = np.nanmean(per, axis=1)
    disp = np.array([np.nanstd(per[t][ev.elig[t]]) if ev.elig[t].sum() > 50 else np.nan for t in range(T)])
    chg = np.full(T, np.nan); chg[60:] = mean_all[60:] - mean_all[:-60]

    # 选股分数: 用 40 日平滑的个股均分 (半衰期与持有期匹配, 不用会被极值绑架的乘除构造)
    score = pd.DataFrame(per).rolling(40, min_periods=13).mean().to_numpy()
    score[~ev.elig] = np.nan
    base_nav = ev.run_phase(score, "me", 20)["nav"]          # 常态 alpha 组合 (始终持有)
    axis = base_nav.index
    bm = ev.bench.reindex(axis, method="ffill"); bm = bm / bm.iloc[0]
    r_alpha = base_nav.pct_change().fillna(0.0).to_numpy()
    r_bm = bm.pct_change().fillna(0.0).to_numpy()
    pos = ev.dates.get_indexer(axis)

    def expq(v, q): return pd.Series(v, index=ev.dates).expanding(252).quantile(q).to_numpy()

    def make_active(trig_days: np.ndarray, hold: int) -> np.ndarray:
        """触发日起持有 hold 个交易日 (重叠触发自动续期)。返回 axis 上的 bool。"""
        act = np.zeros(T, bool)
        for t in np.flatnonzero(trig_days):
            act[t:min(t + hold, T)] = True
        return act[pos]

    def simulate(active: np.ndarray) -> pd.Series:
        """active 日持 alpha 组合, 否则持基准; 每次切换扣一次全额换手费 (双边)。"""
        r = np.where(active, r_alpha, r_bm)
        switch = np.r_[False, active[1:] != active[:-1]]
        r = r - switch * COST * 2.0
        return pd.Series(np.cumprod(1.0 + r), index=axis)

    print(f"常态 alpha 组合 (始终持有 Top20): 年化 {ann(base_nav):+.2f}% · MDD {mdd(base_nav):+.2f}% · "
          f"相对 {ann(base_nav)-ann(bm):+.2f}%")
    print(f"基准 ^SP500TR: 年化 {ann(bm):+.2f}%\n")

    TRIG = {}
    for q in (0.10, 0.20, 0.30):
        TRIG[f"离散度最低{q:.0%}"] = np.isfinite(disp) & (disp <= expq(disp, q))
        TRIG[f"环比最高{q:.0%}"] = np.isfinite(chg) & (chg >= expq(chg, 1 - q))
    TRIG["交集 离散度低20%∧环比高20%"] = (np.isfinite(disp) & (disp <= expq(disp, 0.20))) & \
                                    (np.isfinite(chg) & (chg >= expq(chg, 0.80)))
    TRIG["并集 离散度低20%∨环比高20%"] = (np.isfinite(disp) & (disp <= expq(disp, 0.20))) | \
                                    (np.isfinite(chg) & (chg >= expq(chg, 0.80)))

    rows = []
    print(f"{'触发条件':<26s}{'持有H':>6s}{'在场%':>7s}{'切换次':>7s}{'年化%':>8s}{'MDD%':>8s}"
          f"{'相对年化%':>10s}{'相对MDD%':>10s}")
    for tname, trig in TRIG.items():
        for hold in (20, 40, 60):
            act = make_active(trig, hold)
            nav = simulate(act)
            sw = int((np.r_[False, act[1:] != act[:-1]]).sum())
            r = {"触发": tname, "持有H": hold, "在场%": float(act.mean() * 100), "切换次": sw,
                 "年化%": ann(nav), "MDD%": mdd(nav),
                 "相对年化%": ann(nav) - ann(bm), "相对MDD%": mdd(nav / bm)}
            rows.append(r)
            print(f"{tname if hold == 20 else '':<26s}{hold:>6d}{r['在场%']:>7.1f}{sw:>7d}"
                  f"{r['年化%']:>+8.2f}{r['MDD%']:>+8.2f}{r['相对年化%']:>+10.2f}{r['相对MDD%']:>+10.2f}")
        print()
    tab = pd.DataFrame(rows); tab.to_parquet(ROOT / "event_driven.parquet")
    print("== 最优 5 个 (按相对年化) ==")
    print(tab.nlargest(5, "相对年化%").round(3).to_string(index=False))
    print(f"\n对照: 常态始终持有 = 相对 {ann(base_nav)-ann(bm):+.2f}% · 相对MDD {mdd(base_nav/bm):+.2f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
