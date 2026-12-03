"""把 market.py 的产出打包成一张可交互的页面 (SPEC §4.14 / §4.15)。

分市场 (深市 / 沪市) 各出一份数据, 再合成「两市合并」; 页面按需加载 data_<市场>.json。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/market_report.py [标签, 默认 e11]
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/<标签>_report/{index.html, preview.html, data_SZ.json, data_SH.json, data_ALL.json}
"""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import intraday as I  # noqa: E402
import market as M  # noqa: E402

warnings.filterwarnings("ignore")
OUT = M.OUT
HERE = Path(__file__).parent
INDEX = "000985.XSHG"
HOLD_START = "2025-01"
EVENTS = [{"date": "2024-02-05", "label": "小微盘踩踏"}, {"date": "2024-09-24", "label": "政策转向"},
          {"date": "2024-10-08", "label": "高开见顶"}, {"date": "2025-04-07", "label": "关税急跌"}]
FEAT_CN = {
    "g16_int_all": ("整数秒撤单占比", "撤单里, 存活时间正好落在整数秒 (1–60 秒, ±10 毫秒) 的比例"),
    "g16_b1": ("恰好 1 秒撤单占比", "撤单里, 存活正好 1 秒 (±10 毫秒) 的比例"),
    "g16_b2": ("恰好 2 秒撤单占比", "撤单里, 存活正好 2 秒 (±10 毫秒) 的比例"),
    "d1_n_share": ("恰好 3 秒撤单占比", "撤单里, 存活 2.99–3.01 秒的比例"),
    "g17_le20ms": ("20 毫秒内撤单占比", "撤单里, 挂出后 20 毫秒内就撤掉的比例"),
    "g17_b100": ("恰好 100 毫秒撤单占比", "撤单里, 存活正好 100 毫秒 (±10 毫秒) 的比例"),
    "g17_b250": ("恰好 250 毫秒撤单占比", "撤单里, 存活正好 250 毫秒 (±10 毫秒) 的比例"),
    "g17_b500": ("恰好 500 毫秒撤单占比", "撤单里, 存活正好 500 毫秒 (±10 毫秒) 的比例"),
    "g7_c_lt100": ("0.1 秒内撤单占比", "撤单里, 存活不到 100 毫秒的比例"),
    "g7_c_100_1s": ("0.1–1 秒撤单占比", "撤单里, 存活 100 毫秒到 1 秒的比例"),
    "g7_c_1_10s": ("1–10 秒撤单占比", "撤单里, 存活 1 到 10 秒的比例"),
    "g7_c_gt10m": ("10 分钟以上撤单占比", "撤单里, 挂了 10 分钟以上才撤的比例"),
    "g7_wait_med": ("挂单等待成交的时间", "被动成交的委托, 从挂出到第一笔成交的等待时间中位数 (对数)"),
    "F1_size_median": ("单笔委托金额中位数", "每笔委托金额的中位数 (对数)"),
    "F2_size_dispersion": ("委托金额离散度", "委托金额 90 分位与 10 分位的对数差"),
    "g8_big1m": ("百万元以上大单的金额占比", "单笔 100 万元以上的委托占全部委托金额的比例"),
    "g8_small1w": ("一万元以下小单的笔数占比", "单笔不足 1 万元的委托占全部委托笔数的比例"),
    "g8_p99_p50": ("最大单相对普通单的倍数", "委托金额 99 分位与中位数之比 (对数)"),
    "g8_gini": ("委托金额集中度", "委托金额的基尼系数: 越高说明金额越集中在少数几笔大单上"),
    "g10_partial_cancel": ("部分成交后撤单的金额占比", "成交了一部分又撤掉剩余的委托, 占全部委托金额的比例"),
    "g10_nfill": ("一笔委托被拆成几笔成交", "有成交的委托, 平均被拆成的成交笔数 (对数)"),
    "g10_full_fill": ("全部成交的委托金额占比", "最终全部成交的委托占全部委托金额的比例"),
    "g10_sweep": ("下单即全部主动成交的金额占比", "挂出 10 毫秒内就全部主动吃单成交的委托, 占全部委托金额的比例"),
    "F6_cancel_share": ("撤单金额占委托金额", "撤掉的金额占全部委托金额的比例"),
    "F7_fast_cancel_share": ("1 秒内撤单占撤单金额", "撤单金额里, 存活不到 1 秒的部分所占比例"),
    "g9_deep": ("远离市价挂单的金额占比", "委托价比当时成交价差 2% 以上 (买得更低 / 卖得更高) 的委托金额占比"),
    "g9_dev_iqr": ("委托价偏离市价的离散度", "委托价相对当时成交价偏离幅度的四分位距"),
    "g14_hit_size": ("主动成交时吃掉的对手单大小", "主动成交吃到的对手委托的金额中位数 (对数)"),
    "g14_hit_fresh": ("吃掉的是刚挂出的对手单的占比", "主动成交金额里, 对手委托挂出不到 1 秒的部分所占比例"),
}


