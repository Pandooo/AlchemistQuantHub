"""因子化前的零成本预检: 打分对后续收益的预测力 (SPEC §4.13, E9)。只用 E6 已有的打分, 不新取 L2。

主检验 (预先写下): 非上榜对照票-日上, 机构方向 / 拉萨系方向的去状态残差对 T+1 收盘买入后 1 / 5 / 10 / 20 日收益的逐日截面秩相关。
事后核对 (未预先写下): 强度类信号; 再去掉股价与成交额; 逐日分 5 组; 分半年; 上榜票-日上相对已披露席位构成的增量。
残差一律在被评价的样本内部逐日回归 (上榜日是极端状态日, 不与对照混在一起回归)。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/pilot_ic.py
输入: logs/runs/lhb_l2_trial/e6_scores.parquet + 后复权收盘价 matrix
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/{e9_ic.csv, e9_groups.csv, e9_ic_daily.parquet}
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

sys.path.insert(0, str(Path(__file__).parent))
import screen as S  # noqa: E402

OUT = Path("logs/runs/lhb_l2_trial")
STATE = ["ret", "amplitude", "turnover_rate", "ln_float_cap", "hit_limit", "up_day"]
STYLE = ["ln_px", "ln_amt"]
F = ["f1", "f5", "f10", "f20"]
NM = {"f0": "T收盘→T+1收盘(不可交易)", "f1": "持有1日", "f5": "持有5日", "f10": "持有10日", "f20": "持有20日"}
GROUPS = {"inst": "机构", "lasa": "拉萨系", "connect": "沪深股通"}
EPS = 1e-6


def logit(p: pd.Series) -> pd.Series:
    p = p.clip(EPS, 1 - EPS)
    return np.log(p / (1 - p))


def forward_returns(dates: pd.DatetimeIndex, end: str = "2025-12-31") -> pd.DataFrame:
    """T 日信号 → T+1 收盘买入, 持有 h 日; 另给 T 收盘到 T+1 收盘 (不可交易, 参照)。长表: date, symbol, f0, f1, f5, f10, f20。"""
    m = MatrixAdapter().get_matrix("ricequant_cn_eq_stock_quote_1d_close_adj", start=str(dates.min().date()), end=end).copy()
    m.index = pd.to_datetime(m.index.get_level_values(0))
    m = m[~m.index.duplicated(keep="last")].sort_index().dropna(how="all")
    out = {"f0": m.shift(-1) / m - 1}
    for f in F:
        out[f] = m.shift(-1 - int(f[1:])) / m.shift(-1) - 1
    long = pd.concat({k: v.stack(dropna=False) for k, v in out.items()}, axis=1).reset_index()
    long.columns = ["date", "symbol"] + list(out)
    return long[long["date"].isin(dates)]


def resid(d: pd.DataFrame, col: str, ctrl: list[str]) -> pd.Series:
    """在 d 内部逐日对 ctrl 做截面回归, 取残差。"""
    def one(g: pd.DataFrame) -> pd.Series:
        x = g[ctrl].to_numpy(dtype=float)
        x = np.column_stack([np.ones(len(g)), (x - x.mean(0)) / np.where(x.std(0) > 0, x.std(0), 1.0)])
        y = g[col].to_numpy(dtype=float)
        return pd.Series(y - x @ np.linalg.lstsq(x, y, rcond=None)[0], index=g.index)
    return d.groupby("date", group_keys=False).apply(one)


def ic(d: pd.DataFrame, col: str, fc: list[str] = F) -> tuple[pd.DataFrame, dict]:
    """逐日截面秩相关; 返回逐日表与 {持有期: (均值, 逐月 t, 为正占比)}。"""
    x = d.groupby("date").apply(lambda g: g[[col] + fc].corr(method="spearman").loc[col, fc])
    m = x.groupby(x.index.strftime("%Y-%m")).mean()
    return x, {f: (x[f].mean(), S.tstat(m[f].dropna().to_numpy()), (x[f] > 0).mean()) for f in fc}


def show(st: dict, fc: list[str] = F) -> str:
    return "  ".join(f"{st[f][0]:+.3f} ({st[f][1]:+.1f})" for f in fc)


def load() -> pd.DataFrame:
    d = pd.read_parquet(OUT / "e6_scores.parquet")
    d = d.merge(forward_returns(pd.DatetimeIndex(sorted(d["date"].unique()))), on=["date", "symbol"], how="left").dropna(subset=STATE).reset_index(drop=True)
    d["ln_px"], d["ln_amt"] = np.log(d["close"]), np.log(d["turnover_amt"].clip(lower=1))
    for g in GROUPS:
        for pre in ("k", "s"):
            d[f"{pre}dir_{g}"] = logit(d[f"{pre}_{g}_buy"]) - logit(d[f"{pre}_{g}_sell"])
            d[f"{pre}lev_{g}"] = logit(d[f"{pre}_{g}_buy"]) + logit(d[f"{pre}_{g}_sell"])
    return d


def main() -> None:
    pd.set_option("display.width", 300); pd.set_option("display.max_rows", 200); pd.set_option("display.max_columns", 60)
    d = load()
    c, l = d[~d["is_listed"]].copy(), d[d["is_listed"]].copy()
    sig = {f"{k}_{g}": f"{cn}{'方向' if k == 'dir' else '强度'}" for g, cn in GROUPS.items() for k in ("dir", "lev")}
    fc0 = ["f0"] + F
    rows, daily = [], {}
    print(f"非上榜对照 {len(c)} 个票-日 / {c['date'].nunique()} 天 (每天 {len(c) / c['date'].nunique():.0f} 只); 上榜 {len(l)} 个票-日 (每天 {len(l) / l['date'].nunique():.0f} 只)")
    print("\n==== 一 主检验: 非上榜对照, 逐日截面秩相关均值 (括号内为逐月均值的 t 值) ====\n列: " + " / ".join(NM[f] for f in fc0))
    for k, cn in sig.items():
        for name, col in (("原值", f"k{k}"), ("只用状态的打分", f"s{k}"), ("去状态残差", None), ("再去股价与成交额", None)):
            if col is None:
                c["r"] = resid(c, f"k{k}", STATE if name == "去状态残差" else STATE + STYLE); col = "r"
            x, st = ic(c, col, fc0)
            print(f"  {cn:8s} {name:10s} {show(st, fc0)}")
            rows.append({"样本": "非上榜对照", "信号": cn, "口径": name, **{f"{a}_{f}": st[f][i] for f in fc0 for i, a in enumerate(("IC", "t", "为正占比"))}})
            daily[(cn, name)] = x
    gate = {(r["信号"], f): (r[f"IC_{f}"], r[f"t_{f}"]) for r in rows if r["口径"] == "去状态残差" and r["信号"] in ("机构方向", "拉萨系方向") for f in ("f5", "f10", "f20")}
    ok = [k for k, (a, t) in gate.items() if abs(t) > 2 and ((k[0] == "机构方向" and a > 0) or (k[0] == "拉萨系方向" and a < 0))]
    print(f"\n预设判定 (机构方向为正 / 拉萨系方向为负, 去状态残差, 5 / 10 / 20 日至少一档 |t| > 2): 过了 {len(ok)} 档 ⇒ {'通过' if ok else '未通过'}")

    print("\n==== 二 事后核对 (未预先写下) ====")
    print("① 信号与风格量的截面秩相关 (逐日平均):")
    cols = [f"k{k}" for k in sig]; sty = ["ln_float_cap", "ln_px", "ln_amt", "turnover_rate", "amplitude", "ret"]
    t = c.groupby("date").apply(lambda g: g[cols + sty].corr(method="spearman").loc[cols, sty]).groupby(level=1).mean()
    t.index = [sig[i[1:]] for i in t.index]
    print(t.rename(columns={"ln_float_cap": "流通市值", "ln_px": "股价", "ln_amt": "成交额", "turnover_rate": "换手率", "amplitude": "振幅", "ret": "当日涨跌幅"}).round(2).to_string())
    print("\n② 逐日分 5 组的平均后续收益 (%, 残差 = 去六个状态量 + 股价 + 成交额; 第 5 组信号最高):")
    grp = []
    for k in ("lev_lasa", "lev_inst", "dir_connect", "dir_inst"):
        c["r"] = resid(c, f"k{k}", STATE + STYLE)
        c["q"] = c.groupby("date")["r"].transform(lambda x: pd.qcut(x.rank(method="first"), 5, labels=False) + 1)
        g = c.groupby(["date", "q"])[F].mean().groupby("q").mean() * 100
        print(sig[k]); print(g.rename(columns=NM).round(3).to_string())
        grp.append(g.assign(信号=sig[k]).reset_index())
    pd.concat(grp, ignore_index=True).to_csv(OUT / "e9_groups.csv", index=False)
    print("\n③ 分半年: 持有 10 日的秩相关均值与为正占比 (再去股价与成交额):")
    for k in ("lev_lasa", "lev_inst", "dir_connect", "dir_inst"):
        x = daily[(sig[k], "再去股价与成交额")]["f10"]
        h = x.groupby([x.index.year, np.where(x.index.month <= 6, "上", "下")]).agg(["mean", lambda v: (v > 0).mean()])
        print(f"  {sig[k]:8s} " + " | ".join(f"{a}{b} {r.iloc[0]:+.3f} / {r.iloc[1]:.2f}" for (a, b), r in h.iterrows()))
    print("\n④ 上榜票-日: 打分在「当晚已披露的席位构成」之外还有没有信息 (残差在上榜票-日内部逐日回归):")
    lab = [f"has_{g}_{s}" for g in GROUPS for s in ("buy", "sell")]
    for k in ("lev_inst", "lev_connect", "lev_lasa", "dir_lasa", "dir_inst"):
        for name, ctrl in (("去状态残差", STATE), ("再去六个披露标签", STATE + lab)):
            l["r"] = resid(l, f"k{k}", ctrl); _, st = ic(l, "r")
            print(f"  {sig[k]:8s} {name:10s} {show(st)}")
            rows.append({"样本": "上榜", "信号": sig[k], "口径": name, **{f"{a}_{f}": st[f][i] for f in F for i, a in enumerate(("IC", "t", "为正占比"))}})
    for col, cn in (("has_inst_buy", "披露: 机构在买入榜"), ("has_lasa_buy", "披露: 拉萨系在买入榜"), ("has_connect_buy", "披露: 沪深股通在买入榜")):
        l["r"] = resid(l, col, STATE); _, st = ic(l, "r")
        print(f"  {cn:14s} 去状态残差 {show(st)}")
    print("\n⑤ 机构强度与拉萨系强度是不是同一根轴; 两者合成 (残差 = 去六个状态量 + 股价 + 成交额):")
    for name, s in (("非上榜对照", c), ("上榜", l)):
        s["ri"], s["rl"] = resid(s, "klev_inst", STATE + STYLE), resid(s, "klev_lasa", STATE + STYLE)
        s["ri_l"], s["rl_i"] = resid(s, "klev_inst", STATE + STYLE + ["klev_lasa"]), resid(s, "klev_lasa", STATE + STYLE + ["klev_inst"])
        s["mix"] = s.groupby("date")["ri"].rank(pct=True) - s.groupby("date")["rl"].rank(pct=True)
        print(f"  [{name}] 两者残差的逐日截面秩相关均值 {s.groupby('date').apply(lambda g: g['ri'].corr(g['rl'], method='spearman')).mean():+.3f}")
        for col, cn in (("ri_l", "机构强度 (再去拉萨系强度)"), ("rl_i", "拉萨系强度 (再去机构强度)"), ("mix", "合成 = 机构强度排名 − 拉萨系强度排名")):
            x, st = ic(s, col)
            print(f"    {cn:22s} {show(st)}")
            rows.append({"样本": name, "信号": cn, "口径": "再去股价与成交额", **{f"{a}_{f}": st[f][i] for f in F for i, a in enumerate(("IC", "t", "为正占比"))}})
            if name == "非上榜对照" and col == "mix":
                daily[("合成", "再去股价与成交额")] = x
    c["q"] = c.groupby("date")["mix"].transform(lambda x: pd.qcut(x.rank(method="first"), 5, labels=False) + 1)
    g = c.groupby(["date", "q"])[F].mean()
    print("  非上榜对照, 合成信号逐日分 5 组的平均后续收益 (%):"); print((g.groupby("q").mean() * 100).rename(columns=NM).round(3).to_string())
    g.reset_index().to_parquet(OUT / "e9_mix_groups_daily.parquet", index=False)
    x = daily[("合成", "再去股价与成交额")]["f10"]
    mon = x.groupby(x.index.strftime("%Y-%m")).mean()
    print(f"  合成信号持有 10 日: 逐月秩相关为正 {int((mon > 0).sum())} / {len(mon)} 个月; 逐月: " + ", ".join(f"{k} {v:+.3f}" for k, v in mon.items()))
    pd.DataFrame(rows).to_csv(OUT / "e9_ic.csv", index=False)
    pd.concat({f"{a}|{b}": x for (a, b), x in daily.items()}, axis=1).to_parquet(OUT / "e9_ic_daily.parquet")


if __name__ == "__main__":
    main()
