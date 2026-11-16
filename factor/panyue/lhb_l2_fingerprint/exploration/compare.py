"""非线性组合 / 订单格子可加模型 与现行线性模型的同口径对照 (SPEC §4.16 E12)。

run     逐月滚动 (回看 6 个月, 单模型), 每个检验月、每个目标拟合全部模型, 落四张明细表:
        日度与短时段识别 / 月初台阶用的对照股票日均强度 / 买卖对照 / 可加性核对。按检验月多进程 (fork) 并行。
report  读两市明细, 在深市 2024 年选择段上挑格子模型的口径, 按预先写下的规则出判定。

从项目根运行:
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/compare.py run SZ [进程数]
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/compare.py run SH [进程数]
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/compare.py report
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/e12_<市场>_{auc,jump,contrast,add}.csv
"""

from __future__ import annotations

import os

for _k in ("OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")   # 按月多进程, 每个进程内单线程

import json  # noqa: E402
import multiprocessing as mp  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
import warnings  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import spearmanr  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.neural_network import MLPClassifier  # noqa: E402
from sklearn.preprocessing import QuantileTransformer  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
import cells as C  # noqa: E402
import intraday as I  # noqa: E402
import market as M  # noqa: E402

warnings.filterwarnings("ignore")
OUT = I.OUT
NS = M.NS
SCALE = 0.29          # 格子占比标准化后再乘它, 使同一个 C 的正则强度与「分位数缩放到 ±0.5」的现行特征一致 (均匀分布的标准差)
MIN_POS = 5           # 训练窗内正例或反例不足 5 个的目标, 当月不建模
SIDX = {"buy": 0, "sell": 1}
WINS = [("day", 0)] + [("half", i) for i in range(8)] + [("ten", i) for i in range(24)]
WID = {("day", 0): I.DAY, **{("half", i): 100 + i for i in range(8)}, **{("ten", i): 200 + i for i in range(24)}}
LAYER = {"day": "全天", "half": "30分钟", "ten": "10分钟"}

# 模型名 → (类别, 输入, 逻辑回归的 C)
SPECS = {
    "线性11": ("lin", "qt11", 1.0), "线性29": ("lin", "qt29", 1.0),
    "树11": ("tree", "raw11", None), "树29": ("tree", "raw29", None), "网络29": ("net", "qt29", None),
    "格子_金额": ("lin", "cell_amt", 1.0), "格子_金额_强正则": ("lin", "cell_amt", 0.1),
    "格子_笔数": ("lin", "cell_cnt", 1.0), "格子_笔数_强正则": ("lin", "cell_cnt", 0.1),
    "格子_并用": ("lin", "cell_both", 1.0), "格子_并用_强正则": ("lin", "cell_both", 0.1),
    "格子_金额_分位变换": ("lin", "cell_rank", 1.0),
}
CELL_ADDITIVE = ["格子_金额", "格子_金额_强正则", "格子_笔数", "格子_笔数_强正则", "格子_并用", "格子_并用_强正则"]
JUMP_SKIP = {"格子_金额_分位变换"}     # 不是候选, 不量台阶
G: dict = {}


# ---------------------------------------------------------------- 模型

class Lin:
    def __init__(self, xb, xl, y, c):
        self.m = LogisticRegression(C=c, max_iter=3000).fit(np.hstack([xb, xl]), y)
        self.nb = xb.shape[1]

    def full(self, xb, xl):
        return np.hstack([xb, xl]) @ self.m.coef_[0] + self.m.intercept_[0]

    def intens(self, xl):   # 日线基准量固定在训练中位数 (缩放后 = 0)
        return xl @ self.m.coef_[0][self.nb:] + self.m.intercept_[0]


