"""窄口特征集 + 市场级参与者强度序列 (SPEC §4.14, E10)。

select  只在选择段 (2024 年 12 个检验月) 上做逐步前向选择, 候选 = 全部 29 个时段特征 (此前文档误记为 28 个); 买入榜只用买单特征, 卖出榜只用卖单特征 → e10_select.json
score   全部检验月滚动打分 (过去 3 个月上榜票-日学, 预判下 1 个月):
        · 留出段评价: 窄口集 / 全部候选本方 / 全部候选两方 / 只用日线基准量 (e10_auc_monthly.csv)
        · 每个票-日 × 时段 (全天 / 4 个小时 / 8 个半小时) 的「L2 部分」打分, 上榜票与未上榜对照都打 (e10_scores.parquet)
        · 市场级序列 = 未上榜对照股票等权 (e10_series.parquet), 校验点 = 每个交易日上榜票上的 AUC 与命中数 (e10_verify.parquet)
decomp  把主指标拆回 7 个子指标的贡献 (e10_decomp.parquet)
review  市场级序列的历史核对: 与样本等权涨跌幅的关系、预先写下的三段行情、最近 60 个交易日
        · 月初换模型的跳变检查 (e10_jump.csv), 特征方向表 (e10_directions.csv), 样本等权日内走势 (e10_ew.parquet), 单个特征的市场均值 (e10_feat_series.parquet)

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/market.py select
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/market.py score
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/market.py score SH e11     # 分市场 / 回看 6 个月 / e11_select.json (§4.15), 产出 e11_SH_*
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/market.py score SH e14a    # 同 e11, 但特征改读第二层 (§4.18 验收 ③), 产出 e14a_SH_*
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/market.py score SH e14     # 第二层特征 + 对照 500 只的清单 (bags500.parquet), 产出 e14_SH_*
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/e10_*
"""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import QuantileTransformer

sys.path.insert(0, str(Path(__file__).parent))
import dagg as D  # noqa: E402
import intraday as I  # noqa: E402

warnings.filterwarnings("ignore")
OUT = I.OUT
STATE = ["ret", "amplitude", "turnover_rate", "ln_float_cap", "hit_limit", "up_day"]   # 六个日线基准量
GROUPS = ("inst", "lasa", "quant", "connect")
CN = {"inst": "机构专用", "lasa": "拉萨系", "quant": "量化通道", "connect": "深股通"}
SIDES = ("buy", "sell")
TG = [(g, s) for g in GROUPS for s in SIDES]
TN = [f"{g}_{s}" for g, s in TG]
TRAIN_MONTHS = 3
FIRST_DAY = "2023-07-01"
FIRST_TEST = "2024-01"
SEL = [f"2024-{m:02d}" for m in range(1, 13)]
WS = [I.DAY] + I.HOURS + I.HALF          # 全天 9 / 小时 0,2,4,6 / 半小时 100–107
MAX_K, MIN_GAIN = 12, 0.002
FC = [f"{s}__{f}" for s in SIDES for f in I.FEATS]
NS = len(STATE)
FIDX = {c: NS + i for i, c in enumerate(FC)}


MARKET, PFX, SELECT_FILE, BAGS, GRID = "SZ", "e10_", "e10_select.json", "bags.parquet", False


def configure(market: str = "SZ", tag: str = "e10") -> None:
    """e10 = 深市 / 回看 3 个月 / 7 个特征 (原样可重跑); 其余标签 (e11 起, §4.15) = 分市场 / 回看 6 个月 / <标签>_select.json 里的特征清单 / 样本自 2021-08。
    e14a / e14 (§4.18) = e11 的口径与特征清单, 特征改读第二层 (dagg.py); e14a 沿用原样本清单 (验收用), e14 用对照 500 只的清单。"""
    global MARKET, PFX, SELECT_FILE, TRAIN_MONTHS, FIRST_DAY, FIRST_TEST, BAGS, GRID
    MARKET = market
    if tag != "e10":
        PFX, SELECT_FILE, TRAIN_MONTHS, FIRST_DAY, FIRST_TEST = f"{tag}_{market}_", f"{tag}_select.json", 6, "2021-08-01", "2021-01"
    if tag.startswith("e14"):
        SELECT_FILE, GRID, BAGS = "e11_select.json", True, "bags500.parquet" if tag == "e14" else "bags.parquet"


def month_add(m: str, k: int) -> str:
    return str(pd.Period(m, freq="M") + k)


def auc(y: np.ndarray, z: np.ndarray) -> float:
    ok = np.isfinite(z)
    y, z = y[ok], z[ok]
    k, n = int(y.sum()), len(y)
    if k == 0 or k == n:
        return np.nan
    return float((rankdata(z)[y == 1].sum() - k * (k + 1) / 2) / (k * (n - k)))


