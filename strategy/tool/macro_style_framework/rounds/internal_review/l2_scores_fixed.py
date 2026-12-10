# -*- coding: utf-8 -*-
"""L2: 六风格得分 (REPRO_MANUAL §5)。 —— 修订版 (对照手册改了四处, 见各处 [修订] 注释):
  ① 成长补上「在建工程占比」(手册 4.4 共 12 个特征, 原版 11 个);
  ② 合成按有值特征的权重重新归一 (原版除以有值特征个数);
  ③ 特征权重: 窗口内可用期数 ≥ 12 且每个特征至少有一期解释力才用解释力加权, 否则等权 (原版要求每个特征各自 ≥ 12 期, 有一个不足就整组等权);
  ④ 大市值只标准化不去极值 (原版走通用流程被截顶)。
1) 每特征每月: 范围内中位数 m / MAD d (不乘1.4826) 截 [m-3d, m+3d] (0/1 特征跳过), 标准化, 乘方向。
2) 特征解释力: 流通市值 sqrt 加权相关(标准分, 持有期收益)²。
3) 权重: t-37..t-2 期解释力均值归一; 可用<12 或某特征全窗无数 → 等权。
4) 合成: 有值特征加权平均 (权重重归一); 有值特征 < ceil(特征数/3) 记缺失。
5) 得分: 范围内再标准化 (等权), 范围内缺失记 0, 范围外缺失。
价值: 范围 = 剔除申万金融业 (801780/801790/801190) 的可投。
国家: 制造业 ∩ 范围, 三项百分位 (总体 std, 缺失 0) 等权; 非制造业缺失; 再对全部可投做第5步。
大市值: Barra 规模暴露范围内标准化。
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import pandas as pd

RAW = Path(r"D:\Project\AlchemistQuantHub\.data\cache\panyue_style_repro\raw")
L0D = Path(r"D:\Project\AlchemistQuantHub\.data\cache\panyue_style_repro\l0")
OUTD = Path(r"D:\Project\AlchemistQuantHub\.data\cache\panyue_style_repro\l0")
OUTD2 = Path(r"D:\Project\AlchemistQuantHub\.data\cache\panyue_style_repro\l2")
OUTD2.mkdir(parents=True, exist_ok=True)

U = pd.read_parquet(L0D / "univ.parquet")
R = pd.read_parquet(L0D / "ret_1m.parquet")
MV = pd.read_parquet(L0D / "mv_sig.parquet")
SIGS = U.index.tolist()
codes = U.columns.tolist()
FIN = Path(r"D:\Project\AlchemistQuantHub\.data\cache\panyue_style_repro\fin")

# ── 特征矩阵 (sig × code, 6位码 → 带后缀) ──
def c62tc(c6):
    """6位码 → 带后缀: 取 L0 codes 中前缀匹配的第一个。"""
    return TC_MAP.get(c6, np.nan)

c6list = [c.split(".")[0] for c in codes]
TC_MAP = {}
for c6, tc in zip(c6list, codes):
    TC_MAP.setdefault(c6, tc)

def load_panel(path):
    d = pd.read_parquet(path)                      # (sig, MultiIndex[特征, 6位码])
    out = {}
    feats = d.columns.get_level_values(0).unique()
    for f in feats:
        sub = d.xs(f, level=0, axis=1)             # (sig, 6位码)
        c = pd.Index([str(x) for x in sub.columns])
        sub = sub.loc[:, ~c.duplicated()]
        keep = pd.Index(c).isin(set(TC_MAP))
        sub = sub.loc[:, keep]
        sub.columns = pd.Index([TC_MAP.get(str(x), np.nan) for x in sub.columns])
        sub = sub.dropna(axis=1, how="all")
        out[f] = sub.reindex(index=SIGS, columns=codes)
    return out

base = load_panel(FIN / "base_feats.parquet")
fin = load_panel(FIN / "fin_feats.parquet")
cons = load_panel(FIN / "cons_feats.parquet")
FEAT = {**base, **fin, **cons}
print("特征数:", len(FEAT), "样本:", {k: FEAT[k].notna().mean() for k in list(FEAT)[:3]})

# ── 行业 (申万一级 801xxx, gogoal QT_INDUS_CONSTITUENTS, PIT 按 INTO/OUT_DATE) ──
sw = pd.read_parquet(RAW / "sw_constituents.parquet")
sw = sw[sw["INDUSTRY_LEVEL"] == 1]
sw = sw[sw["INDUSTRY_CODE"].astype(str).str.startswith("801")]
sw["INTO"] = pd.to_datetime(sw["INTO_DATE"])
sw["OUT"] = pd.to_datetime(sw["OUT_DATE"])
# 每个信号月末: 当时有效的行业
SM6 = pd.read_parquet(RAW / "secumain_a.parquet")
C6_MAP = SM6.set_index("SECUCODE")["COMPANYCODE"]
ind_panel = {}
for s in SIGS:
    ts = pd.Timestamp(s)
    d = sw[(sw["INTO"] <= ts) & (sw["OUT"].isna() | (sw["OUT"] > ts))]
    d = d.sort_values(["STOCK_CODE", "INTO"]).groupby("STOCK_CODE").tail(1)
    ser = pd.Series(d.set_index("STOCK_CODE")["INDUSTRY_CODE"].astype(str).values,
                    index=d.set_index("STOCK_CODE").index)
    ind_panel[s] = ser
IND = pd.DataFrame(ind_panel).T.reindex(SIGS)
# IND 列是 6位码 → 映射到带后缀 codes
IND = IND.rename(columns={c: TC_MAP.get(c, c) for c in IND.columns})
IND = IND.loc[:, ~IND.columns.duplicated()].reindex(columns=codes)
print("行业面板:", IND.shape, "2026-10 行业数:", IND.iloc[-1].dropna().nunique())
print("2026-10 行业分布:", IND.iloc[-1].value_counts().to_dict())
print("L2 prep done")

# ── 风格特征清单 (手册 §4) ──
STYLES = {
    "低波红利": {"feats": ["DIV_YIELD", "L7_EXP_DIV_YIELD", "BARRA_RESVOL", "BARRA_BETA", "L4_EARN_VOL",
                       "L5_EQ_STB", "L6_DIV_RATIO2", "BARRA_SIZE_", "L10_DIV_CONT", "BARRA_LIQUIDTY", "L9_SOE_TOP1"],
               "dir": {"DIV_YIELD": 1, "L7_EXP_DIV_YIELD": 1, "BARRA_RESVOL": -1, "BARRA_BETA": -1, "L4_EARN_VOL": -1,
                       "L5_EQ_STB": 1, "L6_DIV_RATIO2": 1, "BARRA_SIZE_": 1, "L10_DIV_CONT": 1, "BARRA_LIQUIDTY": -1,
                       "L9_SOE_TOP1": 1},
               "binary": {"L9_SOE_TOP1"}},
    "小微":   {"feats": ["BARRA_SIZE_", "AMT20", "BARRA_RESVOL", "M4_NO_ANALYST", "M6_AMIHUD5", "M8_RETAIL_TURN"],
               "dir": {"BARRA_SIZE_": -1, "AMT20": -1, "BARRA_RESVOL": 1, "M4_NO_ANALYST": 1, "M6_AMIHUD5": 1, "M8_RETAIL_TURN": 1},
               "binary": {"M4_NO_ANALYST"}},
    "价值":   {"feats": ["V1_ROE", "V8_GPM", "V3_ROE_RANK_STB", "V4_ROIC", "V7_IDOA", "V8_ASSET_GPM", "V9_FIX_CIP",
                       "V12_ADVRC", "V13n_CASH", "V15_GPM_CHG", "V16_FCF"],
               "dir": {"V1_ROE": 1, "V8_GPM": 1, "V3_ROE_RANK_STB": 1, "V4_ROIC": 1, "V7_IDOA": -1, "V8_ASSET_GPM": 1,
                       "V9_FIX_CIP": -1, "V12_ADVRC": 1, "V13n_CASH": 1, "V15_GPM_CHG": -1, "V16_FCF": 1},
               "binary": set()},
    "成长":   {"feats": ["G5_REV_YOY", "G4_FC_NP_YOY_FY1", "G9_FC_OR_YOY_FY1", "G6_REV_TREND", "G10_NP_YOY",
                       "G12_FC_NP_3MCHG", "G13_NP_ACCEL", "G15_FC_NP_YOY_FY2", "BARRA_GROWTH", "G3_TOTASSET_YOY", "G7_RND",
                       "G8_CIP_RATIO"],   # [修订①] 手册 4.4 G8 在建工程占比 = 最近已披露季度 在建工程 ÷ 总资产 (有总资产而无在建工程记 0); 特征名按内部特征表实际列名改
               "dir": {"G5_REV_YOY": 1, "G4_FC_NP_YOY_FY1": 1, "G9_FC_OR_YOY_FY1": 1, "G6_REV_TREND": 1, "G10_NP_YOY": 1,
                       "G12_FC_NP_3MCHG": 1, "G13_NP_ACCEL": 1, "G15_FC_NP_YOY_FY2": 1, "BARRA_GROWTH": 1,
                       "G3_TOTASSET_YOY": 1, "G7_RND": 1, "G8_CIP_RATIO": 1},
               "binary": set()},
    "国家":   {"feats": ["N1_OVERSEAS_REV", "N2_OCCUPY", "N3_OCCUPY_REV"],
               "dir": {"N1_OVERSEAS_REV": 1, "N2_OCCUPY": 1, "N3_OCCUPY_REV": 1}, "binary": set(), "national": True},
    "大市值": {"feats": ["BARRA_SIZE_"], "dir": {"BARRA_SIZE_": 1}, "binary": set()},
}
_missing = sorted({f for cfg in STYLES.values() for f in cfg["feats"]} - set(FEAT))
if _missing:
    raise SystemExit(f"特征表缺列: {_missing} (成长需补 G8 在建工程占比, 见手册 4.4)")
FIN_IND = {"801780", "801790", "801190"}
MFG_IND = {"801080", "801730", "801890", "801880", "801110", "801030", "801140", "801130", "801740",
           "801770", "801150", "801050", "801040", "801710", "801070", "801090", "801100", "801060"}

def wcorr(z, r, w):
    """加权 Pearson 相关 (流通市值 sqrt 权重); 返回平方。"""
    ok = z.notna() & r.notna() & w.notna() & (w > 0)
    if ok.sum() < 30:
        return np.nan
    a = z[ok].to_numpy(); b = r[ok].to_numpy(); ww = w[ok].to_numpy()
    a = (a - (a * ww).sum() / ww.sum())
    b = (b - (b * ww).sum() / ww.sum())
    num = (a * b * ww).sum()
    den = np.sqrt((a * a * ww).sum() * (b * b * ww).sum())
    if den == 0:
        return np.nan
    return (num / den) ** 2

def std_row(x, scope):
    """等权标准化 (范围内); 范围内缺失记0。"""
    xv = x[scope]
    m = xv.mean(); s = xv.std()
    if not s or np.isnan(s):
        return pd.Series(0.0, index=x.index)
    return ((x - m) / s).fillna(0.0)

def _standardize(x, binary):
    """等权去极值+标准化, 保证返回 Series (与 x 同 index)。"""
    if binary:
        z = x - x.mean()
        s0 = x.std()
        return (z / s0) if s0 and not np.isnan(s0) else pd.Series(0.0, index=x.index)
    m = x.median()
    d = (x - m).abs().median()
    if d and not np.isnan(d) and d > 0:
        x = x.clip(m - 3 * d, m + 3 * d)
    z = x - x.mean()
    s0 = x.std()
    return (z / s0) if s0 and not np.isnan(s0) else pd.Series(0.0, index=x.index)

def style_score(name, cfg):
    feats, dirs, binary = cfg["feats"], cfg["dir"], cfg["binary"]
    # 范围
    if name == "价值":
        scope_all = []
    else:
        scope_all = [None] * len(SIGS)
    scores = {}
    R2 = {}
    W = {}
    comp = {}
    IND_ALL = IND.reindex(columns=codes)
    for fi, s in enumerate(SIGS):
        if name == "价值":
            ind = IND_ALL.loc[s]
            sc = U.columns[(U.loc[s] == 1) & (~ind.isin(FIN_IND).fillna(False).to_numpy())]
        elif cfg.get("national"):
            ind = IND_ALL.loc[s]
            sc = U.columns[(U.loc[s] == 1) & (ind.isin(MFG_IND).fillna(False).to_numpy())]
        else:
            sc = U.columns[U.loc[s] == 1]
        sc = pd.Index(sc)
        w = MV.loc[s].reindex(sc) ** 0.5
        # 1) 标准化
        zdict = {}
        for f in feats:
            x = FEAT[f].loc[s].reindex(sc)
            z = _standardize(x, f in binary)
            zdict[f] = z * dirs[f]
        # 2) 解释力 (t 期, 需持有期收益)
        r = R.loc[s].reindex(sc)
        for f in feats:
            R2.setdefault(f, {})[s] = wcorr(zdict[f], r, w)
        # 3) 权重 (t-37..t-2)
        # [修订③] 手册 §5 第 3 步: 窗口 = 第 t−37 至 t−2 期; 窗口期数 ≥ 12 且每个特征在窗口里至少有一期解释力 → 解释力均值归一; 否则等权
        lo_w, hi_w = max(0, fi - 37), fi - 1
        ws = pd.Series(1.0 / len(feats), index=feats)
        if hi_w - lo_w >= 12:
            m = pd.Series({f: np.nanmean([R2[f].get(ss, np.nan) for ss in SIGS[lo_w:hi_w]]) for f in feats})
            if m.notna().all() and m.sum() > 0:
                ws = m / m.sum()
        # 4) 合成
        zv = pd.DataFrame(zdict, index=sc).T          # (特征, 股票)
        have = zv.notna().sum(axis=0)                 # 每股票有值特征数
        wsum = zv.notna().multiply(ws, axis=0).sum(axis=0)          # [修订②] 有值特征的权重之和
        csum = zv.multiply(ws, axis=0).sum(axis=0) / wsum.replace(0, np.nan)
        need = -(-len(feats) // 3)                    # ceil(特征数/3)
        csum[have < need] = np.nan
        comp[s] = csum
    comp = pd.DataFrame(comp).T.reindex(SIGS)
    # 5) 得分标准化 (范围内缺失记0, 范围外缺失)
    out = pd.DataFrame(np.nan, index=SIGS, columns=codes)
    IND_ALL = IND.reindex(columns=codes)
    for s in SIGS:
        if name == "价值":
            ind = IND_ALL.loc[s]
            sc = pd.Index(U.columns[(U.loc[s] == 1) & (~ind.isin(FIN_IND).fillna(False).to_numpy())])
        elif cfg.get("national"):
            ind = IND_ALL.loc[s]
            sc = pd.Index(U.columns[(U.loc[s] == 1) & (ind.isin(MFG_IND).fillna(False).to_numpy())])
        else:
            sc = pd.Index(U.columns[U.loc[s] == 1])
        c = comp.loc[s].reindex(sc)
        if name == "价值":
            # 对全部可投做第5步 (金融业得分为0)
            all_sc = pd.Index(U.columns[U.loc[s] == 1])
            c_all = comp.loc[s].reindex(all_sc)
            m = c_all[sc].mean(); s0 = c_all[sc].std()
            c_out = ((c_all - m) / s0) if s0 and not np.isnan(s0) else pd.Series(0.0, index=all_sc)
            c_out = c_out.fillna(0.0)
            out.loc[s, all_sc] = c_out
        else:
            m = c.mean(); s0 = c.std()
            c_out = ((c - m) / s0) if s0 and not np.isnan(s0) else pd.Series(0.0, index=sc)
            c_out = c_out.fillna(0.0)
            out.loc[s, sc] = c_out
    return out

def _national_score():
    """国家: 制造业内三项百分位(总体std,缺失0)等权 → 非制造业缺失 → 全部可投第5步(非制造业0)。"""
    N1 = FEAT["N1_OVERSEAS_REV"]; N2 = FEAT["N2_OCCUPY"]; N3 = FEAT["N3_OCCUPY_REV"]
    IND_ALL = IND.reindex(columns=codes)
    comp = {}
    for s in SIGS:
        ind = IND_ALL.loc[s]
        mfg = pd.Index(U.columns[(U.loc[s] == 1) & (ind.isin(MFG_IND).fillna(False).to_numpy())])
        zv = {}
        for nm, x in (("N1", N1), ("N2", N2), ("N3", N3)):
            xv = x.loc[s].reindex(mfg)
            pr = xv.rank(pct=True)
            m = pr.mean(); sd0 = pr.std(ddof=0)
            z = ((pr - m) / sd0) if sd0 and not np.isnan(sd0) else pd.Series(0.0, index=mfg)
            zv[nm] = z.fillna(0.0)
        c = (pd.DataFrame(zv, index=mfg).sum(axis=1) / 3.0)
        comp[s] = c
    comp = pd.DataFrame(comp).T.reindex(SIGS)
    out = pd.DataFrame(np.nan, index=SIGS, columns=codes)
    IND_ALL = IND.reindex(columns=codes)
    for s in SIGS:
        all_sc = pd.Index(U.columns[U.loc[s] == 1])
        c_all = comp.loc[s].reindex(all_sc)
        ind = IND_ALL.loc[s]
        mfg = all_sc[ind.reindex(all_sc).isin(MFG_IND).fillna(False).to_numpy()]
        if len(mfg) < 2:
            out.loc[s, all_sc] = 0.0
            continue
        m = c_all[mfg].mean(); sd = c_all[mfg].std()
        c_out = ((c_all - m) / sd) if sd and not np.isnan(sd) else pd.Series(0.0, index=all_sc)
        out.loc[s, all_sc] = c_out.fillna(0.0)
    return out

out = {}
for name in STYLES:
    if name == "国家":
        out[name] = _national_score()
    elif name == "大市值":                        # [修订④] 手册: Barra 规模暴露在范围内标准化, 不去极值
        sz = FEAT["BARRA_SIZE_"]; o = pd.DataFrame(np.nan, index=SIGS, columns=codes)
        for s in SIGS:
            sc = pd.Index(U.columns[U.loc[s] == 1]); x = sz.loc[s].reindex(sc)
            o.loc[s, sc] = ((x - x.mean()) / x.std()).fillna(0.0) if x.std() > 0 else 0.0
        out[name] = o
    else:
        out[name] = style_score(name, STYLES[name])
    v = out[name].iloc[100].dropna()
    print("done", name, f"range mean={v.mean():.3f} std={v.std():.3f}")

for k, v in out.items():
    v.to_parquet(OUTD2 / f"score_{k}.parquet")
print("L2 DONE")