class Tree:
    def __init__(self, xb, xl, y, c=None):
        import lightgbm as lgb

        self.m = lgb.LGBMClassifier(n_estimators=200, learning_rate=0.05, max_depth=3, num_leaves=8, min_child_samples=40, subsample=0.8, subsample_freq=1,
                                    colsample_bytree=0.8, reg_lambda=1.0, random_state=0, n_jobs=1, verbose=-1).fit(np.hstack([xb, xl]), y)
        self.med = np.nanmedian(xb, axis=0)

    def full(self, xb, xl):
        return self.m.predict(np.hstack([xb, xl]), raw_score=True)

    def intens(self, xl):
        return self.full(np.tile(self.med, (len(xl), 1)), xl)


class Net:
    def __init__(self, xb, xl, y, c=None):
        x = np.hstack([xb, xl])
        self.ms = [MLPClassifier(hidden_layer_sizes=(32, 16), alpha=0.01, early_stopping=True, validation_fraction=0.15, max_iter=500, random_state=k).fit(x, y) for k in range(3)]
        self.nb = xb.shape[1]

    def full(self, xb, xl):
        x = np.hstack([xb, xl])
        p = [np.clip(m.predict_proba(x)[:, 1], 1e-6, 1 - 1e-6) for m in self.ms]
        return np.mean([np.log(q / (1 - q)) for q in p], axis=0)

    def intens(self, xl):
        return self.full(np.zeros((len(xl), self.nb)), xl)


KLASS = {"lin": Lin, "tree": Tree, "net": Net}


# ---------------------------------------------------------------- 数据

def shares(arr: np.ndarray) -> np.ndarray:
    tot = arr.sum(axis=-1, keepdims=True)
    return np.where(tot > 0, arr / np.where(tot > 0, tot, 1), np.nan)


def load_all(market: str) -> None:
    M.configure(market, "e11")
    if os.environ.get("E12_FIRST_DAY"):          # 冒烟用: 只取这一天之后的样本
        M.FIRST_DAY = os.environ["E12_FIRST_DAY"]
    bags, wide = M.load([I.DAY])
    day = wide.xs(I.DAY, level="w")
    bags = bags.copy()
    bags["pos"] = np.arange(len(bags))
    flat = bags[["date", "thscode", "pos", "is_listed"]].reset_index(drop=True)
    listed = flat[flat["is_listed"]]
    lpos = np.full(len(bags), -1)
    lpos[listed["pos"].to_numpy()] = np.arange(len(listed))
    day_n = np.zeros((len(bags), 2, C.NCELL), np.float32); day_a = np.zeros_like(day_n)
    blk_n = np.zeros((len(listed), 2, 24, C.NCELL), np.float32); blk_a = np.zeros_like(blk_n)
    parts, miss = [], []
    for d, sub in flat.groupby("date"):
        ds = d.strftime("%Y%m%d")
        f = C.cell_file(ds, market)
        if not f.exists():
            miss.append(ds); continue
        df = pd.read_parquet(f)
        ri = pd.Series(sub["pos"].to_numpy(), index=sub["thscode"].to_numpy()).reindex(df["thscode"].to_numpy()).to_numpy()
        ok = ~np.isnan(ri)
        ri = ri[ok].astype(int); s = (df["side"].to_numpy()[ok] == "sell").astype(int)
        c, b = df["cell"].to_numpy()[ok].astype(int), df["blk"].to_numpy()[ok].astype(int)
        n, a = df["n"].to_numpy()[ok].astype(np.float32), df["amt"].to_numpy()[ok].astype(np.float32)
        np.add.at(day_n, (ri, s, c), n); np.add.at(day_a, (ri, s, c), a)
        li = lpos[ri]; k = li >= 0
        blk_n[li[k], s[k], b[k], c[k]] = n[k]; blk_a[li[k], s[k], b[k], c[k]] = a[k]
        # 短时段的时段特征 (只留上榜票)
        w = pd.read_parquet(I.win_file(ds, market), filters=[("w", "in", I.HALF + I.TEN)])
        parts.append(w[w["thscode"].isin(set(sub.loc[sub["is_listed"], "thscode"]))])
    assert not miss, f"格子表缺 {len(miss)} 天: {miss[:5]}"
    w = pd.concat(parts, ignore_index=True)
    w.loc[w["n_ord"] < I.MIN_ORDERS, I.FEATS] = np.nan
    w.loc[w["n_can"] < I.MIN_CANCELS, sorted(I.CANCEL_BASED)] = np.nan
    ws = w.pivot(index=["date", "thscode", "w"], columns="side", values=I.FEATS + ["n_ord"])
    ws.columns = [f"{s}__{c}" for c, s in ws.columns]
    ws = ws.astype(np.float32).sort_index()
    short = {wid: ws.xs(wid, level="w") for wid in I.HALF + I.TEN}
    narrow = json.loads((OUT / M.SELECT_FILE).read_text(encoding="utf-8"))["narrow"]
    G.update(market=market, bags=bags, wide=wide, day=day, short=short, lpos=lpos, day_n=day_n, day_a=day_a, blk_n=blk_n, blk_a=blk_a,
             months=set(bags["month"].unique()), narrow=narrow)
    print(f"{market}: 票-日 {len(bags)} (上榜 {len(listed)}); 窄口集 {len(narrow)} 个; 格子表与短时段特征载入完成", flush=True)