def clean(v, nd: int = 4):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return None
    return round(float(v), nd)


def arr(s: pd.Series, nd: int = 4) -> list:
    return [clean(v, nd) for v in s.to_numpy(dtype=float)]


def index_close(days: pd.DatetimeIndex) -> pd.Series:
    from quant_core.matrix import MatrixAdapter
    m = MatrixAdapter().get_matrix("ricequant_cn_eq_index_quote_1d_close", start=str(days[0].date()), end=str(days[-1].date()))
    s = m[INDEX].copy(); s.index = pd.to_datetime(m.index.get_level_values(0))
    return s[~s.index.duplicated(keep="last")].reindex(days)


LAYERS = {"day": ([I.DAY], None), "hour": (I.HOURS, [1, 3, 5, 7]), "half": (I.HALF, list(range(8)))}
MK_CN = {"SZ": "深市", "SH": "沪市", "ALL": "两市合并"}


def summarize(data: dict) -> list:
    """由逐点校验结果汇总: 可算的点数 / AUC 中位 / 高于 0.5 占比 / 命中率 / 随机水平。"""
    out = []
    for sc in LAYERS:
        for t in M.TN:
            v = [r for r in data[sc]["s"][t]["v"] if r and r[3] is not None]
            if not v:
                continue
            n_, k_, h_, a_, f_ = (np.array([r[i] for r in v], dtype=float) for i in range(5))
            out.append({"scale": sc, "target": t, "n": len(v), "auc_med": clean(np.median(a_), 3), "auc_gt": clean((a_ > 0.5).mean(), 3),
                        "auc_full_med": clean(np.nanmedian(f_), 3), "hit": clean(h_.sum() / k_.sum(), 3), "rand": clean((k_ ** 2 / n_).sum() / k_.sum(), 3)})
    return out


