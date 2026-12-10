"""r3: 形式化波浪规则多资产回测 (SPEC §3.3) —— 「买 2 浪回撤」及其对照。

规则 (浪级 m = ATR 倍数, 拐点因果确认):
  1 浪   : 最近两个已确认 m 级拐点为 低 L0 → 高 H1
  2 浪区 : H1 之后最低价回撤进入 [z_lo, z_hi] (默认 0.3–0.618, 博主「正常回撤 0.2–0.618」+ 常用 0.3/0.382),
           且未跌破 L0 (艾略特硬规则: 2 浪不破 1 浪起点)
  转折确认: H1 之后出现已确认的小一级 (2 ATR) 低点拐点 —— 对应博主「没有推动浪不能做底」
  进场   : 确认 bar 为 T0, T+1 收盘进场 (P13)
  止损   : stop="L0" 1 浪起点 (硬规则失效位) | stop="W2" 2 浪低点 (监测点式)
  目标   : W2 + proj·(H1−L0), proj 默认 1.618 (3 浪 = 1.618 × 1 浪)
  时间止损: 120 bar; 同一 bar 止损与目标同时触及按止损算 (保守); 跳空按开盘价成交
  费用   : 单边 0.0015 (P13), 一进一出 0.003
对照: 同标的随机起点 + 完全相同的相对止损/目标/时间止损 (Monte Carlo) → 扣除标的自身漂移与括号几何的贡献
运行 (项目根): .venv/bin/python3 strategy/panyue/timing/elliott_wave_weibo/exploration/bt_wave.py
"""
from __future__ import annotations

import sys
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import px  # noqa: E402
import wave_engine as we  # noqa: E402

FEE = 0.0015
MAX_HOLD = 120
SPLIT = pd.Timestamp("2022-01-01")
RNG = np.random.default_rng(7)


def simulate(o, h, l, c, entry_i: int, stop: float, target: float, max_hold: int = MAX_HOLD):
    """多头括号单; 返回 (退出 bar, 净对数收益, 退出原因)。entry 价 = c[entry_i]。"""
    e = c[entry_i]
    n = len(c)
    a, b = entry_i + 1, min(n, entry_i + 1 + max_hold)
    if b <= a:
        return None
    ls, hs = l[a:b] <= stop, h[a:b] >= target
    i_s = int(np.argmax(ls)) if ls.any() else 10**9
    i_t = int(np.argmax(hs)) if hs.any() else 10**9
    if i_s <= i_t and i_s < 10**9:  # 同一 bar 两者都触及 → 止损 (保守)
        j = a + i_s
        px_ = o[j] if o[j] <= stop else stop
        return j, np.log(px_ / e) - 2 * FEE, "stop_gap" if o[j] <= stop else "stop"
    if i_t < 10**9:
        j = a + i_t
        px_ = o[j] if o[j] >= target else target
        return j, np.log(px_ / e) - 2 * FEE, "target_gap" if o[j] >= target else "target"
    j = b - 1
    return j, np.log(c[j] / e) - 2 * FEE, "time"


def signals(df: pd.DataFrame, m: float, z_lo: float, z_hi: float, stop_mode: str, proj: float):
    a = we.atr(df)
    big = we.zigzag(df, m, a)
    small = we.zigzag(df, 2.0, a)
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    s_conf = np.array([p.confirm_i for p in small if p.kind == -1])
    s_idx = np.array([p.i for p in small if p.kind == -1])
    trades = []
    busy_until = -1
    for k in range(1, len(big)):
        L0, H1 = big[k - 1], big[k]
        if not (L0.kind == -1 and H1.kind == 1):
            continue
        nxt = big[k + 1].confirm_i if k + 1 < len(big) else len(c)  # m 级下一个拐点确认前, 本 1 浪有效
        leg = H1.price - L0.price
        # H1 确认之后的小级别低点确认事件, 依时间顺序检查
        cand = np.where((s_conf > H1.confirm_i) & (s_idx > H1.i) & (s_conf < nxt))[0]
        for q in cand:
            t = int(s_conf[q])
            if t <= busy_until or t + 1 >= len(c):
                continue
            w2 = float(l[H1.i:t + 1].min())
            retr = (H1.price - w2) / leg
            if w2 <= L0.price or not (z_lo <= retr <= z_hi):
                continue
            entry_i = t + 1  # P13: T0 确认, T+1 收盘进场
            stop = L0.price if stop_mode == "L0" else w2
            target = w2 + proj * leg
            if c[entry_i] <= stop or c[entry_i] >= target:
                continue
            res = simulate(o, h, l, c, entry_i, stop, target)
            if res is None:
                continue
            j, r, why = res
            trades.append(dict(entry_i=entry_i, date=df.index[entry_i], exit_i=j, ret=r, why=why, retr=retr,
                               stop_d=np.log(stop / c[entry_i]), tgt_d=np.log(target / c[entry_i])))
            busy_until = j
            break  # 每个 1 浪最多一笔
    return trades


def baseline(df: pd.DataFrame, trades: list[dict], n_mc: int = 20) -> list[float]:
    """每笔交易配 n_mc 个随机起点, 同相对止损/目标/时间止损。"""
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    out = []
    lo = 260
    for tr in trades:
        vals = []
        for s in RNG.integers(lo, len(c) - 2, n_mc):
            res = simulate(o, h, l, c, int(s), c[s] * np.exp(tr["stop_d"]), c[s] * np.exp(tr["tgt_d"]))
            if res is not None:
                vals.append(res[1])
        out.append(float(np.mean(vals)) if vals else np.nan)
    return out


def run(assets=None, grid=None) -> pd.DataFrame:
    P = px.get_px()
    assets = assets or [a for a, d in P.items() if len(d) > 1000 and (d["high"] != d["low"]).mean() > 0.5]
    grid = grid or list(product((5.0, 8.0), ((0.3, 0.618), (0.2, 0.618), (0.382, 0.786)), ("L0", "W2"), (1.618,)))
    rows = []
    for a in assets:
        df = P[a].loc["2010-01-01":]
        for m, (zl, zh), sm, pj in grid:
            tr = signals(df, m, zl, zh, sm, pj)
            if not tr:
                continue
            bl = baseline(df, tr)
            for t, b in zip(tr, bl):
                rows.append(dict(asset=a, m=m, zone=f"{zl}-{zh}", stop=sm, proj=pj, **t, base=b))
    res = pd.DataFrame(rows)
    res.to_parquet(HERE / "data" / "bt_wave_trades.parquet", index=False)
    return res


def summarize(res: pd.DataFrame) -> pd.DataFrame:
    out = []
    for key, g in res.groupby(["m", "zone", "stop", "proj"]):
        for per, gg in (("IS", g[g.date < SPLIT]), ("OOS", g[g.date >= SPLIT])):
            if len(gg) < 10:
                continue
            d = (gg.ret - gg.base).dropna()
            win = gg.ret > 0
            out.append(dict(m=key[0], zone=key[1], stop=key[2], proj=key[3], period=per, n=len(gg),
                            win=win.mean(), payoff=(gg.ret[win].mean() / -gg.ret[~win].mean()) if (~win).any() and win.any() else np.nan,
                            exp=gg.ret.mean(), base=gg.base.mean(), edge=d.mean(),
                            t_edge=stats.ttest_1samp(d, 0).statistic if len(d) > 2 else np.nan))
    return pd.DataFrame(out)


if __name__ == "__main__":
    res = run()
    s = summarize(res)
    s.to_csv(HERE / "data" / "bt_wave_summary.csv", index=False)
    pd.set_option("display.width", 200)
    print(s.round(4).to_string())