def swap(feats: pd.DataFrame) -> pd.DataFrame:
    """买卖两侧的列对调 (买卖对照: 把对侧委托当本侧委托喂给本侧模型)。"""
    return feats.rename(columns=lambda c: ("sell__" + c[5:]) if c.startswith("buy__") else ("buy__" + c[6:]))


class Prep:
    """一个 (训练窗, 方向) 的全部输入: 训练矩阵 + 把任意一批检验行 / 任意时段 / 任意读取方向转成各模型的输入。"""

    def __init__(self, f: M.Frame, side: str, cache: dict):
        self.f, self.side, self.cache = f, side, cache
        self.fl = {"11": G["narrow"], "29": list(I.FEATS)}
        tr = f.tr
        self.trpos = tr["pos"].to_numpy()
        raw = G["day"].reindex(tr.index)
        self.raw_b = tr[M.STATE].to_numpy(dtype=float)
        self.raw_l = {k: raw[[f"{side}__{x}" for x in v]].to_numpy(dtype=float) for k, v in self.fl.items()}
        si = SIDX[side]
        n, a = G["day_n"][self.trpos, si], G["day_a"][self.trpos, si]
        ok = n.sum(1) >= I.MIN_ORDERS
        self.sc = {}
        for key, arr in (("amt", a), ("cnt", n)):
            sh = shares(arr)[ok]
            mu, sd = sh.mean(0), sh.std(0)
            self.sc[key] = (mu, np.where(sd > 0, sd, np.inf))
        self.qt_cell = QuantileTransformer(n_quantiles=min(200, int(ok.sum())), output_distribution="uniform", random_state=0).fit(shares(a)[ok])
        self.tr_cell = self._cell(n, a)

    def _cell(self, n: np.ndarray, a: np.ndarray) -> dict:
        ok = n.sum(1) >= I.MIN_ORDERS
        out = {"valid": ok}
        for key, arr in (("amt", a), ("cnt", n)):
            mu, sd = self.sc[key]
            out[key] = np.where(ok[:, None], np.nan_to_num((shares(arr) - mu) / sd * SCALE), 0.0)
        out["both"] = np.hstack([out["amt"], out["cnt"]])
        out["rank"] = np.where(ok[:, None], self.qt_cell.transform(np.nan_to_num(shares(a))) - 0.5, 0.0)
        return out

    def train(self, kind: str):
        f, s = self.f, self.side
        if kind.startswith("qt"):
            return f.xtr[:, :NS], f.xtr[:, [M.FIDX[f"{s}__{x}"] for x in self.fl[kind[2:]]]]
        if kind.startswith("raw"):
            return self.raw_b, self.raw_l[kind[3:]]
        return f.xtr[:, :NS], self.tr_cell[kind[5:]]

    def _feat(self, rows: pd.DataFrame, rk: str, win: tuple, read: str):
        """时段特征: (分位数缩放后的全矩阵, 对齐的原始特征表)。按 (训练窗, 行集, 时段, 是否对调) 缓存, 与目标无关。"""
        key = (id(self.f), rk, win, read != self.side, "feat")
        if key not in self.cache:
            src = G["day"] if win[0] == "day" else G["short"][WID[win]]
            feats = src.reindex(rows.index)
            if read != self.side:
                feats = swap(feats)
            self.cache[key] = (self.f.x(rows.index, feats), feats)
        return self.cache[key]

    def _cells(self, rows: pd.DataFrame, win: tuple, read: str):
        pos, ri = rows["pos"].to_numpy(), SIDX[read]
        if win[0] == "day":
            return G["day_n"][pos, ri], G["day_a"][pos, ri]
        li = G["lpos"][pos]
        assert (li >= 0).all(), "短时段的格子只对上榜票保留"
        if win[0] == "half":
            return G["blk_n"][li, ri, 3 * win[1]:3 * win[1] + 3].sum(1), G["blk_a"][li, ri, 3 * win[1]:3 * win[1] + 3].sum(1)
        return G["blk_n"][li, ri, win[1]], G["blk_a"][li, ri, win[1]]

    def test(self, kind: str, rows: pd.DataFrame, rk: str, win: tuple, read: str):
        """→ (基准量输入, 委托特征输入, 是否可打分)。read = 读哪一侧的委托 (默认本侧; 买卖对照时读对侧)。"""
        s = self.side
        x, feats = self._feat(rows, rk, win, read)
        valid = feats[f"{s}__n_ord"].to_numpy() >= I.MIN_ORDERS
        if kind.startswith("qt"):
            return x[:, :NS], x[:, [M.FIDX[f"{s}__{c}"] for c in self.fl[kind[2:]]]], valid
        if kind.startswith("raw"):
            return rows[M.STATE].to_numpy(dtype=float), feats[[f"{s}__{c}" for c in self.fl[kind[3:]]]].to_numpy(dtype=float), valid
        key = (id(self.f), s, rk, win, read, "cell")
        if key not in self.cache:
            self.cache[key] = self._cell(*self._cells(rows, win, read))
        c = self.cache[key]
        return x[:, :NS], c[kind[5:]], c["valid"]