def load(ws: list[int] = WS) -> tuple[pd.DataFrame, pd.DataFrame]:
    bags = pd.read_parquet(OUT / BAGS)
    if "market" in bags.columns:
        bags = bags[bags["market"] == MARKET]
    bags = bags[bags["date"] >= FIRST_DAY].copy()
    for g, s in TG:
        bags[f"has_{g}_{s}"] = (bags[f"share_{g}_{s}"] > 0).astype(np.int8)
    parts, have = [], set()
    codes = bags.groupby(bags["date"].dt.strftime("%Y%m%d"))["thscode"].agg(list)
    for d in sorted(codes.index):                      # 逐日读、逐日转宽表 (第二层是全市场, 只取清单里的股票)
        p = D.feat_file(d, MARKET) if GRID else I.win_file(d, MARKET)
        if not p.exists():
            continue
        w = pd.read_parquet(p, columns=["date", "thscode", "side", "w", "n_ord", "n_can"] + I.FEATS,
                            filters=[("w", "in", list(ws))] + ([("thscode", "in", codes[d])] if GRID else []))
        w.loc[w["n_ord"] < I.MIN_ORDERS, I.FEATS] = np.nan
        w.loc[w["n_can"] < I.MIN_CANCELS, sorted(I.CANCEL_BASED)] = np.nan
        wd = w.pivot(index=["date", "thscode", "w"], columns="side", values=I.FEATS + ["n_ord"])
        wd.columns = [f"{s}__{c}" for c, s in wd.columns]
        parts.append(wd.astype(np.float32))
        have.update(w["date"].unique())
    wide = pd.concat(parts).sort_index()
    n_all = bags.groupby("month")["date"].nunique()
    n_have = bags[bags["date"].isin(have)].groupby("month")["date"].nunique().reindex(n_all.index).fillna(0).astype(int)
    gap = {m: (int(n_all[m]), int(n_have[m])) for m in n_all.index if n_all[m] != n_have[m]}
    part = {m: v for m, v in gap.items() if v[1] < 0.5 * v[0]}          # 缺一半以上 = 还没算完或源头没建, 整月不用 (§4.15 放宽: 2021-09 源头只有 12 天)
    if set(gap) - set(part):
        print("个别交易日 L2 源头缺失、照常使用的月份 (清单天数, 已有天数):", {m: v for m, v in gap.items() if m not in part}, flush=True)
    if part:
        print("★ 时段特征不全的月份, 整月不用 (清单天数, 已有天数):", part, flush=True)
    bags = bags[bags["date"].isin(have) & ~bags["month"].isin(part)]
    full = sorted(bags["month"].unique())
    print(f"载入 {bags['date'].nunique()} 天 {len(bags)} 个票-日 (上榜 {int(bags['is_listed'].sum())}); 特征齐全的月份 {full[0]} ~ {full[-1]}", flush=True)
    return bags.set_index(["date", "thscode"], drop=False).sort_index(), wide


def test_months(bags: pd.DataFrame, lag: int = 0) -> list[str]:
    ms = set(bags["month"].unique())
    return [m for m in sorted(ms) if all(month_add(m, -k - lag) in ms for k in range(1, TRAIN_MONTHS + 1))]


class Frame:
    """一个检验月: 训练窗 (此前 3 个月上榜票-日, 全天特征) 上拟合分位数缩放, 提供训练矩阵与任意时段的检验矩阵。"""

    def __init__(self, bags: pd.DataFrame, wide: pd.DataFrame, day: pd.DataFrame, tm: str, lag: int = 0, tr_months: list[str] | None = None):
        tr_m = tr_months if tr_months is not None else [month_add(tm, -k - lag) for k in range(1, TRAIN_MONTHS + 1)]
        self.tm = tm
        self.tr = bags[bags["is_listed"] & bags["month"].isin(tr_m)]
        self.te = bags[bags["month"] == tm]
        self.wide = wide
        x = pd.concat([self.tr[STATE], day.reindex(self.tr.index)[FC]], axis=1)
        self.med = x.median().fillna(0.0)
        self.qt = QuantileTransformer(n_quantiles=min(200, len(x)), output_distribution="uniform", random_state=0).fit(x.fillna(self.med).to_numpy(dtype=float))
        self.xtr = self.qt.transform(x.fillna(self.med).to_numpy(dtype=float)) - 0.5
        self.ytr = {t: self.tr[f"has_{t}"].to_numpy() for t in TN}
        self.day = day

    def x(self, idx: pd.MultiIndex, feats: pd.DataFrame) -> np.ndarray:
        """idx = (date, thscode); feats = 对齐到 idx 的特征表 (任意时段)。缺失补训练中位数 → 缩放后 ≈ 0。"""
        z = pd.concat([self.te.loc[idx, STATE].reset_index(drop=True), feats[FC].reset_index(drop=True)], axis=1)
        return self.qt.transform(z.fillna(self.med).to_numpy(dtype=float)) - 0.5

    def x_day(self, listed_only: bool = True) -> tuple[pd.DataFrame, np.ndarray]:
        te = self.te[self.te["is_listed"]] if listed_only else self.te
        return te, self.x(te.index, self.day.reindex(te.index))


def cols(side: str, feats: list[str]) -> list[int]:
    return list(range(NS)) + [FIDX[f"{side}__{f}"] for f in feats]


def cols_both(feats: list[str]) -> list[int]:
    return list(range(NS)) + [FIDX[f"{s}__{f}"] for s in SIDES for f in feats]


def lr(x: np.ndarray, y: np.ndarray) -> LogisticRegression:
    return LogisticRegression(C=1.0, max_iter=3000).fit(x, y)


