"""第四十轮补充 (SPEC.4.77): 内部轮动脚本的前视, 在本地修复后重算。
内部两处前视: ① rot6_all19 / rot6_lead_pool_enh 的质量门窗口止于 t−1 (单月单调性正好取 t−1 那一期; 持有期在信号后 1 个交易日才了结);
② rot6_lead_pool_enh (沪深300 脚本) 算因子权重时窗口含第 t 期 (= 信号之后整个持有期的秩相关, 实打实的未来信息)。
另把内部原样里「不要求有效期数」单独拆出来, 分清前视与期数下限各自的影响。
用法: STYLE_LIVE=1 PYTHONPATH=.:strategy/panyue/tool/style_index_monitor/exploration .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r40c_lookahead_fix.py"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r40_internal_diff_ablation as A  # noqa: E402

OUT = A.OUT; H2 = A.H2
_orig_weights = A.weights
_orig_n = A.n_rule
A.n_rule = lambda size, kind: 30 if kind == "30" else _orig_n(size, kind)


def composites_leak(fk):
    """沪深300 脚本写法: 选因子用止于 t−1 的窗口, 算权重的窗口却含第 t 期。"""
    key = ("含当期",) + fk
    if key in A.COMP:
        return A.COMP[key]
    mono, wk, miss, lag, mincnt = fk
    S = np.full((A.T, A.C.n), np.nan, dtype=np.float32)
    for t in range(A.T0, A.TR):
        f, ir, ts, lo, hi = A.gate(t, mono, lag, mincnt)
        if len(f) < 5:
            continue
        w = _orig_weights(f, ir, ts, lo, t + 1, wk); ua = np.flatnonzero(A.U[t])
        Xf = A.FA.R[f, t][:, ua].astype(np.float32); ok = ~np.isnan(Xf)
        S[t, ua] = np.where(ok, (Xf - 0.5) * w[:, None], 0.0).sum(axis=0) / max(np.abs(w).sum(), 1e-12)
    A.COMP[key] = (S, {}); return A.COMP[key]


INT = A.INTERNAL
CFGS = {"内部原样 (窗口 t−1, 无期数下限)": INT, "去前视 (窗口 t−2, 无期数下限)": INT | {"滞后": 2}, "内部窗口 t−1 + 期数下限 48": INT | {"最少期数": 48},
        "去前视 + 期数下限 48": INT | {"滞后": 2, "最少期数": 48}}
ROWS = []
for dom in ("全市场", "沪深300", "中证800", "中证1000"):
    for nm, cfg in CFGS.items():
        a, b = A.backtest(cfg, dom); ok = a.notna() & b.notna(); dv, dt = A.PL.diff_t(a[ok], b[ok])
        h = [A.PL.diff_t(a[ok & m], b[ok & m])[0] for m in (a.index < H2, a.index >= H2)]
        ROWS.append({"域": dom, "配置": nm, "池子增量%": dv, "t": dt, "前段%": h[0], "后段%": h[1]}); print(ROWS[-1], flush=True)
    # 沪深300 脚本写法: 权重含当期 (N=30)
    real = A.composites
    A.composites = composites_leak
    for nm, cfg in (("沪深300脚本写法 (权重含第 t 期, 窗口 t−1)", INT | {"持股": "30"}), ("同上去掉权重里的第 t 期", INT | {"持股": "30", "_noleak": 1})):
        if "_noleak" in cfg:
            A.composites = real
        c = {k: v for k, v in cfg.items() if k != "_noleak"}
        a, b = A.backtest(c, dom); ok = a.notna() & b.notna(); dv, dt = A.PL.diff_t(a[ok], b[ok])
        sa, sb = A.stats(a, A.bench_of(dom)), A.stats(b, A.bench_of(dom))
        ROWS.append({"域": dom, "配置": nm, "池子增量%": dv, "t": dt, "池内超额%": sa["年化超额%"], "不加池超额%": sb["年化超额%"], "池内信息比率": sa["信息比率"], "不加池信息比率": sb["信息比率"]})
        print(ROWS[-1], flush=True)
    A.composites = real
TAB = pd.DataFrame(ROWS); TAB.round(3).to_csv(OUT / "lookahead_fix.csv", index=False, encoding="utf-8")
pd.set_option("display.width", 250); print(TAB.round(2).to_string(index=False)); print("DONE")