def build(tag: str, mk: str, days: pd.DatetimeIndex, idx: pd.Series, narrow: list[str]) -> dict:
    pre = f"{tag}_{mk}_"
    ser = pd.read_parquet(OUT / f"{pre}series.parquet")
    ver = pd.read_parquet(OUT / f"{pre}verify.parquet").rename(columns={"目标": "t"})
    auc = pd.read_csv(OUT / f"{pre}auc_monthly.csv")
    dr = pd.read_csv(OUT / f"{pre}directions.csv")
    ew = pd.read_parquet(OUT / f"{pre}ew.parquet").set_index("date").sort_index().reindex(days)
    fs = pd.read_parquet(OUT / f"{pre}feat_series.parquet").set_index("date").sort_index().reindex(days)
    prev = (1000 * (1 + ew["ret_close"].fillna(0)).cumprod().shift(1)).fillna(1000)
    data = {}
    for name, (ws, blk) in LAYERS.items():
        grid = pd.MultiIndex.from_product([days, ws], names=["date", "w"])
        s = ser.set_index(["date", "w"]).reindex(grid)
        if name == "day":
            x, lv, iname, dig = [str(d.date()) for d in days], arr(idx, 1), "中证全指", 0
        else:
            x = [f"{d.date()} {I.label(w)[:5]}" for d in days for w in ws]
            lv = [clean(prev[d] * (1 + ew.loc[d, f"r{b}"]), 1) if pd.notna(ew.loc[d, "r0"]) else None for d in days for b in blk]
            iname, dig = "样本等权走势", 1
        v = ver.set_index(["date", "w", "t"])
        out = {}
        for t in M.TN:
            vt = v.xs(t, level="t").reindex(grid)
            vv = [None if pd.isna(n_) or n_ == 0 else [int(n_), int(k_), None if pd.isna(h_) else int(h_), clean(a_, 3), clean(f_, 3)]
                  for n_, k_, h_, a_, f_ in zip(vt["N"], vt["K"], vt["hit"], vt["auc"], vt["auc_full"])]
            out[t] = {"m": arr(s[f"m_{t}"], 3), "n": [None if pd.isna(z) else int(z) for z in s[f"n_{t}"]], "v": vv}
        data[name] = {"x": x, "per": len(ws), "idx": lv, "idxName": iname, "idxDigits": dig, "s": out}
    data["summary"] = summarize(data)
    months = sorted(auc["检验月"].unique())
    piv = lambda c: auc.pivot(index="检验月", columns="目标", values=c).reindex(months)
    a_state, a_nar = piv("只用日线基准量"), piv("窄口集")
    data["auc"] = {"months": months, "t": {t: {"state": arr(a_state[t], 3), "narrow": arr(a_nar[t], 3)} for t in M.TN}}
    dirs = {seg: {f: {t: clean(v_, 3) for t, v_ in g.set_index("目标")["偏秩相关"].items()} for f, g in d.groupby("特征")} for seg, d in dr.groupby("段")}
    data["dir"] = {"sel": dirs.get("选择段", {}), "hold": dirs.get("留出段", {})}
    data["feat"] = {"x": [str(d.date()) for d in days], "f": {f: {sd: arr(fs[f"{sd}__{f}"], 5) for sd in M.SIDES} for f in narrow}}
    dec = pd.read_parquet(OUT / f"{pre}decomp.parquet")
    coef = pd.read_csv(OUT / f"{pre}coef.csv")
    data["decomp"] = {"x": [str(d.date()) for d in days], "t": {}, "coef": {}}
    for t in M.TN:
        x = dec[dec["目标"] == t].set_index("date").reindex(days)
        data["decomp"]["t"][t] = {f: arr(x[f], 3) for f in narrow}
        c = coef[coef["目标"] == t][narrow]
        data["decomp"]["coef"][t] = {f: [clean(c[f].mean(), 2), clean((np.sign(c[f]) == np.sign(c[f].mean())).mean(), 2)] for f in narrow}
    # 看图之前写下的预期: 该时段均值在全样本里的分位, 与相对此前 60 个交易日的标准分
    dd = ser[ser["w"] == I.DAY].set_index("date").sort_index()

    def reading(t: str, a: str, b: str):
        x = dd[f"m_{t}"]; m = (x.index >= a) & (x.index <= b)
        if not m.any():
            return None
        first = int(np.flatnonzero(m)[0]); base = x.iloc[max(0, first - 60):first]
        q = float(x.rank(pct=True)[m].mean() * 100)
        z = float((x[m].mean() - base.mean()) / base.std()) if len(base) >= 30 else float("nan")
        return q, z

    data["checks"] = []
    for when, expect, t, a, b in (("2024-02-01 ~ 02-07 小微盘踩踏", "量化通道卖出强度抬升", "quant_sell", "2024-02-01", "2024-02-07"),
                                  ("2024-09-24 ~ 09-30 政策急涨", "拉萨系买入强度冲高", "lasa_buy", "2024-09-24", "2024-09-30"),
                                  ("2024-10-08 高开", "拉萨系买入强度在高点附近", "lasa_buy", "2024-10-08", "2024-10-08"),
                                  ("2025-04-07 关税急跌", "机构买入强度当天或次日抬升", "inst_buy", "2025-04-07", "2025-04-08")):
        r = reading(t, a, b)
        if r:
            data["checks"].append({"when": when, "expect": expect, "got": f"全样本分位 {r[0]:.0f}" + ("" if not np.isfinite(r[1]) else f", 相对此前 60 日 {r[1]:+.1f} 个标准差"), "ok": bool(r[0] >= 80)})
    cs = ["只用日线基准量", "窄口集", "窄口集_仅L2部分"]
    seg = lambda lo, hi: auc[(auc["检验月"] >= lo) & (auc["检验月"] <= hi)].groupby("目标")[cs].mean().mean()
    old, new = seg("2000-01", "2023-12"), seg("2025-01", "2099-12")
    dsum = [r for r in data["summary"] if r["scale"] == "day"]
    n_days = int(ser[ser["w"] == I.DAY]["date"].nunique())
    data["tiles"] = [{"value": f"{n_days} 天", "label": f"{MK_CN[mk]}, {dd.index[0].date()} 至 {dd.index[-1].date()}"},
                     {"value": f"{old['窄口集']:.2f} 对 {old['只用日线基准量']:.2f}", "label": "2024 年之前的样本外 AUC: 加委托特征 对 只用日线基准量 (这段数据从未用于挑特征)"},
                     {"value": f"{new['窄口集']:.2f} 对 {new['只用日线基准量']:.2f}", "label": "2025 年起的样本外 AUC: 加委托特征 对 只用日线基准量"},
                     {"value": f"{np.mean([r['auc_med'] for r in dsum]):.2f}", "label": "日度校验点 AUC 中位 (8 个目标平均, 只看委托特征部分)"}]
    return data


