"""E9「强度有预测力」在新样本上的确认 (SPEC §4.17, E13)。信号与收益口径照搬 pilot_ic.py (E9), 只换打分来源与样本。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/pilot_confirm.py
输入: logs/runs/lhb_l2_trial/e11_{SZ,SH}_scores.parquet (全天, 三个月度模型平均的完整打分) + bags.parquet + 后复权收盘价 matrix
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/{e13_ic.csv, e13_ic_daily.parquet, e13_groups.csv}
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import intraday as I  # noqa: E402
import pilot_ic as P  # noqa: E402

OUT = P.OUT
CTRL = P.STATE + P.STYLE
F = P.F
SIG = {"ri": "机构强度", "rl": "拉萨系强度", "mix": "合成 (机构强度排名 − 拉萨系强度排名)"}


def load() -> pd.DataFrame:
    bags = pd.read_parquet(OUT / "bags.parquet", columns=["date", "symbol", "thscode", "market", "is_listed", "close", "turnover_amt"] + P.STATE)
    parts = []
    for mk in ("SZ", "SH"):
        s = pd.read_parquet(OUT / f"e11_{mk}_scores.parquet", filters=[("w", "==", I.DAY)],
                            columns=["date", "thscode", "w"] + [f"f_{g}_{x}" for g in ("inst", "lasa") for x in ("buy", "sell")])
        parts.append(s.drop(columns="w"))
    d = pd.concat(parts, ignore_index=True).merge(bags, on=["date", "thscode"], how="left")
    d["lev_inst"], d["lev_lasa"] = d["f_inst_buy"] + d["f_inst_sell"], d["f_lasa_buy"] + d["f_lasa_sell"]
    d = d.merge(P.forward_returns(pd.DatetimeIndex(sorted(d["date"].unique())), end="2026-08-17"), on=["date", "symbol"], how="left")
    d["ln_px"], d["ln_amt"] = np.log(d["close"]), np.log(d["turnover_amt"].clip(lower=1))
    d = d.dropna(subset=CTRL + ["lev_inst", "lev_lasa"]).reset_index(drop=True)
    e9 = (d["date"] >= "2023-10-01") & (d["date"] <= "2025-08-31")
    d["块"] = np.where(d["market"] == "SH", "沪市全部 (干净)", np.where(e9, "深市 E9 窗口内", "深市 E9 窗口外 (干净)"))
    return d


def signals(s: pd.DataFrame) -> pd.DataFrame:
    """残差在被评价的样本内部逐日回归 (同 E9)。"""
    s = s.copy()
    s["ri"], s["rl"] = P.resid(s, "lev_inst", CTRL), P.resid(s, "lev_lasa", CTRL)
    s["mix"] = s.groupby("date")["ri"].rank(pct=True) - s.groupby("date")["rl"].rank(pct=True)
    return s


def main() -> None:
    pd.set_option("display.width", 300); pd.set_option("display.max_rows", 200); pd.set_option("display.max_columns", 60)
    d = load()
    rows, daily, verdict, grp = [], {}, {}, []
    for listed, name in ((False, "未上榜对照"), (True, "上榜")):
        print(f"\n======== {name}票-日: 逐日截面秩相关均值 (逐月 t; 当日为正占比), 持有 1 / 5 / 10 / 20 日 ========")
        for blk, sub in d[d["is_listed"] == listed].groupby("块", sort=True):
            s = signals(sub)
            print(f"[{blk}] {len(s)} 个票-日, {s['date'].nunique()} 天, 每天 {len(s) / s['date'].nunique():.0f} 只, {s['date'].min().date()} ~ {s['date'].max().date()}")
            for col, cn in SIG.items():
                x, st = P.ic(s, col)
                print(f"   {cn:24s} " + "  ".join(f"{st[f][0]:+.3f} ({st[f][1]:+.1f}; {st[f][2]:.0%})" for f in F))
                rows.append({"样本": name, "块": blk, "信号": cn, **{f"{a}_{f}": st[f][i] for f in F for i, a in enumerate(("IC", "t", "为正占比"))}})
                daily[(name, blk, col)] = x
                if not listed:
                    verdict[(blk, col)] = st
            if not listed:
                x = daily[(name, blk, "mix")]["f10"]
                yr = x.groupby(x.index.year).agg(["mean", lambda v: (v > 0).mean(), "size"])
                print("   合成信号持有 10 日, 分年: " + " | ".join(f"{y} {r.iloc[0]:+.3f} / {r.iloc[1]:.0%} ({int(r.iloc[2])} 天)" for y, r in yr.iterrows()))
                mon = x.groupby(x.index.strftime("%Y-%m")).mean()
                print(f"   逐月为正 {int((mon > 0).sum())} / {len(mon)} 个月")
                s["q"] = s.groupby("date")["mix"].transform(lambda v: pd.qcut(v.rank(method="first"), 5, labels=False) + 1)
                g = s.groupby(["date", "q"])[F].mean().groupby("q").mean() * 100
                print("   合成信号逐日分 5 组的平均后续收益 (%, 第 5 组最高):"); print(g.rename(columns=P.NM).round(3).to_string().replace("\n", "\n   "))
                grp.append(g.assign(块=blk).reset_index())
                sty = ["ln_float_cap", "ln_px", "ln_amt", "turnover_rate", "amplitude", "ret"]
                t = s.groupby("date").apply(lambda q: q[["lev_inst", "lev_lasa", "ri", "rl", "mix"] + sty].corr(method="spearman").loc[["lev_inst", "lev_lasa", "ri", "rl", "mix"], sty]).groupby(level=1).mean()
                t.index = t.index.map({"lev_inst": "机构强度 (原值)", "lev_lasa": "拉萨系强度 (原值)", "ri": "机构强度 (残差)", "rl": "拉萨系强度 (残差)", "mix": "合成"})
                print("   与风格量的截面秩相关 (逐日平均):")
                print(t.rename(columns={"ln_float_cap": "流通市值", "ln_px": "股价", "ln_amt": "成交额", "turnover_rate": "换手率", "amplitude": "振幅", "ret": "当日涨跌幅"}).round(2).to_string().replace("\n", "\n   "))
    print("\n======== 确认规则 (合成信号 10 日与 20 日秩相关为正且逐月 t > 2; 两个单项 10 日保持方向) ========")
    passed = []
    for blk in ("深市 E9 窗口外 (干净)", "沪市全部 (干净)"):
        m, i, l = verdict[(blk, "mix")], verdict[(blk, "ri")], verdict[(blk, "rl")]
        ok = all(m[f][0] > 0 and m[f][1] > 2 for f in ("f10", "f20")) and i["f10"][0] > 0 and l["f10"][0] < 0
        passed.append(ok)
        print(f"{blk}: 合成 10 日 {m['f10'][0]:+.3f} (t {m['f10'][1]:.1f}), 20 日 {m['f20'][0]:+.3f} (t {m['f20'][1]:.1f}); 机构强度 10 日 {i['f10'][0]:+.3f}, 拉萨系强度 10 日 {l['f10'][0]:+.3f} ⇒ {'满足' if ok else '不满足'}")
    print("⇒ " + ("确认" if all(passed) else "部分确认" if any(passed) else "E9 的发现作废"))
    pd.DataFrame(rows).to_csv(OUT / "e13_ic.csv", index=False)
    pd.concat(grp, ignore_index=True).to_csv(OUT / "e13_groups.csv", index=False)
    pd.concat({"|".join(k): v for k, v in daily.items()}, axis=1).to_parquet(OUT / "e13_ic_daily.parquet")


if __name__ == "__main__":
    main()
