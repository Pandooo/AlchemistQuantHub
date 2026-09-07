#!/usr/bin/env python3
"""假设检验: alpha 头的有效方向是否随市场状态变号? (用户 2026-09-07 提出)

线索: 分母 den<0 的 11 天做符号反转反而"有效" → 猜想「持续低 alpha 的股票在极端环境后有买入价值」。
若成立, 则 mu 对未来收益的 IC 应当**随市场状态变号**: 常态为正 (模型看好者涨), 极端期为负 (被看空者反弹)。

分状态口径 (逐日, 严格用 t 日可知信息):
  den      当日域内 alpha 截面均值 (即那 11 天的肇因本身)
  vix      ^VIX 水平
  dd       ^GSPC 距 250 日高点的回撤
  ret5     市场过去 5 日收益
每个状态变量按**扩张窗分位**切成 5 档 (无前视), 分档统计 mu 的 fwd20 RankIC。
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from scipy.stats import rankdata

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator                # noqa: E402
import index_domain_backtest as IDB                          # noqa: E402
from gild_vs_fmp_backtest import _wide                       # noqa: E402

ROOT = HERE.parent / "rounds/r4/stage2_timing"


def main() -> int:
    ev = SP500Evaluator(ROOT / "r3_weekly"); T = ev.T
    mw = json.loads((ROOT / "r3_weekly/meta.json").read_text())
    md = json.loads((ROOT / "r3_daily/meta.json").read_text())
    aw = np.array(["_a" in n for n in mw["names"]]); ad = np.array(["_a" in n for n in md["names"]])
    X = np.concatenate([np.load(ROOT / "r3_daily/expo.npy")[:, :, ad],
                        np.load(ROOT / "r3_weekly/expo.npy")[:, :, aw]], axis=2)
    mu = np.where(ev.elig, np.nanmean(np.where(np.isfinite(X), X, np.nan), axis=2), np.nan)
    del X
    den = np.nanmean(mu, axis=1)

    A = ev.close
    fwd = {}
    for k in (5, 20, 60):
        f = np.full_like(A, np.nan)
        with np.errstate(invalid="ignore", divide="ignore"):
            f[:T - k - 1] = A[k + 1:] / A[1:T - k] - 1.0
        f[~ev.elig] = np.nan
        fwd[k] = f

    b = _wide(IDB.BENCH_MATRIX).reindex(ev.dates, method="ffill")
    gspc = b["^GSPC"]
    STATE = {"den (域alpha均值)": den,
             "VIX": b["^VIX"].to_numpy(),
             "距250日高点回撤": (gspc / gspc.rolling(250, min_periods=60).max() - 1).to_numpy(),
             "市场过去5日收益": gspc.pct_change(5).to_numpy()}

    def ic_series(h):
        out = np.full(T, np.nan)
        f = fwd[h]
        for t in range(T):
            m = ev.elig[t] & np.isfinite(mu[t]) & np.isfinite(f[t])
            if m.sum() < 60: continue
            out[t] = np.corrcoef(rankdata(mu[t][m]), rankdata(f[t][m]))[0, 1]
        return out

    ICS = {h: ic_series(h) for h in (5, 20, 60)}
    print(f"[diag] 全样本 mu 的 IC: " + " · ".join(f"fwd{h} {np.nanmean(v):+.4f}" for h, v in ICS.items()))

    print("\n== mu 的 IC 按市场状态分档 (状态用扩张窗分位, 无前视; 每档约 20% 交易日) ==")
    rows = []
    for sname, sv in STATE.items():
        s = pd.Series(sv, index=ev.dates)
        q = pd.DataFrame({f"q{i}": s.expanding(252).quantile(x)
                          for i, x in enumerate([0.2, 0.4, 0.6, 0.8], 1)})
        bucket = np.full(T, -1)
        ok = np.isfinite(sv) & np.isfinite(q["q1"].to_numpy())
        for i, col in enumerate(["q1", "q2", "q3", "q4"]):
            bucket[ok & (sv > q[col].to_numpy())] = i + 1
        bucket[ok & (sv <= q["q1"].to_numpy())] = 0
        print(f"\n-- 状态: {sname} --")
        print(f"{'档':<10s}{'天数':>6s}" + "".join(f"{'IC fwd'+str(h):>12s}" for h in (5, 20, 60)) +
              f"{'IC fwd20 胜率':>14s}")
        for i in range(5):
            m = bucket == i
            if m.sum() < 20: continue
            r = {"状态": sname, "档": i, "天数": int(m.sum())}
            cells = []
            for h in (5, 20, 60):
                v = ICS[h][m]; r[f"IC{h}"] = float(np.nanmean(v)); cells.append(f"{np.nanmean(v):>+12.4f}")
            w = float(np.nanmean(ICS[20][m] > 0)); r["胜率20"] = w
            lbl = ["最低20%", "20-40%", "40-60%", "60-80%", "最高20%"][i]
            print(f"{lbl:<10s}{m.sum():>6d}" + "".join(cells) + f"{w:>14.3f}")
            rows.append(r)
    pd.DataFrame(rows).to_parquet(ROOT / "reversal_diag.parquet")

    # den<0 那 11 天单独看
    neg = den < 0
    print(f"\n== den<0 的 {neg.sum()} 天 单独看 ==")
    for h in (5, 20, 60):
        print(f"  fwd{h}: IC {np.nanmean(ICS[h][neg]):+.4f} (常态 {np.nanmean(ICS[h][~neg]):+.4f})")
    # 极端日之后 K 天
    print("\n== 「极端日之后」的 IC (den 处于扩张窗最低 5% 的日子, 记为事件日 e) ==")
    s = pd.Series(den, index=ev.dates); q05 = s.expanding(252).quantile(0.05).to_numpy()
    ev_days = np.flatnonzero(np.isfinite(q05) & (den <= q05))
    print(f"  事件日 {len(ev_days)} 个")
    for lag in (0, 5, 10, 20, 40):
        idx = np.unique(np.clip(ev_days + lag, 0, T - 1))
        print(f"  事件日 +{lag:>2d} 日: IC fwd20 {np.nanmean(ICS[20][idx]):+.4f} (n={len(idx)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