def merge(a: dict, b: dict) -> dict:
    """两市合并: 强度 = 两市未上榜股票合在一起等权 (按只数加权); 校验点 = 两市可算部分相加, AUC 按上榜只数加权。"""
    out = {}
    for name in LAYERS:
        A, B = a[name], b[name]
        s = {}
        for t in M.TN:
            m, n, v = [], [], []
            for ma, na, va, mb, nb, vb in zip(A["s"][t]["m"], A["s"][t]["n"], A["s"][t]["v"], B["s"][t]["m"], B["s"][t]["n"], B["s"][t]["v"]):
                ws = [(x, w) for x, w in ((ma, na), (mb, nb)) if x is not None and w]
                m.append(clean(sum(x * w for x, w in ws) / sum(w for _, w in ws), 3) if ws else None)
                n.append(sum(w for _, w in ws) if ws else None)
                ok = [r for r in (va, vb) if r and r[3] is not None]
                if ok:
                    N = sum(r[0] for r in ok)
                    full = [r for r in ok if r[4] is not None]
                    v.append([N, sum(r[1] for r in ok), sum(r[2] for r in ok), clean(sum(r[3] * r[0] for r in ok) / N, 3),
                              clean(sum(r[4] * r[0] for r in full) / sum(r[0] for r in full), 3) if full else None])
                else:
                    any_ = [r for r in (va, vb) if r]
                    v.append([sum(r[0] for r in any_), sum(r[1] for r in any_), None, None, None] if any_ else None)
            s[t] = {"m": m, "n": n, "v": v}
        idx = A["idx"] if name == "day" else [clean((x + y) / 2, 1) if x is not None and y is not None else (x if x is not None else y) for x, y in zip(A["idx"], B["idx"])]
        out[name] = {"x": A["x"], "per": A["per"], "idx": idx, "idxName": A["idxName"], "idxDigits": A["idxDigits"], "s": s}
    out["summary"] = summarize(out)
    dsum = [r for r in out["summary"] if r["scale"] == "day"]
    out["tiles"] = [{"value": f"{len(out['day']['x'])} 天", "label": f"两市合并, {out['day']['x'][0]} 至 {out['day']['x'][-1]}"},
                    {"value": f"{np.mean([r['auc_med'] for r in dsum]):.2f}", "label": "日度校验点 AUC 中位 (8 个目标平均, 两市按上榜只数加权)"}] + [
                    {"value": x["tiles"][1]["value"], "label": f"{nm} · " + x["tiles"][1]["label"]} for nm, x in (("深市", a), ("沪市", b))]
    return out