# ---------------------------------------------------------------- 选择

def select() -> None:
    bags, wide = load([I.DAY])
    day = wide.xs(I.DAY, level="w")
    frames = []
    for tm in [m for m in test_months(bags) if m in SEL]:   # 选择只用单模型 (当月模型), 与平滑无关
        f = Frame(bags, wide, day, tm)
        te, xte = f.x_day()
        frames.append((f, xte, {t: te[f"has_{t}"].to_numpy() for t in TN}))
    print(f"选择段检验月 {len(frames)} 个: {[f.tm for f, _, _ in frames]}", flush=True)
    assert len(frames) == len(SEL), "选择段月份不全, 不做选择"

    def score(feats: list[str]) -> tuple[float, dict]:
        per = {t: [] for t in TN}
        for f, xte, yte in frames:
            for (g, s), t in zip(TG, TN):
                c = cols(s, feats)
                per[t].append(auc(yte[t], lr(f.xtr[:, c], f.ytr[t]).decision_function(xte[:, c])))
        per = {t: float(np.nanmean(v)) for t, v in per.items()}
        return float(np.mean(list(per.values()))), per

    cur, per0 = score([])
    full, perf = score(list(I.FEATS))
    print(f"只用日线基准量 {cur:.4f}; {len(I.FEATS)} 个全用 (本方口径) {full:.4f}", flush=True)
    chosen, steps = [], [{"步": 0, "加入": "(只用日线基准量)", "平均AUC": cur, **per0}]
    while len(chosen) < MAX_K:
        cand = {f: score(chosen + [f]) for f in I.FEATS if f not in chosen}
        best = max(cand, key=lambda k: cand[k][0])
        gain = cand[best][0] - cur
        print(f"第 {len(chosen) + 1} 步: 最好的是 {best}, 增益 {gain:+.4f} (次好 {sorted(((v[0] - cur, k) for k, v in cand.items()), reverse=True)[1]})", flush=True)
        if gain < MIN_GAIN:
            break
        chosen.append(best); cur = cand[best][0]
        steps.append({"步": len(chosen), "加入": best, "平均AUC": cur, **cand[best][1]})
    st = pd.DataFrame(steps); st.to_csv(OUT / "e10_select_steps.csv", index=False)
    print(st.round(4).to_string(index=False))
    print(f"窄口集 {len(chosen)} 个: {chosen}; 保住全部候选都用时提升的 {(cur - steps[0]['平均AUC']) / (full - steps[0]['平均AUC']):.1%} (选择段内, 偏乐观)")
    (OUT / "e10_select.json").write_text(json.dumps({"narrow": chosen, "sel_months": [f.tm for f, _, _ in frames], "auc_state": steps[0]["平均AUC"],
                                                     "auc_narrow": cur, "auc_all": full, "n_candidates": len(I.FEATS)}, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- 打分

def score_all() -> None:
    narrow = json.loads((OUT / SELECT_FILE).read_text(encoding="utf-8"))["narrow"]
    bags, wide = load()
    byw = {w: wide.xs(w, level="w") for w in WS}
    day = byw[I.DAY]
    months = set(bags["month"].unique())
    auc_rows, coef_rows, parts, lag_parts = [], [], [], []
    for tm in [m for m in test_months(bags) if m >= FIRST_TEST]:
        # 当月模型 (lag 0) 与此前 1 / 2 / 3 个月的模型; 平均用 lag 0–2, lag 3 只用于量「平均后的序列」在月初的台阶
        frames = {lag: Frame(bags, wide, day, tm, lag) for lag in range(4) if all(month_add(tm, -k - lag) in months for k in range(1, TRAIN_MONTHS + 1))}
        models = {lag: {t: lr(fr.xtr[:, cols(s_, narrow)], fr.ytr[t]) for (g, s_), t in zip(TG, TN)} for lag, fr in frames.items()}
        base = {lag: {t: lr(fr.xtr[:, :NS], fr.ytr[t]) for t in TN} for lag, fr in frames.items() if lag <= 2}   # 只用日线基准量 (§4.18 四 的对照)
        te = frames[0].te
        avg_lags = [lag for lag in frames if lag <= 2]
        for w in WS:
            fw = byw[w].reindex(te.index)
            sc = pd.DataFrame({"date": te["date"].to_numpy(), "thscode": te["thscode"].to_numpy(), "is_listed": te["is_listed"].to_numpy(), "w": w})
            zs = {t: [] for t in TN}; fs_ = {t: [] for t in TN}; bs = {t: [] for t in TN}
            for lag, fr in frames.items():
                if lag > 2 and w != I.DAY:
                    continue
                x = fr.x(te.index, fw)
                for (g, s_), t in zip(TG, TN):
                    c = cols(s_, narrow)
                    ok = fw[f"{s_}__n_ord"].to_numpy() >= I.MIN_ORDERS
                    z = np.where(ok, x[:, c[NS:]] @ models[lag][t].coef_[0][NS:], np.nan)
                    if lag <= 2:
                        zs[t].append(z); fs_[t].append(np.where(ok, models[lag][t].decision_function(x[:, c]), np.nan))
                        if w == I.DAY:
                            bs[t].append(base[lag][t].decision_function(x[:, :NS]))
                    if w == I.DAY:
                        sc[f"L{lag}_{t}"] = z.astype(np.float32)
            for t in TN:
                sc[f"z_{t}"] = np.mean(zs[t], axis=0).astype(np.float32); sc[f"f_{t}"] = np.mean(fs_[t], axis=0).astype(np.float32)
                sc[f"z0_{t}"] = zs[t][0].astype(np.float32); sc[f"f0_{t}"] = fs_[t][0].astype(np.float32)
                if w == I.DAY:
                    sc[f"b_{t}"] = np.mean(bs[t], axis=0).astype(np.float32)
            if w == I.DAY:
                lag_parts.append(sc.loc[~sc["is_listed"], ["date", "thscode"] + [c for c in sc.columns if c.startswith("L")]])
                dl = sc[sc["is_listed"]]
                sc = sc.drop(columns=[c for c in sc.columns if c.startswith("L")])
            parts.append(sc)
        f = frames[0]
        te_l, xl = f.x_day()
        for (g, s_), t in zip(TG, TN):
            y, yte = f.ytr[t], te_l[f"has_{t}"].to_numpy()
            c = cols(s_, narrow); m = models[0][t]
            call, cb = cols(s_, list(I.FEATS)), cols_both(list(I.FEATS))
            assert (dl["thscode"].to_numpy() == te_l["thscode"].to_numpy()).all()
            auc_rows.append({"检验月": tm, "目标": t, "进榜率": float(yte.mean()), "参与平均的模型数": len(avg_lags),
                             "只用日线基准量": auc(yte, lr(f.xtr[:, :NS], y).decision_function(xl[:, :NS])),
                             "窄口集": auc(yte, m.decision_function(xl[:, c])),
                             "窄口集_仅L2部分": auc(yte, xl[:, c[NS:]] @ m.coef_[0][NS:]),
                             "窄口集_三模型平均": auc(yte, dl[f"f_{t}"].to_numpy()),
                             "三模型平均_仅L2部分": auc(yte, dl[f"z_{t}"].to_numpy()),
                             "全部候选_本方": auc(yte, lr(f.xtr[:, call], y).decision_function(xl[:, call])),
                             "全部候选_两方": auc(yte, lr(f.xtr[:, cb], y).decision_function(xl[:, cb]))})
            coef_rows.append({"检验月": tm, "目标": t, **dict(zip(narrow, m.coef_[0][NS:]))})
        print(f"{tm} 完成 (训练 {len(f.tr)}, 检验上榜 {len(te_l)}, 全部 {len(te)}, 模型 {sorted(frames)})", flush=True)
    a = pd.DataFrame(auc_rows); a.to_csv(OUT / f"{PFX}auc_monthly.csv", index=False)
    pd.DataFrame(coef_rows).to_csv(OUT / f"{PFX}coef.csv", index=False)
    sc = pd.concat(parts, ignore_index=True); sc.to_parquet(OUT / f"{PFX}scores.parquet", index=False)
    lg = pd.concat(lag_parts, ignore_index=True); lg.to_parquet(OUT / f"{PFX}scores_lag.parquet", index=False)
    evaluate(a)
    series(sc, lg, bags)
    directions(bags, day, narrow)
    ew_path(bags[bags["month"] >= FIRST_TEST])
    # 单个特征的市场均值 (未上榜对照股票等权, 全天)
    ctrl = bags[~bags["is_listed"] & (bags["month"] >= FIRST_TEST)]
    day.reindex(ctrl.index)[[f"{s_}__{x}" for s_ in SIDES for x in narrow]].groupby(level="date").mean().reset_index().to_parquet(OUT / f"{PFX}feat_series.parquet", index=False)


def tstat(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 and x.std(ddof=1) > 0 else np.nan


def evaluate(a: pd.DataFrame) -> None:
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
    a = a.copy()
    a["段"] = np.where(a["检验月"] < "2024-01", "2024 年之前", np.where(a["检验月"].isin(SEL), "选择段 2024", np.where(a["检验月"] >= "2025-09", "留出段-新数据 2025-09 起", "留出段 2025-01~08")))
    cs = ["只用日线基准量", "窄口集", "窄口集_仅L2部分", "窄口集_三模型平均", "三模型平均_仅L2部分", "全部候选_本方", "全部候选_两方"]
    print("\n==== 一 窄口集的评价 (样本外 AUC, 逐月平均) ====")
    for seg, sub in list(a.groupby("段", sort=False)) + [("留出段合计 2025-01 起", a[a["检验月"] >= "2025-01"]), ("全部", a)]:
        t = sub.groupby("目标", sort=False)[cs].mean(); t.loc["平均"] = t.mean()
        print(f"[{seg}] {sub['检验月'].nunique()} 个检验月"); print(t.round(3).to_string())
    h = a[a["检验月"] >= "2025-01"]
    if len(h):
        m = h.groupby("目标", sort=False)[cs].mean()
        keep = (m["窄口集"].mean() - m["只用日线基准量"].mean()) / (m["全部候选_本方"].mean() - m["只用日线基准量"].mean())
        win = h.assign(w=h["窄口集"] > h["只用日线基准量"]).groupby("目标", sort=False)["w"].mean()
        loss = m["全部候选_两方"].mean() - m["全部候选_本方"].mean()
        print(f"\n预设判定 (留出段 {h['检验月'].nunique()} 个月): 窄口集保住全部候选都用时的提升 {keep:.1%} (门槛 90%); 高于日线基准量的月份占比 ≥ 80% 的目标 {int((win >= 0.8).sum())} / 8 (门槛 7)"
              f" ⇒ {'成立' if keep >= 0.9 and (win >= 0.8).sum() >= 7 else '未达门槛'}")
        print("各目标高于日线基准量的月份占比:", win.round(2).to_dict())
        print(f"本方口径的代价 (留出段, 全部候选两方 − 全部候选本方): {loss:+.4f} (门槛 0.015) ⇒ {'采用本方口径' if loss <= 0.015 else '应退回两方口径'}")
        d = h.assign(inc=h["窄口集"] - h["只用日线基准量"]).groupby("目标", sort=False)["inc"].agg(["mean", tstat])
        print("窄口集相对日线基准量的增量 (留出段):"); print(d.round(3).to_string())


def series(sc: pd.DataFrame, lg: pd.DataFrame, bags: pd.DataFrame) -> None:
    # 一 月初换模型的台阶: 单模型拼接 = |当月模型 − 上月模型|; 三模型平均 = |当月 − 三个月前| ÷ 3 (平均里只换掉一个模型)
    L = lg.groupby("date").mean(numeric_only=True)
    month = pd.Series(L.index.strftime("%Y-%m"), index=L.index)
    head = month.groupby(month).head(5).index
    ctrl_day = sc[(~sc["is_listed"]) & (sc["w"] == I.DAY)].groupby("date").mean(numeric_only=True)
    rows = []
    for t in TN:
        j1 = (L[f"L0_{t}"] - L[f"L1_{t}"]).reindex(head).abs().median()
        j3 = ((L[f"L0_{t}"] - L[f"L3_{t}"]) / 3).reindex(head).abs().median() if f"L3_{t}" in L else np.nan
        d0, da = ctrl_day[f"z0_{t}"].diff().std(), ctrl_day[f"z_{t}"].diff().std()
        rows.append({"目标": t, "单模型_台阶": j1, "单模型_逐日变动标准差": d0, "单模型_台阶÷逐日变动": j1 / d0, "与上月模型的相关": L[f"L0_{t}"].corr(L[f"L1_{t}"]),
                     "三模型平均_台阶": j3, "三模型平均_逐日变动标准差": da, "三模型平均_台阶÷逐日变动": j3 / da})
    jt = pd.DataFrame(rows).set_index("目标"); jt.to_csv(OUT / f"{PFX}jump.csv")
    use_avg = bool((jt["单模型_台阶÷逐日变动"] > 0.5).any())
    print("\n==== 二 月初换模型的台阶 (每月头 5 个交易日, 市场级均值之差的绝对值中位数) ====")
    print(jt.round(3).to_string())
    print(f"预设判定: 单模型拼接时 台阶 ÷ 逐日变动标准差 > 0.5 的序列 {int((jt['单模型_台阶÷逐日变动'] > 0.5).sum())} / 8 ⇒ {'改用最近 3 个月度模型的平均' if use_avg else '直接拼接'}"
          f"; 平均之后仍 > 0.5 的 {int((jt['三模型平均_台阶÷逐日变动'] > 0.5).sum())} / 8")
    zp, fp = ("z", "f") if use_avg else ("z0", "f0")
    (OUT / f"{PFX}decision.json").write_text(json.dumps({"use_avg3": use_avg}, ensure_ascii=False), encoding="utf-8")

    zc = [f"{zp}_{t}" for t in TN]
    ctrl = sc[~sc["is_listed"]]
    g = ctrl.groupby(["date", "w"])[zc]
    mean, sd, n = g.mean(), g.std(ddof=1), g.count()
    ren = lambda d, pre: d.rename(columns={f"{zp}_{t}": f"{pre}_{t}" for t in TN})
    pd.concat([ren(mean, "m"), ren(sd / np.sqrt(n), "se"), ren(n, "n")], axis=1).reset_index().to_parquet(OUT / f"{PFX}series.parquet", index=False)
    # 校验点: 上榜票上的 AUC 与命中数
    lst = sc[sc["is_listed"]].merge(bags[["date", "thscode"] + [f"has_{t}" for t in TN]].reset_index(drop=True), on=["date", "thscode"])
    rows = []
    for (d, w), x in lst.groupby(["date", "w"]):
        for t in TN:
            y, z, fz = x[f"has_{t}"].to_numpy(), x[f"{zp}_{t}"].to_numpy(), x[f"{fp}_{t}"].to_numpy()
            ok = np.isfinite(z); y, z, fz = y[ok], z[ok], fz[ok]
            n_, k_ = len(y), int(y.sum())
            rec = {"date": d, "w": w, "目标": t, "N": n_, "K": k_, "auc": np.nan, "auc_full": np.nan, "hit": np.nan}
            if min(k_, n_ - k_) >= 3:
                rec["auc"], rec["auc_full"] = auc(y, z), auc(y, fz)
                rec["hit"] = int(y[np.argsort(-z, kind="stable")[:k_]].sum())
            rows.append(rec)
    v = pd.DataFrame(rows); v.to_parquet(OUT / f"{PFX}verify.parquet", index=False)

    print("\n==== 三 市场级序列 (未上榜对照股票等权; 全天) ====")
    dm = ren(mean, "m").xs(I.DAY, level="w"); dse = ren(sd / np.sqrt(n), "se").xs(I.DAY, level="w")
    t = pd.DataFrame({"均值": dm.mean().to_numpy(), "逐日标准差": dm.std().to_numpy(), "截面标准误": dse.mean().to_numpy(),
                      "信噪比(逐日标准差÷标准误)": (dm.std().to_numpy() / dse.mean().to_numpy()), "一阶自相关": [dm[c].autocorr(1) for c in dm.columns]}, index=TN)
    print(t.round(3).to_string())
    for name, ws in (("小时", I.HOURS), ("半小时", I.HALF)):
        mm = ren(mean, "m").reset_index()
        mm = mm[mm["w"].isin(ws)]
        tod = mm.groupby("w")[[f"m_{t_}" for t_ in TN]].mean()
        print(f"[{name}] 各时段的平均水平 (日内形态):"); print(tod.round(2).rename(index=I.label).rename(columns=lambda c: c[2:]).to_string())

    print("\n==== 四 校验点汇总 (每个交易日上榜票上的准确度; 全天 / 小时 / 半小时) ====")
    v["层"] = np.where(v["w"] == I.DAY, "全天", np.where(v["w"] < 100, "小时", "半小时"))
    ok = v.dropna(subset=["auc"])
    t = ok.groupby(["层", "目标"], sort=False).agg(可算的点=("auc", "size"), AUC中位=("auc", "median"), AUC高于0_5占比=("auc", lambda x: (x > 0.5).mean()),
                                                 完整模型AUC中位=("auc_full", "median"), 命中=("hit", "sum"), K合计=("K", "sum"))
    t["命中率"] = t["命中"] / t["K合计"]
    t["随机水平"] = ok.assign(e=ok["K"] ** 2 / ok["N"]).groupby(["层", "目标"], sort=False)["e"].sum() / t["K合计"]
    print(t.drop(columns=["命中", "K合计"]).round(3).to_string())
    ok = ok.assign(年=pd.to_datetime(ok["date"]).dt.year)
    print("全天层分年的 AUC 中位:"); print(ok[ok["层"] == "全天"].pivot_table(index="目标", columns="年", values="auc", aggfunc="median").reindex(TN).round(3).to_string())
    print("\n==== 五 旁证: 市场级序列 (全天) 与 当天上榜票里该参与者出现比例 的秩相关 ====")
    vd = v[v["w"] == I.DAY].assign(share=lambda x: x["K"] / x["N"]).pivot(index="date", columns="目标", values="share")
    print(pd.Series({t_: dm[f"m_{t_}"].corr(vd[t_], method="spearman") for t_ in TN}).round(3).to_dict())


def directions(bags: pd.DataFrame, day: pd.DataFrame, narrow: list[str]) -> None:
    """特征 × 参与者: 控制日线基准量与月份后, 本方特征与「是否在榜」的偏秩相关; 选择段与留出段各算一次。"""
    lst = bags[bags["is_listed"]]
    rows = []
    for seg, sub in (("选择段", lst[lst["month"].isin(SEL)]), ("留出段", lst[lst["month"] >= "2025-01"])):
        if len(sub) < 500:
            continue
        ctrl = np.column_stack([sub[STATE].fillna(sub[STATE].median()).rank().to_numpy(), pd.get_dummies(sub["month"]).to_numpy(dtype=float)])
        res = lambda v: v - ctrl @ np.linalg.lstsq(ctrl, v, rcond=None)[0]
        for f in narrow:
            for g, s in TG:
                x = day.reindex(sub.index)[f"{s}__{f}"]
                ok = x.notna().to_numpy()
                rx = res(np.where(ok, x.rank().to_numpy(), np.nanmean(x.rank())))[ok]
                ry = res(sub[f"has_{g}_{s}"].to_numpy(dtype=float))[ok]
                rows.append({"段": seg, "特征": f, "目标": f"{g}_{s}", "偏秩相关": float(np.corrcoef(rx, ry)[0, 1]), "n": int(ok.sum())})
    d = pd.DataFrame(rows); d.to_csv(OUT / f"{PFX}directions.csv", index=False)
    p = d.pivot_table(index="特征", columns=["段", "目标"], values="偏秩相关").reindex(narrow)
    print("\n==== 六 特征 × 参与者 方向表 (偏秩相关) ====")
    for seg in d["段"].unique():
        print(f"[{seg}]"); print(p[seg][TN].round(3).to_string())
    if d["段"].nunique() == 2:
        a, b = p["选择段"][TN], p["留出段"][TN]
        big = a.abs() > 0.03
        print(f"选择段 |偏秩相关| > 0.03 的 {int(big.sum().sum())} 格里, 留出段同号 {int(((np.sign(a) == np.sign(b)) & big).sum().sum())} 格; 两段的相关 {np.corrcoef(a.to_numpy().ravel(), b.to_numpy().ravel())[0, 1]:.3f}")


def ew_path(bags: pd.DataFrame) -> None:
    """未上榜对照股票的等权日内走势: 每个半小时块末的 (最新成交价 ÷ 昨收 − 1) 的均值。"""
    ctrl = bags[~bags["is_listed"]]
    rows = []
    for d, x in ctrl.groupby(level="date"):
        p = OUT / f"pxh_{MARKET}_{d:%Y%m%d}.parquet"
        if not p.exists():
            continue
        px = pd.read_parquet(p)
        last = px.pivot(index="thscode", columns="blk", values="last_px").reindex(columns=range(8))
        last = last.reindex(index=x["thscode"].to_numpy()) if not GRID else last[last.index.isin(x["thscode"])]   # 第二层没有价格路径: 日内走势只用旧取数覆盖到的那部分对照
        pc = x.set_index("thscode")["prev_close"].reindex(last.index)
        r = last.T.ffill().T.div(pc, axis=0) - 1
        r = r.where(r.notna(), 0.0)                      # 开盘后还没成交的, 记为昨收
        rows.append({"date": d, **{f"r{k}": float(r[k].mean()) for k in range(8)}, "ret_close": float((x["close"] / x["prev_close"] - 1).mean())})
    pd.DataFrame(rows).to_parquet(OUT / f"{PFX}ew.parquet", index=False)


EVENTS = {"2024-02 上旬小微盘踩踏": ("2024-02-01", "2024-02-07"), "2024-09-24 ~ 09-30 政策急涨": ("2024-09-24", "2024-09-30"),
          "2024-10-08 高开": ("2024-10-08", "2024-10-08"), "2024-10-09 ~ 10-17 回落": ("2024-10-09", "2024-10-17"),
          "2025-04-07 关税急跌": ("2025-04-07", "2025-04-07"), "2025-04-08 ~ 04-14 修复": ("2025-04-08", "2025-04-14")}


def review() -> None:
    """市场级序列的历史核对 (只读已有产出): 与样本等权涨跌幅的关系 + 看图之前写下的三段行情。"""
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
    ser = pd.read_parquet(OUT / f"{PFX}series.parquet")
    d = ser[ser["w"] == I.DAY].set_index("date").sort_index()[[f"m_{t}" for t in TN]].rename(columns=lambda c: c[2:])
    ew = pd.read_parquet(OUT / f"{PFX}ew.parquet").set_index("date").sort_index()["ret_close"].reindex(d.index)
    nav = (1 + ew.fillna(0)).cumprod()
    past5, next5 = nav / nav.shift(5) - 1, nav.shift(-5) / nav - 1
    print(f"区间 {d.index[0].date()} ~ {d.index[-1].date()}, {len(d)} 天")
    print("\n==== 一 序列与样本等权涨跌幅的秩相关 (水平对 当日 / 此前 5 日 / 此后 5 日; 逐日变动对当日) ====")
    t = pd.DataFrame({"当日涨跌幅": d.corrwith(ew, method="spearman"), "此前5日": d.corrwith(past5, method="spearman"), "此后5日": d.corrwith(next5, method="spearman"),
                      "逐日变动对当日": d.diff().corrwith(ew, method="spearman"), "当日 |涨跌幅|": d.corrwith(ew.abs(), method="spearman")})
    print(t.round(3).to_string())
    print("\n序列两两之间的秩相关 (水平):"); print(d.corr(method="spearman").round(2).to_string())
    print("\n==== 二 三段行情: 该时段均值在全样本里的分位 (0–100, 越高 = 强度越高), 括号里是相对此前 60 个交易日的标准分 ====")
    pct = d.rank(pct=True) * 100
    base_m, base_s = d.rolling(60, min_periods=30).mean().shift(1), d.rolling(60, min_periods=30).std().shift(1)
    rows = {}
    for name, (a_, b_) in EVENTS.items():
        m = (d.index >= a_) & (d.index <= b_)
        if not m.any():
            continue
        first = np.flatnonzero(m)[0]
        z = (d[m].mean() - base_m.iloc[first]) / base_s.iloc[first]
        rows[f"{name} ({int(m.sum())} 天, 等权 {((1 + ew[m]).prod() - 1) * 100:+.1f}%)"] = [f"{pct[m].mean()[t_]:.0f} ({z[t_]:+.1f})" for t_ in TN]
    print(pd.DataFrame(rows, index=TN).T.to_string())
    print("\n==== 三 分年: 各序列的均值与逐日标准差 ====")
    y = d.groupby(d.index.year).agg(["mean", "std"]).round(2); print(y.to_string())
    print("\n==== 四 最近 60 个交易日 相对 之前全部 的变化 (标准分) ====")
    r, o = d.iloc[-60:], d.iloc[:-60]
    print(((r.mean() - o.mean()) / o.std()).astype(float).round(2).to_dict())
    print("最近 60 天等权累计涨跌幅 %.1f%%; 逐日涨跌幅标准差 最近 %.2f%% 对 之前 %.2f%%" % (((1 + ew.iloc[-60:]).prod() - 1) * 100, ew.iloc[-60:].std() * 100, ew.iloc[:-60].std() * 100))
    big = ew.abs().sort_values(ascending=False).head(12).index.sort_values()
    print("\n==== 五 样本等权涨跌幅绝对值最大的 12 天: 各序列当日的全样本分位 ====")
    print(pd.concat([(ew.loc[big] * 100).round(1).rename("等权涨跌幅%"), pct.loc[big].round(0).astype(int)], axis=1).to_string())


def decomp() -> None:
    """主指标拆回 7 个子指标: 市场级强度 = Σ 系数 × 缩放后的特征, 逐项算每个特征贡献了多少 (未上榜对照股票, 全天, 3 个月度模型平均)。"""
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
    narrow = json.loads((OUT / SELECT_FILE).read_text(encoding="utf-8"))["narrow"]
    bags, wide = load([I.DAY])
    day = wide.xs(I.DAY, level="w")
    months = set(bags["month"].unique())
    parts = []
    for tm in [m for m in test_months(bags) if m >= FIRST_TEST]:
        frames = {lag: Frame(bags, wide, day, tm, lag) for lag in range(3) if all(month_add(tm, -k - lag) in months for k in range(1, TRAIN_MONTHS + 1))}
        ctrl = frames[0].te[~frames[0].te["is_listed"]]
        fw = day.reindex(ctrl.index)
        acc = {}
        for lag, fr in frames.items():
            x = fr.x(ctrl.index, fw)
            for (g, s_), t in zip(TG, TN):
                c = cols(s_, narrow)
                ok = (fw[f"{s_}__n_ord"].to_numpy() >= I.MIN_ORDERS)[:, None]
                acc.setdefault(t, []).append(np.where(ok, x[:, c[NS:]] * lr(fr.xtr[:, c], fr.ytr[t]).coef_[0][NS:], np.nan))
        for t in TN:
            d = pd.DataFrame(np.mean(acc[t], axis=0), columns=narrow); d.insert(0, "date", ctrl["date"].to_numpy()); d.insert(1, "目标", t)
            parts.append(d.groupby(["date", "目标"])[narrow].mean().reset_index())
    con = pd.concat(parts, ignore_index=True); con.to_parquet(OUT / f"{PFX}decomp.parquet", index=False)
    con["合计"] = con[narrow].sum(axis=1)
    rows_l, rows_d, rows_r = {}, {}, {}
    raw = pd.read_parquet(OUT / f"{PFX}feat_series.parquet").set_index("date")
    for t in TN:
        x = con[con["目标"] == t].set_index("date").sort_index()[narrow + ["合计"]]
        rows_l[t] = {f: np.cov(x[f], x["合计"])[0, 1] / x["合计"].var() for f in narrow}
        dx = x.diff().dropna()
        rows_d[t] = {f: np.cov(dx[f], dx["合计"])[0, 1] / dx["合计"].var() for f in narrow}
        side = t.split("_")[1]
        rows_r[t] = {f: x["合计"].corr(raw[f"{side}__{f}"].reindex(x.index), method="spearman") for f in narrow}
    print("==== 一 主指标的波动来自哪个子指标 (各特征贡献项与主指标的协方差 ÷ 主指标方差; 每列加起来 = 1) ====")
    print("[水平]"); print(pd.DataFrame(rows_l).round(2).to_string())
    print("[逐日变动]"); print(pd.DataFrame(rows_d).round(2).to_string())
    print("\n==== 二 主指标与各子指标原始市场均值 (未缩放) 的秩相关 ====")
    print(pd.DataFrame(rows_r).round(2).to_string())
    print("\n==== 三 三段行情里各子指标的贡献 (该时段贡献项均值 − 此前 60 个交易日均值) ====")
    for name, t, a_, b_ in (("2024-02-01~02-07 量化通道卖出", "quant_sell", "2024-02-01", "2024-02-07"), ("2024-09-24~09-30 拉萨系买入", "lasa_buy", "2024-09-24", "2024-09-30"),
                            ("2024-09-24~09-30 量化通道买入", "quant_buy", "2024-09-24", "2024-09-30"), ("2025-04-07~04-08 机构买入", "inst_buy", "2025-04-07", "2025-04-08")):
        x = con[con["目标"] == t].set_index("date").sort_index()
        m = (x.index >= a_) & (x.index <= b_); first = int(np.flatnonzero(m)[0])
        base = x.iloc[max(0, first - 60):first]
        d = (x[m][narrow + ["合计"]].mean() - base[narrow + ["合计"]].mean())
        print(f"{name}: " + ", ".join(f"{k} {v:+.2f}" for k, v in d.items()))
    print("\n==== 四 分年: 各子指标对主指标水平的贡献 (年均值) ====")
    for t in ("inst_buy", "lasa_buy", "quant_buy", "quant_sell"):
        x = con[con["目标"] == t].set_index("date")
        print(f"[{t}]"); print(x.groupby(x.index.year)[narrow + ["合计"]].mean().round(2).to_string())


if __name__ == "__main__":
    configure(*sys.argv[2:4])      # market.py <命令> [市场 SZ|SH] [标签 e10|e11]
    {"select": select, "score": score_all, "review": review, "decomp": decomp}[sys.argv[1]]()