# ---------------------------------------------------------------- 一个检验月

def job(tm: str) -> dict:
    t0 = time.time()
    bags, day, months = G["bags"], G["day"], G["months"]
    out = {"auc": [], "jump": [], "contrast": [], "add": []}
    frames = {0: M.Frame(bags, G["wide"], day, tm, 0)}
    if all(M.month_add(tm, -k - 1) in months for k in range(1, M.TRAIN_MONTHS + 1)):
        frames[1] = M.Frame(bags, G["wide"], day, tm, 1)
    te = frames[0].te
    tl, tc = te[te["is_listed"]], te[~te["is_listed"]]
    cache: dict = {}
    for (g, s), t in zip(M.TG, M.TN):
        other = "sell" if s == "buy" else "buy"
        preps, models = {}, {}
        for lag, f in frames.items():
            y = f.ytr[t]
            if y.sum() < MIN_POS or len(y) - y.sum() < MIN_POS:
                continue
            preps[lag] = Prep(f, s, cache)
            models[lag] = {}
            for name, (klass, kind, c) in SPECS.items():
                if lag == 1 and name in JUMP_SKIP:
                    continue
                try:
                    models[lag][name] = KLASS[klass](*preps[lag].train(kind), y, c)
                except Exception as e:   # 个别模型在个别月份拟合失败 (正例太少等), 记空不拖垮整月
                    print(f"{tm} {t} {name} 滞后 {lag} 拟合失败: {type(e).__name__} {str(e)[:120]}", flush=True)
        if 0 not in models:
            continue
        p0, yte = preps[0], tl[f"has_{t}"].to_numpy()
        # ①② 日度与短时段识别
        acc = {(name, lay): [] for name in models[0] for lay in LAYER}
        dayz = {}
        for win in WINS:
            for name, m in models[0].items():
                xb, xl, ok = p0.test(SPECS[name][1], tl, "L", win, s)
                full, z = np.where(ok, m.full(xb, xl), np.nan), np.where(ok, m.intens(xl), np.nan)
                acc[(name, win[0])].append((M.auc(yte, full), M.auc(yte, z), int(ok.sum())))
                if win[0] == "day":
                    dayz[name] = (full, z)
        for (name, lay), v in acc.items():
            v = np.array(v, dtype=float)
            out["auc"].append({"检验月": tm, "目标": t, "模型": name, "层": LAYER[lay], "AUC_完整": np.nanmean(v[:, 0]), "AUC_强度": np.nanmean(v[:, 1]),
                               "可打分票数": v[:, 2].mean(), "上榜票数": len(yte), "进榜率": float(yte.mean())})
        # ③ 月初台阶: 对照股票的全天强度日均, 当月模型与上月模型各一条
        for lag, ms in models.items():
            for name, m in ms.items():
                _, xl, ok = preps[lag].test(SPECS[name][1], tc, "C", ("day", 0), s)
                z = pd.Series(np.where(ok, m.intens(xl), np.nan)).groupby(tc["date"].to_numpy()).mean()
                out["jump"] += [{"检验月": tm, "date": d, "目标": t, "模型": name, "滞后": lag, "强度": float(v)} for d, v in z.items()]
        # ④ 买卖对照: 本侧模型给本侧委托与对侧委托分别打分
        only = (tl[f"has_{g}_{s}"].to_numpy() == 1) & (tl[f"has_{g}_{other}"].to_numpy() == 0)
        none = (tl[f"has_{g}_{s}"].to_numpy() == 0) & (tl[f"has_{g}_{other}"].to_numpy() == 0)
        for name, m in models[0].items():
            xb, xl, ok2 = p0.test(SPECS[name][1], tl, "L", ("day", 0), other)
            cross = m.full(xb, xl)
            okb = ok2 & np.isfinite(dayz[name][0])
            win_ = dayz[name][0] > cross
            out["contrast"].append({"检验月": tm, "目标": t, "模型": name, "只进本侧_票数": int((only & okb).sum()), "只进本侧_本侧更高": int((only & okb & win_).sum()),
                                    "两侧都没进_票数": int((none & okb).sum()), "两侧都没进_本侧更高": int((none & okb & win_).sum())})
        # ⑤ 可加性: 各 10 分钟时段强度的加权平均 对 全天强度
        li, si = G["lpos"][tl["pos"].to_numpy()], SIDX[s]
        for name, key, arr in (("格子_金额", "amt", G["blk_a"]), ("格子_笔数", "cnt", G["blk_n"])):
            if name not in models[0]:
                continue
            m, (mu, sd) = models[0][name], p0.sc[key]
            tot = arr[li, si].sum(-1)                                  # (票, 24)
            wgt = tot / np.where(tot.sum(1, keepdims=True) > 0, tot.sum(1, keepdims=True), 1)
            zb = np.stack([m.intens(np.nan_to_num((shares(arr[li, si, b]) - mu) / sd * SCALE)) for b in range(24)], axis=1)
            dz = m.intens(np.nan_to_num((shares(arr[li, si].sum(1)) - mu) / sd * SCALE))
            has = tot.sum(1) > 0
            out["add"].append({"检验月": tm, "目标": t, "模型": name, "指标": "加权平均与全天强度的最大绝对差", "值": float(np.abs((wgt * zb).sum(1) - dz)[has].max()),
                               "强度的标准差": float(dz[has].std())})
        if "线性11" in models[0]:
            m = models[0]["线性11"]
            tot = G["blk_a"][li, si].sum(-1)
            zs = []
            for b in range(24):
                _, xl, ok = p0.test("qt11", tl, "L", ("ten", b), s)
                zs.append(np.where(ok, m.intens(xl), np.nan))
            zs = np.stack(zs, axis=1)
            wv = np.where(np.isfinite(zs), tot, 0.0)
            agg = np.nansum(wv * np.nan_to_num(zs), axis=1) / np.where(wv.sum(1) > 0, wv.sum(1), np.nan)
            dz = dayz["线性11"][1]
            j = np.isfinite(agg) & np.isfinite(dz)
            if j.sum() > 20:
                out["add"].append({"检验月": tm, "目标": t, "模型": "线性11", "指标": "加权平均与全天强度的秩相关", "值": float(spearmanr(agg[j], dz[j])[0]),
                                   "强度的标准差": float(np.abs(agg[j] - dz[j]).mean() / dz[j].std())})
    print(f"{tm} 完成: 上榜 {len(tl)} / 对照 {len(tc)}, {time.time() - t0:.0f} 秒", flush=True)
    return out