def main() -> None:
    tag = sys.argv[1] if len(sys.argv) > 1 else "e11"
    M.configure("SZ", tag)
    narrow = json.loads((OUT / M.SELECT_FILE).read_text(encoding="utf-8"))["narrow"]
    n_ctrl = 500 if M.BAGS == "bags500.parquet" else 100      # 每市场每天的未上榜对照只数 (§4.18: 第二层是全市场后扩到 500)
    sers = {mk: pd.read_parquet(OUT / f"{tag}_{mk}_series.parquet", columns=["date"]) for mk in ("SZ", "SH") if (OUT / f"{tag}_{mk}_series.parquet").exists()}
    days = pd.DatetimeIndex(sorted(set().union(*[set(x["date"].unique()) for x in sers.values()])))
    idx = index_close(days)
    built = {mk: build(tag, mk, days, idx, narrow) for mk in sers}
    if len(built) == 2:
        built["ALL"] = merge(built["SZ"], built["SH"])
    dst = OUT / f"{tag}_report"; dst.mkdir(exist_ok=True)
    for mk, d in built.items():
        (dst / f"data_{mk}.json").write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    meta = {
        "markets": [{"id": mk, "name": MK_CN[mk]} for mk in ("ALL", "SZ", "SH") if mk in built],
        "participants": [{"id": g, "name": M.CN[g]} for g in M.GROUPS],
        "narrow": [{"id": f, "name": FEAT_CN[f][0], "desc": FEAT_CN[f][1]} for f in narrow],
        "years": sorted({str(d.year) for d in days}), "events": EVENTS, "sel": ["2024-01", "2024-12"],
        "lead": (f"用龙虎榜席位当弱标签, 学出每类参与者上榜日的委托行为特征, 再去看普通交易日的委托流有多像。区间 {days[0].date()} 至 {days[-1].date()}, 共 {len(days)} 个交易日, 深市与沪市分开建模。"
                 f"每条线是每天随机抽的未上榜股票的平均 (每个市场 {n_ctrl} 只); 图上的圆点是校验点 —— 当天上榜票上, 这套打分认出当晚榜单的准确度。"),
        "feat_lead": (f"从 {len(I.FEATS)} 个候选里只在深市 2024 年上逐步挑出 {len(narrow)} 个, 原样用到沪市和 2024 年之前。买入榜只看买单的特征, 卖出榜只看卖单的特征。"),
        "how": ["强度 = 模型里委托特征那一部分的贡献, 已去掉涨跌幅、换手率等日线基准量。零点是过去 6 个月上榜票的典型水平, 水平本身不解读, 只看随时间的变化。",
                "圆点的颜色是当天 (或该时段) 的校验准确度; 鼠标移上去能看到上榜几只、真在榜几只、命中几只。没有圆点的日子是正例或反例不足 3 只, 不可算。",
                "小时与半小时没有日内真值, 校验用的仍是当晚榜单。叠加的是样本股票的等权走势, 不是中证全指。",
                "每条线用的是最近 3 个月度模型的平均 (每个模型回看 6 个月, 都只用过去的数据)。",
                "两市合并 = 两个市场的未上榜股票合在一起等权; 两个市场各用各的模型, 零点不同, 合并线只适合看方向与拐点。"] + ([
                "未上榜票的读数有没有后验: 取上榜前一天 (当天还没上榜) 的打分, 看第二天真上榜时榜上有没有该类席位 —— 两市 4,694 个这样的票-日, 样本外 AUC 机构 0.69、拉萨系 0.62 (买) / 0.74 (卖)、量化通道 0.58 (买) / 0.62 (卖); "
                "只用委托特征那部分, 机构 0.67、量化通道 0.57 / 0.61, 而只用日线基准量时量化通道只有 0.51。但它不能用来预判「谁会上榜」—— 会不会上榜几乎全由涨跌幅、换手等日线状态决定。"] if n_ctrl == 500 else []),
        "limits": [f"每个市场每天只有 {n_ctrl} 只未上榜股票, 且每天换一批, 日度原始值有抽样噪声, 默认显示 5 日平滑。" if n_ctrl == 100 else
                   f"每个市场每天 {n_ctrl} 只未上榜股票 (按板块与成交额分层随机抽, 每天换一批)。抽样误差比此前 100 只时小一半多, 但日度原始值仍有噪声, 默认显示 5 日平滑。小时与半小时叠加的等权走势只覆盖其中 100 只。",
                   "只有上榜日能校验。圆点验证的是模型在当天上榜票上的表现, 不是市场级读数本身。",
                   "跨年比水平不可靠 (模型每月重训); 不受模型影响的参照是页面最下面的单个特征序列。",
                   "沪市的委托是还原出来的: 即时全部成交的订单按成交记录里的委托号归并, 进簿订单的原单量 = 进簿量 + 进簿前成交量。逐笔不保证与交易所一致, 资金量层面闭合。",
                   "沪股通 / 深股通基本认不出来: 上榜与否几乎全由日线基准量决定。",
                   "量化通道 = 中金上海分公司 + 华鑫上海分公司两个营业部 (两市同一口径); 拉萨系 = 东方财富拉萨各营业部。",
                   f"L2 派生表只到 {days[-1].date()}; 2026 年 4–10 月尚未加工。两市共 11 个交易日源头没有派生表 (2021-09 八天、2021-11-24、2022-06-27、2025-09-30), 沪市另有 2 天缺撤单 (2024-06-17、2025-09-25)。"],
    }
    tpl = (HERE / "market_report.html").read_text(encoding="utf-8").replace("__META__", json.dumps(meta, ensure_ascii=False, separators=(",", ":")))
    (dst / "index.html").write_text(tpl, encoding="utf-8")
    (dst / "preview.html").write_text('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">' + tpl, encoding="utf-8")
    print(f"页面 {dst}/index.html {len(tpl) / 1e3:.0f} KB; " + ", ".join(f"data_{mk}.json {(dst / f'data_{mk}.json').stat().st_size / 1e6:.1f} MB" for mk in built) + f"; 交易日 {len(days)}, 特征 {len(narrow)}")


if __name__ == "__main__":
    main()
