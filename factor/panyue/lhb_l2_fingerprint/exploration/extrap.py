"""外推到非上榜日的验证 (SPEC §4.10, E6)。

打分  检验月 M 的模型只用 M 之前 3 个月的上榜票-日训练, 给 M 月全部票-日 (上榜 + 非上榜对照) 打分; 两套: 只用状态 / 状态 + E4 的 58 个特征。
A     沪深股通真值检验: 深股通逐日持股变动 (到 2024-08-16) → 净买入占成交额; 先在上榜日对账, 再看非上榜日上打分能否分出大额净买入 / 净卖出。
B     同一只股票内部的区分力 (只用上榜日): 打分是「当日状态」还是「股票属性」。
C     相邻日一致性: 非上榜对照恰好是某次上榜的前 / 后一交易日时, 用它的打分去分相邻上榜日的席位标签 (描述)。
D     分布描述: 非上榜日特征落在训练范围之外的比例; 打分分布对比。

输入: logs/runs/lhb_l2_trial/{bags.parquet, e2_base.parquet, e2_f9f10.parquet, dims_<日>.parquet, dims2_<日>.parquet, snapshot_2024/e4_kept.csv}
      + matrix ricequant_cn_eq_stock_connect_1d_shares_holding
从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/extrap.py            # 打分 + A B C D
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/extrap.py --tests    # 只重跑检验 (打分已缓存)
E     事后补充: 方向相关是不是沪深股通特有的 (三类席位对比); 相邻日一致性随相隔天数的衰减。
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/{e6_scores.parquet, e6_connect_monthly.csv, e6_within_stock.csv, e6_adjacent.csv, e6_distance.csv}
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata, spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import QuantileTransformer

sys.path.insert(0, str(Path(__file__).parent))
import dims_eval as D  # noqa: E402
import features as F  # noqa: E402
import rolling as R  # noqa: E402
import screen as S  # noqa: E402

warnings.filterwarnings("ignore")
OUT = F.OUT
SNAP = OUT / "snapshot_2024"
STATE = list(R.STATE)
GROUPS = ("inst", "lasa", "connect")
TG6 = [f"{g}_{s}" for g in GROUPS for s in ("buy", "sell")]
CONNECT_LAST_DAILY = pd.Timestamp("2024-08-16")     # 深股通逐日持股披露的最后一天
N_BOOT = 1000
SEED = 20261114


def tline(x: pd.Series, ref: float = 0.0) -> str:
    x = x.dropna()
    return f"{x.mean():.3f} (t {S.tstat(x - ref):.1f}, n {len(x)})"


# ------------------------------------------------------------------ 打分
def score() -> pd.DataFrame:
    kept = pd.read_csv(SNAP / "e4_kept.csv")
    kcols = STATE + [c for f in kept.loc[kept["保留"], "特征"] for c in S.cols_of(f)]
    extra = D.load_dims().merge(S.load_dims2(), on=["date", "thscode"], how="inner")
    bags = pd.read_parquet(OUT / "bags.parquet")
    months = sorted(bags["month"].unique())
    test_months = [m for m in months if all(R.month_add(m, -k) in months for k in range(1, R.TRAIN_MONTHS + 1))]
    parts, shift = [], []
    for tm in test_months:
        tr_m = [R.month_add(tm, -k) for k in range(1, R.TRAIN_MONTHS + 1)]
        d = bags[bags["month"].isin(tr_m + [tm])].merge(R.wide_features(tm), on=["date", "thscode"], how="left").merge(extra, on=["date", "thscode"], how="left")
        d = R.labels(d)
        tr, te = d[d["is_listed"] & d["month"].isin(tr_m)], d[d["month"] == tm].copy()
        med = tr[kcols].median().fillna(0.0)
        qt = QuantileTransformer(n_quantiles=min(200, len(tr)), output_distribution="uniform", random_state=0)
        xtr = qt.fit_transform(tr[kcols].fillna(med).to_numpy(dtype=float)) - 0.5
        xte = qt.transform(te[kcols].fillna(med).to_numpy(dtype=float)) - 0.5
        ns = len(STATE)
        for t in TG6:
            y = tr[f"has_{t}"].to_numpy()
            te[f"k_{t}"] = LogisticRegression(C=1.0, max_iter=3000).fit(xtr, y).predict_proba(xte)[:, 1]
            te[f"s_{t}"] = LogisticRegression(C=1.0, max_iter=3000).fit(xtr[:, :ns], y).predict_proba(xte[:, :ns])[:, 1]
        # 非上榜日的特征有多少落在训练窗上榜日的取值范围之外 (分位数变换会把它们压到边界上)
        lo, hi = tr[kcols].min(), tr[kcols].max()
        for lab, sub in (("非上榜", te[~te["is_listed"]]), ("上榜", te[te["is_listed"]])):
            v = sub[kcols]
            shift.append({"检验月": tm, "样本": lab, "状态量越界占比": float(((v[STATE] < lo[STATE]) | (v[STATE] > hi[STATE])).to_numpy().mean()),
                          "订单特征越界占比": float(((v[kcols[ns:]] < lo[kcols[ns:]]) | (v[kcols[ns:]] > hi[kcols[ns:]])).to_numpy().mean())})
        keep = ["date", "symbol", "thscode", "month", "is_listed", "close", "turnover_amt", "share_connect_buy", "share_connect_sell"] + STATE \
            + [f"has_{t}" for t in TG6] + [f"k_{t}" for t in TG6] + [f"s_{t}" for t in TG6]
        parts.append(te[keep])
        print(f"打分 {tm}: 训练上榜 {len(tr)}, 检验 上榜 {int(te['is_listed'].sum())} / 非上榜 {int((~te['is_listed']).sum())}", flush=True)
    sc = pd.concat(parts, ignore_index=True)
    sc.to_parquet(OUT / "e6_scores.parquet", index=False)
    pd.DataFrame(shift).to_csv(OUT / "e6_shift.csv", index=False)
    return sc


# ------------------------------------------------------------------ A 沪深股通真值
def connect_truth(sc: pd.DataFrame) -> pd.DataFrame:
    from quant_core.matrix import MatrixAdapter

    days = pd.DatetimeIndex(sorted(pd.read_parquet(OUT / "bags.parquet", columns=["date"])["date"].unique()))
    h = MatrixAdapter().get_matrix("ricequant_cn_eq_stock_connect_1d_shares_holding", start="2023-06-01", end="2024-08-31")
    h.index = pd.to_datetime(h.index.get_level_values(0))
    h = h[~h.index.duplicated(keep="last")]
    h = h.reindex(days[days <= CONNECT_LAST_DAILY])          # 只留 A 股交易日 (持股表里还有港股单边开市的日子)
    dh = h.diff()
    dh_next = dh.shift(-1)
    long0 = dh.stack(dropna=True).rename("dh0").reset_index().rename(columns={"level_0": "date", "level_1": "symbol"})
    long1 = dh_next.stack(dropna=True).rename("dh1").reset_index().rename(columns={"level_0": "date", "level_1": "symbol"})
    long0.columns = ["date", "symbol", "dh0"]; long1.columns = ["date", "symbol", "dh1"]
    sc = sc.merge(long0, on=["date", "symbol"], how="left").merge(long1, on=["date", "symbol"], how="left")
    for k in ("0", "1"):
        nb = sc[f"dh{k}"] * sc["close"] / sc["turnover_amt"]
        sc[f"nb{k}"] = nb.where(nb.abs() <= 1.0)             # 送转股等会让持股数机械跳变, 占成交额超过 1 的不可能是交易
    return sc


def part_a(sc: pd.DataFrame) -> None:
    sc = connect_truth(sc)
    print("\n==== A 沪深股通真值检验 ====")
    lst = sc[sc["is_listed"] & sc["nb0"].notna()]
    only_b = lst[(lst["has_connect_buy"] == 1) & (lst["has_connect_sell"] == 0)]
    only_s = lst[(lst["has_connect_buy"] == 0) & (lst["has_connect_sell"] == 1)]
    both = pd.concat([only_b.assign(y=1), only_s.assign(y=0)])
    net_seat = lst["share_connect_buy"].fillna(0) - lst["share_connect_sell"].fillna(0)
    any_c = (lst["has_connect_buy"] + lst["has_connect_sell"]) > 0
    print(f"1 对账 (上榜票-日, 有深股通持股 {len(lst)} 个; 只在买入榜 {len(only_b)}, 只在卖出榜 {len(only_s)}):")
    res = {}
    for k, name in (("0", "当日对齐"), ("1", "次日对齐")):
        b2 = both.dropna(subset=[f"nb{k}"])
        res[k] = roc_auc_score(b2["y"], b2[f"nb{k}"])
        rho = spearmanr(net_seat[any_c], lst.loc[any_c, f"nb{k}"], nan_policy="omit").correlation
        print(f"  {name}: 用净买入占比分「只在买入榜 / 只在卖出榜」AUC {res[k]:.3f}; 与榜上披露的净额占比 秩相关 {rho:.3f}; "
              f"只在买入榜时净买入中位 {only_b[f'nb{k}'].median():+.4f}, 只在卖出榜时 {only_s[f'nb{k}'].median():+.4f}")
    k = max(res, key=res.get)
    print(f"  → 采用 {'当日' if k == '0' else '次日'}对齐 (AUC {res[k]:.3f}); 预设门槛 0.8 {'达到' if res[k] >= 0.8 else '未达到 —— 真值不可用, 停'}")
    if res[k] < 0.8:
        return
    sc["nb"] = sc[f"nb{k}"]

    non = sc[~sc["is_listed"] & sc["nb"].notna()].copy()
    print(f"\n2 外推: 非上榜且有深股通持股的票-日 {len(non)} 个, {non['month'].nunique()} 个检验月, {non['symbol'].nunique()} 只股票; "
          f"净买入占比分位 10% {non['nb'].quantile(.1):+.4f} / 50% {non['nb'].median():+.4f} / 90% {non['nb'].quantile(.9):+.4f}")
    rows = []
    for (lab, sub) in (("非上榜", non), ("上榜", sc[sc["is_listed"] & sc["nb"].notna()])):
        for tm, g in sub.groupby("month"):
            if len(g) < 80:
                continue
            hi = (g["nb"] >= g["nb"].quantile(0.9)).astype(int); lo = (g["nb"] <= g["nb"].quantile(0.1)).astype(int)
            rec = {"样本": lab, "检验月": tm, "n": len(g)}
            for m, name in (("k", "加特征"), ("s", "只状态")):
                rec[f"买AUC_{name}"] = roc_auc_score(hi, g[f"{m}_connect_buy"])
                rec[f"卖AUC_{name}"] = roc_auc_score(lo, g[f"{m}_connect_sell"])
                rec[f"方向秩相关_{name}"] = spearmanr(g[f"{m}_connect_buy"] - g[f"{m}_connect_sell"], g["nb"]).correlation
                rec[f"强度秩相关_{name}"] = spearmanr(g[f"{m}_connect_buy"] + g[f"{m}_connect_sell"], g["nb"].abs()).correlation
            rows.append(rec)
    m = pd.DataFrame(rows)
    m.to_csv(OUT / "e6_connect_monthly.csv", index=False)
    for lab in ("非上榜", "上榜"):
        g = m[m["样本"] == lab]
        print(f"  [{lab}日, {len(g)} 个月, 每月平均 {g['n'].mean():.0f} 个票-日]")
        for side in ("买", "卖"):
            a, b = g[f"{side}AUC_加特征"], g[f"{side}AUC_只状态"]
            print(f"    大额净{side}{'入' if side == '买' else '出'} AUC: 状态+58 个 {tline(a, 0.5)} | 只用状态 {tline(b, 0.5)} | 增量 {tline(a - b)}  为正 {int((a > b).sum())}/{len(g)}")
        for kind in ("方向", "强度"):
            a, b = g[f"{kind}秩相关_加特征"], g[f"{kind}秩相关_只状态"]
            print(f"    {kind}秩相关: 状态+58 个 {tline(a)} | 只用状态 {tline(b)} | 增量 {tline(a - b)}")
    g = m[m["样本"] == "非上榜"]
    ok_level = all(S.tstat(g[f"{s}AUC_加特征"] - 0.5) > 2 and g[f"{s}AUC_加特征"].mean() > 0.5 for s in ("买", "卖"))
    ok_inc = any(S.tstat(g[f"{s}AUC_加特征"] - g[f"{s}AUC_只状态"]) > 2 for s in ("买", "卖"))
    print(f"  预设判定: 两侧 AUC 都显著高于 0.5 → {'是' if ok_level else '否'}; 至少一侧显著高于只用状态 → {'是' if ok_inc else '否'}  ⇒ {'通过' if ok_level and ok_inc else '判负'}")
    print("\n  逐月 (非上榜日):"); print(g.drop(columns="样本").round(3).to_string(index=False))

    # 去掉股票固定效应: 打分与真值都减去该股票自己的均值 (至少 5 个非上榜观测), 按股票重抽样给区间
    cnt = non.groupby("symbol")["nb"].transform("size")
    w = non[cnt >= 5].copy()
    w["dir_k"] = w["k_connect_buy"] - w["k_connect_sell"]; w["dir_s"] = w["s_connect_buy"] - w["s_connect_sell"]
    w["int_k"] = w["k_connect_buy"] + w["k_connect_sell"]; w["int_s"] = w["s_connect_buy"] + w["s_connect_sell"]
    w["absnb"] = w["nb"].abs()
    cols = ["dir_k", "dir_s", "int_k", "int_s", "nb", "absnb"]
    raw = w[cols].copy()
    w[cols] = w[cols] - w.groupby("symbol")[cols].transform("mean")
    rng = np.random.default_rng(SEED)
    syms = w["symbol"].unique()
    idx = {s: g.index.to_numpy() for s, g in w.groupby("symbol")}
    print(f"\n4 去掉股票固定效应 (非上榜日; {len(syms)} 只股票, {len(w)} 个票-日, 每只至少 5 个):")
    for name, a, b in (("方向: 买入打分 − 卖出打分 对 有符号净买入", "dir", "nb"), ("强度: 两个打分之和 对 净买入绝对值", "int", "absnb")):
        line = f"  {name}"
        for mdl, lab in (("k", "状态+58 个"), ("s", "只用状态")):
            r_raw = spearmanr(raw[f"{a}_{mdl}"], raw[b]).correlation
            r_fe = spearmanr(w[f"{a}_{mdl}"], w[b]).correlation
            bs = []
            for _ in range(200):
                pick = np.concatenate([idx[s] for s in rng.choice(syms, size=len(syms), replace=True)])
                bs.append(spearmanr(w.loc[pick, f"{a}_{mdl}"], w.loc[pick, b]).correlation)
            line += f" | {lab}: 原始 {r_raw:+.3f}, 去固定效应 {r_fe:+.3f} [{np.quantile(bs, .025):+.3f}, {np.quantile(bs, .975):+.3f}]"
        print(line)


# ------------------------------------------------------------------ B 同一只股票内部
def within_auc(df: pd.DataFrame, score_col: str, label: str, same_month: bool) -> pd.DataFrame:
    """每只股票: 「有席位的上榜日」对「没席位的上榜日」的配对里, 打分排对的对数与总对数。"""
    rows = []
    keys = ["symbol", "month"] if same_month else ["symbol"]
    for key, g in df.groupby(keys, sort=False):
        y = g[label].to_numpy()
        npos, nneg = int(y.sum()), int((1 - y).sum())
        if npos == 0 or nneg == 0:
            continue
        r = rankdata(g[score_col].to_numpy())
        conc = r[y == 1].sum() - npos * (npos + 1) / 2
        rows.append({"symbol": key[0] if same_month else key, "conc": conc, "pairs": npos * nneg})
    return pd.DataFrame(rows).groupby("symbol", as_index=False)[["conc", "pairs"]].sum()


def part_b(sc: pd.DataFrame) -> None:
    lst = sc[sc["is_listed"]]
    rng = np.random.default_rng(SEED)
    print(f"\n==== B 同一只股票内部的区分力 (上榜票-日 {len(lst)} 个, {lst['symbol'].nunique()} 只股票, 样本外打分) ====")
    out = []
    for same_month, scope in ((False, "全部配对"), (True, "只配同一个月内")):
        for t in TG6:
            a = within_auc(lst, f"k_{t}", f"has_{t}", same_month).set_index("symbol")
            b = within_auc(lst, f"s_{t}", f"has_{t}", same_month).set_index("symbol")
            ck, cs, pr = a["conc"].to_numpy(), b["conc"].reindex(a.index).to_numpy(), a["pairs"].to_numpy()
            pick = rng.integers(0, len(pr), size=(N_BOOT, len(pr)))
            bk = ck[pick].sum(axis=1) / pr[pick].sum(axis=1); bs = cs[pick].sum(axis=1) / pr[pick].sum(axis=1)
            out.append({"配对范围": scope, "目标": t, "股票数": len(pr), "配对数": int(pr.sum()),
                        "跨股票AUC_加特征": roc_auc_score(lst[f"has_{t}"], lst[f"k_{t}"]),
                        "同股票AUC_只状态": cs.sum() / pr.sum(), "同股票AUC_加特征": ck.sum() / pr.sum(),
                        "加特征95%下限": np.quantile(bk, .025), "加特征95%上限": np.quantile(bk, .975),
                        "增量": (ck.sum() - cs.sum()) / pr.sum(), "增量95%下限": np.quantile(bk - bs, .025), "增量95%上限": np.quantile(bk - bs, .975)})
    t = pd.DataFrame(out)
    t["通过"] = (t["加特征95%下限"] > 0.5) & (t["增量95%下限"] > 0)
    t.to_csv(OUT / "e6_within_stock.csv", index=False)
    print(t.round(3).to_string(index=False))


# ------------------------------------------------------------------ C 相邻日
def part_c(sc: pd.DataFrame) -> None:
    bags = pd.read_parquet(OUT / "bags.parquet")
    days = sorted(bags["date"].unique())
    nxt = dict(zip(days[:-1], days[1:])); prv = dict(zip(days[1:], days[:-1]))
    lst = R.labels(bags[bags["is_listed"]]).set_index(["symbol", "date"])
    non = sc[~sc["is_listed"]].copy()
    print("\n==== C 相邻日一致性 (非上榜对照恰好挨着一次上榜) ====")
    out = []
    for name, mp in (("对照日的后一交易日上榜", nxt), ("对照日的前一交易日上榜", prv)):
        non["adj"] = non["date"].map(mp)
        j = non.join(lst[[f"has_{t}" for t in TG6]].add_prefix("adj_"), on=["symbol", "adj"], how="inner")
        for t in TG6:
            y = j[f"adj_has_{t}"]
            if y.nunique() < 2 or min(y.sum(), len(y) - y.sum()) < 15:
                continue
            ak, as_ = roc_auc_score(y, j[f"k_{t}"]), roc_auc_score(y, j[f"s_{t}"])
            n1, n0 = int(y.sum()), int(len(y) - y.sum())
            se = np.sqrt((ak * (1 - ak) + (n1 - 1) * (ak / (2 - ak) - ak ** 2) + (n0 - 1) * (2 * ak ** 2 / (1 + ak) - ak ** 2)) / (n1 * n0))
            out.append({"情形": name, "目标": t, "对数": len(j), "有席位": n1, "AUC_只状态": as_, "AUC_加特征": ak, "加特征标准误": se})
    t = pd.DataFrame(out)
    t.to_csv(OUT / "e6_adjacent.csv", index=False)
    print(t.round(3).to_string(index=False) if len(t) else "  没有足够的相邻对")


# ------------------------------------------------------------------ D 分布
def part_d(sc: pd.DataFrame) -> None:
    print("\n==== D 分布描述 ====")
    sh = pd.read_csv(OUT / "e6_shift.csv").groupby("样本")[["状态量越界占比", "订单特征越界占比"]].mean()
    print("特征取值落在训练窗上榜日范围之外的比例 (各检验月平均):"); print(sh.round(4).to_string())
    rows = []
    for t in TG6:
        a, b = sc.loc[sc["is_listed"], f"k_{t}"], sc.loc[~sc["is_listed"], f"k_{t}"]
        rows.append({"目标": t, "上榜日实际进榜率": sc.loc[sc["is_listed"], f"has_{t}"].mean(), "上榜日打分均值": a.mean(), "非上榜日打分均值": b.mean(),
                     "非上榜日打分中位": b.median(), "非上榜日打分>0.5占比": (b > 0.5).mean(), "非上榜日打分高于上榜日中位的占比": (b > a.median()).mean()})
    print("\n状态 + 58 个特征模型的打分:"); print(pd.DataFrame(rows).round(3).to_string(index=False))


# ------------------------------------------------------------------ E 事后补充 (不在预设规则内)
def part_e(sc: pd.DataFrame) -> None:
    print("\n==== E 事后补充 ====")
    # E1 方向相关是不是沪深股通特有的: 三类席位各自的「买入打分 − 卖出打分」对深股通净买入的秩相关, 以及控制另外两类之后的偏相关
    t = connect_truth(sc)
    non = t[~t["is_listed"] & t["nb0"].notna()].copy()
    for g in GROUPS:
        non[f"dir_{g}"] = non[f"k_{g}_buy"] - non[f"k_{g}_sell"]
    rows = []
    for tm, g in non.groupby("month"):
        rec = {"检验月": tm}
        rk = g[[f"dir_{x}" for x in GROUPS] + ["nb0"]].rank()
        for x in GROUPS:
            rec[f"{x}_秩相关"] = float(np.corrcoef(rk[f"dir_{x}"], rk["nb0"])[0, 1])
            others = [f"dir_{o}" for o in GROUPS if o != x]
            X = np.column_stack([np.ones(len(rk))] + [rk[o].to_numpy() for o in others])
            res = lambda z: z - X @ np.linalg.lstsq(X, z, rcond=None)[0]
            rec[f"{x}_控制另两类后"] = float(np.corrcoef(res(rk[f"dir_{x}"].to_numpy()), res(rk["nb0"].to_numpy()))[0, 1])
        rows.append(rec)
    m = pd.DataFrame(rows)
    print("E1 非上榜日上, 各类席位的方向打分 (买入打分 − 卖出打分) 对深股通净买入占比的逐月秩相关:")
    for x in GROUPS:
        print(f"  {x}: 单独 {tline(m[f'{x}_秩相关'])} | 控制另两类后 {tline(m[f'{x}_控制另两类后'])}")
    print("  三类方向打分之间的秩相关:"); print(non[[f"dir_{x}" for x in GROUPS]].corr(method="spearman").round(3).to_string())

    # E2 相邻日一致性随距离的衰减: 同一只股票, 非上榜对照日的打分去分「相隔 k 个交易日的那次上榜」的席位标签
    bags = pd.read_parquet(OUT / "bags.parquet")
    days = sorted(bags["date"].unique()); pos = {d: i for i, d in enumerate(days)}
    lst = R.labels(bags[bags["is_listed"]])[["symbol", "date"] + [f"has_{x}" for x in TG6]].rename(columns={"date": "ldate"})
    ctl = sc.loc[~sc["is_listed"], ["symbol", "date"] + [f"k_{x}" for x in TG6] + [f"s_{x}" for x in TG6]]
    j = ctl.merge(lst, on="symbol")
    j["dist"] = (j["date"].map(pos) - j["ldate"].map(pos)).abs()
    j = j[j["dist"] > 0]
    bins = [(1, 1, "1"), (2, 5, "2–5"), (6, 20, "6–20"), (21, 60, "21–60"), (61, 9999, "60 以上")]
    out = []
    for lo, hi, name in bins:
        g = j[(j["dist"] >= lo) & (j["dist"] <= hi)]
        rec = {"相隔交易日": name, "对数": len(g), "股票数": g["symbol"].nunique()}
        for x in TG6[:4]:
            rec[f"{x}_加特征"] = roc_auc_score(g[f"has_{x}"], g[f"k_{x}"]); rec[f"{x}_只状态"] = roc_auc_score(g[f"has_{x}"], g[f"s_{x}"])
        out.append(rec)
    d = pd.DataFrame(out)
    d.to_csv(OUT / "e6_distance.csv", index=False)
    print("\nE2 非上榜对照日的打分, 去分同一只股票相隔若干交易日的那次上榜的席位标签 (AUC):"); print(d.round(3).to_string(index=False))


def main() -> None:
    pd.set_option("display.width", 320); pd.set_option("display.max_rows", 200); pd.set_option("display.max_columns", 60)
    sc = pd.read_parquet(OUT / "e6_scores.parquet") if "--tests" in sys.argv else score()
    lst = sc[sc["is_listed"]]
    chk = lst.groupby("month").apply(lambda g: np.mean([roc_auc_score(g[f"has_{t}"], g[f"k_{t}"]) for t in TG6[:4]]))
    print(f"\n打分完成: {len(sc)} 个票-日 (上榜 {len(lst)}, 非上榜 {len(sc) - len(lst)}), {sc['month'].nunique()} 个检验月; "
          f"上榜日四个主要目标的月均 AUC {chk.mean():.4f} (应与 E5 的 23 个月平均一致)")
    part_a(sc)
    part_b(sc)
    part_c(sc)
    part_d(sc)
    part_e(sc)


if __name__ == "__main__":
    main()