def run(market: str, procs: int) -> None:
    load_all(market)
    months = [m for m in M.test_months(G["bags"]) if m >= M.FIRST_TEST]
    print(f"检验月 {len(months)} 个: {months[0]} ~ {months[-1]}; 进程 {procs}", flush=True)
    with mp.get_context("fork").Pool(procs) as pool:
        res = pool.map(job, months, chunksize=1)
    for k in ("auc", "jump", "contrast", "add"):
        pd.DataFrame([r for o in res for r in o[k]]).to_csv(OUT / f"e12_{market}_{k}{'_smoke' if os.environ.get('E12_FIRST_DAY') else ''}.csv", index=False)
    print("明细已写出", flush=True)


# ---------------------------------------------------------------- 判定

def seg(m: pd.Series) -> pd.Series:
    return pd.Series(np.where(m < "2024-01", "2024年之前", np.where(m < "2025-01", "选择段2024", "留出段2025起")), index=m.index)


def tstat(x: pd.Series) -> float:
    x = x.dropna()
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 and x.std(ddof=1) > 0 else np.nan


def report() -> None:
    pd.set_option("display.width", 320); pd.set_option("display.max_columns", 60); pd.set_option("display.max_rows", 200)
    a = pd.concat([pd.read_csv(OUT / f"e12_{mk}_auc.csv").assign(市场=mk) for mk in ("SZ", "SH") if (OUT / f"e12_{mk}_auc.csv").exists()], ignore_index=True)
    a["段"] = seg(a["检验月"])
    d = a[a["层"] == "全天"]
    # 格子模型的口径: 只在深市 2024 年选择段上挑
    pick = d[(d["市场"] == "SZ") & (d["段"] == "选择段2024") & d["模型"].isin(CELL_ADDITIVE)].groupby("模型")["AUC_完整"].mean().sort_values(ascending=False)
    best = pick.index[0]
    print("==== 零 格子模型的口径 (深市 2024 年选择段, 日度平均 AUC) ===="); print(pick.round(4).to_string()); print(f"⇒ 选中: {best}\n")
    show = ["线性11", "线性29", "树11", "树29", "网络29", best, "格子_金额_分位变换"]
    clean = ((a["市场"] == "SH") | ((a["市场"] == "SZ") & (a["段"] == "2024年之前")))
    a["块"] = np.where(a["市场"] == "SH", "沪市全部", "深市" + a["段"])

    print("==== 一 日度识别 (上榜票-日样本外 AUC, 完整模型, 逐月逐目标平均) ====")
    t = d[d["模型"].isin(show)].assign(块=a.loc[d.index, "块"]).pivot_table(index="块", columns="模型", values="AUC_完整", aggfunc="mean")[show]
    print(t.round(4).to_string())
    for mk, sub in d[d["模型"].isin(show)].groupby("市场"):
        hs = sub[sub["段"] == "留出段2025起"] if mk == "SZ" else sub
        print(f"\n[{mk} {'留出段' if mk == 'SZ' else '全部'}] 分目标:"); print(hs.pivot_table(index="目标", columns="模型", values="AUC_完整", aggfunc="mean")[show].reindex(M.TN).round(3).to_string())

    def versus(x: str, base: str, frame: pd.DataFrame, col: str = "AUC_完整") -> tuple[float, int, float]:
        p = frame[frame["模型"].isin([x, base])].pivot_table(index=["市场", "检验月", "目标"], columns="模型", values=col)
        diff = p[x] - p[base]
        return float(diff.mean()), int((diff.groupby(level="目标").mean() > 0).sum()), tstat(diff.groupby(level=["市场", "检验月"]).mean())

    hold = d[(d["市场"] == "SZ") & (d["段"] == "留出段2025起")]
    cl = d[clean.loc[d.index]]
    print("\n==== 二 判定: 非线性组合 (门槛: 留出段 +0.010 且 ≥6 个目标更高, 且干净数据上平均更高) ====")
    for x, base in (("树11", "线性11"), ("树29", "线性29"), ("网络29", "线性29")):
        h, c = versus(x, base, hold), versus(x, base, cl)
        okk = h[0] >= 0.010 and h[1] >= 6 and c[0] > 0
        print(f"{x} 对 {base}: 留出段 {h[0]:+.4f} (更高的目标 {h[1]}/8, 月度 t {h[2]:.1f}); 干净数据 {c[0]:+.4f} ({c[1]}/8, t {c[2]:.1f}) ⇒ {'有实质增益' if okk else '维持线性'}")

    print("\n==== 三 短时段识别 (日度训练的模型原样套到单个时段; 逐时段 AUC 再平均) ====")
    for lay in ("30分钟", "10分钟"):
        s_ = a[(a["层"] == lay) & a["模型"].isin(show)]
        print(f"[{lay}] 完整模型:"); print(s_.pivot_table(index="块", columns="模型", values="AUC_完整", aggfunc="mean")[show].round(4).to_string())
        print(f"[{lay}] 只看强度 (基准量固定):"); print(s_.pivot_table(index="块", columns="模型", values="AUC_强度", aggfunc="mean")[show].round(4).to_string())
    ten = a[a["层"] == "10分钟"]
    print("\n10 分钟层 分目标 (深市留出段):")
    print(ten[(ten["市场"] == "SZ") & (ten["段"] == "留出段2025起") & ten["模型"].isin(show)].pivot_table(index="目标", columns="模型", values="AUC_完整", aggfunc="mean")[show].reindex(M.TN).round(3).to_string())

    print("\n==== 四 月初台阶 (每月头 5 个交易日 |当月模型 − 上月模型| 的中位数, 取各月中位; ÷ 当月模型拼接序列逐日变动的标准差) ====")
    rows = []
    for mk in ("SZ", "SH"):
        if not (OUT / f"e12_{mk}_jump.csv").exists():
            continue
        j = pd.read_csv(OUT / f"e12_{mk}_jump.csv")
        j = j[j["模型"].isin(show)]
        p = j.pivot_table(index=["模型", "目标", "检验月", "date"], columns="滞后", values="强度").sort_index()
        for (name, t_), sub in p.groupby(level=["模型", "目标"]):
            sub = sub.droplevel(["模型", "目标"])
            both = sub.dropna()
            step = both.groupby(level="检验月").apply(lambda x: (x[0] - x[1]).abs().iloc[:5].median()).median() if len(both) else np.nan
            rows.append({"市场": mk, "模型": name, "目标": t_, "比值": step / sub[0].diff().std()})
    jr = pd.DataFrame(rows)
    sj = [m for m in show if m not in JUMP_SKIP]
    print(jr.pivot_table(index=["市场", "目标"], columns="模型", values="比值")[sj].round(2).to_string())
    print("比值 > 0.5 的序列数:"); print(jr.assign(big=jr["比值"] > 0.5).pivot_table(index="市场", columns="模型", values="big", aggfunc="sum")[sj].to_string())
    print("比值中位数:"); print(jr.pivot_table(index="市场", columns="模型", values="比值", aggfunc="median")[sj].round(2).to_string())

    print("\n==== 五 买卖对照 (「本侧委托得分高于对侧」的比例: 只进本侧的票 − 两侧都没进的票) ====")
    c = pd.concat([pd.read_csv(OUT / f"e12_{mk}_contrast.csv").assign(市场=mk) for mk in ("SZ", "SH") if (OUT / f"e12_{mk}_contrast.csv").exists()], ignore_index=True)
    c = c[c["模型"].isin(show)].groupby(["市场", "目标", "模型"])[["只进本侧_票数", "只进本侧_本侧更高", "两侧都没进_票数", "两侧都没进_本侧更高"]].sum()
    c["差"] = c["只进本侧_本侧更高"] / c["只进本侧_票数"] - c["两侧都没进_本侧更高"] / c["两侧都没进_票数"]
    print(c["差"].unstack("模型")[show].round(3).to_string())
    print("各模型平均:"); print(c["差"].unstack("模型")[show].groupby(level="市场").mean().round(3).to_string())
    print("只进本侧的票数:", c["只进本侧_票数"].unstack("模型")["线性11"].to_dict())

    print("\n==== 六 可加性 ====")
    ad = pd.concat([pd.read_csv(OUT / f"e12_{mk}_add.csv").assign(市场=mk) for mk in ("SZ", "SH") if (OUT / f"e12_{mk}_add.csv").exists()], ignore_index=True)
    print(ad.groupby(["市场", "模型", "指标"]).agg(值_均值=("值", "mean"), 值_最大=("值", "max"), 值_最小=("值", "min"), 参照=("强度的标准差", "mean")).round(6).to_string())
    print("(线性11 的「参照」列 = 加权平均与全天强度的平均绝对差 ÷ 全天强度标准差; 格子模型的 = 全天强度的标准差)")

    print(f"\n==== 七 判定: 格子可加模型 ({best}) 对 线性11 ====")
    h = versus(best, "线性11", hold)
    t10h = versus(best, "线性11", ten[(ten["市场"] == "SZ") & (ten["段"] == "留出段2025起")])
    t10c = versus(best, "线性11", ten[clean.loc[ten.index]])
    cm = c["差"].unstack("模型")
    cdiff = float((cm[best] - cm["线性11"]).mean())
    ca, cb, cc = h[0] >= -0.005, t10h[0] >= 0.010, cdiff >= 0
    print(f"(a) 日度留出段 {h[0]:+.4f} ({h[1]}/8, t {h[2]:.1f}), 门槛 ≥ −0.005 ⇒ {'过' if ca else '不过'}; 干净数据 {versus(best, '线性11', cl)[0]:+.4f}")
    print(f"(b) 10 分钟留出段 {t10h[0]:+.4f} ({t10h[1]}/8, t {t10h[2]:.1f}), 门槛 ≥ +0.010 ⇒ {'过' if cb else '不过'}; 干净数据 {t10c[0]:+.4f} ({t10c[1]}/8, t {t10c[2]:.1f})")
    print(f"(c) 买卖对照 平均差 {cdiff:+.3f}, 门槛 ≥ 0 ⇒ {'过' if cc else '不过'}")
    print("⇒ " + ("三条都过: 采用为分时强度的引擎" if ca and cb and cc else "只过 (b): 日度用现行、分时用格子, 交用户裁定" if cb else "(b) 不过: 判负 —— 格子并不比汇总统计更适合短时段"))


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 6)
    elif sys.argv[1] == "report":
        report()
