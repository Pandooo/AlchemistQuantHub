"""汇总 H2L / DER 的来源与对真值一致度 → exploration/_factor_specs.csv (gen_factor_py.py 的输入)。

收录规则 (SPEC §13.8): 对通联真值 |截面秩相关| ≥ 0.95 = ok; 0.80~0.95 = partial (近似, 收录); < 0.80 不收录 (未复现, 写入 rounds/r6/align/unreplicated.csv)。
H2L: 来源 = h2l_best.csv (DER 20 日变换) 与 H2L_DIRECT (分钟线直接日值) 取较优。
DER: 分钟线类一致度取 2024-05 整月管线核对 (cn_eq_stock_tonglian_der_min_vs_truth.csv);
     逐笔 / 快照 / 竞价类状态取第二层状态表 (l2_cagg.der.STATUS / ALIAS), 一致度取 195 个真值日全量核对 (der_l2c_vs_truth.csv, SPEC §13.13)。
方向: 先占位 high, 由 set_direction.py 按本地全样本月末 IC 符号改写 [假设]。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
ALIGN = HERE.parent / "rounds/r6/align"
sys.path.insert(0, str(ROOT))
from data.pipeline.sources.ugreen.l2_cagg.der import ALIAS as L2_ALIAS, STATUS as L2_STATUS  # noqa: E402

MIN_P = "ugreen_cn_eq_stock_h2lder_1d_"
L2_P = "ugreen_cn_eq_stock_tlder_1d_"
KEEP = 0.80
# 值不同但截面排序完全相同 / 完全相反的 (r6 分数 6 个月末两两 |秩相关| > 0.9999): 去掉的 → 保留的
RANK_DUP = {"DER_DOWN_VOL_RATIO": "DER_UP_VOL_RATIO", "DER_RSJ_RATIO": "DER_UP_VOL_RATIO", "DER_PROFIT_WAVE": "DER_RVOL",
            "DER_VSKEW": "DER_TRSKEW", "MCI_A": "ILLIQ", "MIN_IRET_STD_AVE": "MIN_RET_STD_AVE"}

# H2L 直接日值 (分钟线管线里的 D_* 列): h2l → (D 列, stat, window, |秩相关|)
H2L_DIRECT: dict[str, tuple[str, str, int, float]] = {
    # 一致度 = 全量 matrix 做窗口变换后对 H2L 真值 (2020 年后 10 个采样月) 的逐日截面 |秩相关| 中位数
    "AOVP_5MIN_10D": ("D_AOVP5", "mean", 10, 1.000),
    "MOVP": ("VOLUME_RATIO", "mean", 20, 0.9735),
    "MINTVAL_MTE": ("D_MTE", "mean", 20, 0.9741),
    "RET_VOL_C": ("D_RVOLC", "mean", 20, 0.9799),
    "UPP": ("D_UPP", "mean", 20, 0.954),
    "VOLL": ("D_VOLL", "mean", 20, 0.945),
    "VAR_RATIO": ("D_VR30", "mean", 20, 0.9291),
    "CORR_VPL": ("D_CORR_VPL", "mean", 20, 0.8691),
    "MIN_IRET_SKEW_AVE": ("D_ISKEW_CO", "mean", 20, 0.8647),
    "NET_INFLOW_L_RATIO": ("NET_INFLOW_L_RATIO", "mean", 20, 0.9353),
    "MOM_L": ("MOM_L", "mean", 20, 0.9456),
    # C 组 (SPEC §13.12, rounds/r6/align/crack_C.csv); cv = 20 日 标准差 ÷ |均值|; 依赖分钟笔数的 2020~2021 年空
    "APD_STD": ("D_N_SD", "cv", 20, 0.9967),
    "MINTVAL_MTS": ("D_MTS", "mean", 20, 0.9636),
    "GMM_MEAN": ("D_R_MEAN", "mean", 20, 0.954),
    "GMM_DMEAN": ("D_R_MEAN", "mean", 20, 0.8436),          # 近似: 与 GMM_MEAN 同式 (去重后记其别名)
    "MINTVAL_QUA": ("D_APT_Q50_MEAN", "mean", 20, 0.8765),
    "BUY_ILLIQ": ("D_AMIHUD", "mean", 40, 0.938),           # 快照层列的分钟线近似
    "SELL_ILLIQ": ("D_AMIHUD", "mean", 40, 0.914),
}

# H2L 多输入变换 (C 组, SPEC §13.12; gen_factor_py.py 的 _cslogres / _cslogres_reform / _diffmean):
# h2l → (stat, 主 matrix 列, 参与 matrix 列 (逗号分隔), window, min_periods, |秩相关|)
#   cslogres        先各自窗口均值, 再逐日截面 OLS log(主) ~ log(参与列之和), 取残差 (原 D_TRP0 / D_TRP2 小时占比被取代)
#   cslogres_reform 五段纯净换手 (TR_0H..TR_4H 各自 cslogres) 的固定加权和 [拟合值]
#   diffmean        (主 − 参与列) 的窗口均值, 窗口须满 min_periods 天
_TR = "TR_0H,TR_1H,TR_2H,TR_3H,TR_4H"
H2L_TRANSFORM: dict[str, tuple[str, str, str, int, int, float]] = {
    "TR_PURE_0H": ("cslogres", "TR_0H", _TR, 20, 10, 0.9411),
    "TR_PURE_1H": ("cslogres", "TR_1H", _TR, 20, 10, 0.9694),
    "TR_PURE_2H": ("cslogres", "TR_2H", _TR, 20, 10, 0.9841),
    "TR_PURE_3H": ("cslogres", "TR_3H", _TR, 20, 10, 0.9939),
    "TR_PURE_4H": ("cslogres", "TR_4H", _TR, 20, 10, 0.941),
    "TR_PURE_REFORM": ("cslogres_reform", "TR_2H", _TR, 20, 10, 0.9706),
    "CDPP": ("diffmean", "DP_POS_P_CORR", "DP_NEG_P_CORR", 20, 20, 0.8628),
}

# 资金流 / 买卖压力类记 sentiment: 标准入库的分类清单没有 money_flow (2026-11-28 入库时改, 分类只是标注, 不影响计算与落库路径)
CAT_H2L = {"Volume Distribution": "liquidity", "Liquidity": "liquidity", "Correlation Between Price and Volume": "other",
           "Buy and Sell Pressure": "sentiment", "Smart Money Flow": "sentiment"}
CAT_DER = {"CORRELATION": "other", "LIQUIDITY": "liquidity", "MOMENTUM": "reversal", "VOLATILITY": "volatility",
           "VOLUME_RATIO": "liquidity", "MONEY_FLOW": "sentiment", "OTHER": "other"}


def h2l_cat(r) -> str:
    if r["CATEGORY2"] == "Return Distribution":
        return "reversal" if r.get("CATEGORY3") == "Momentum/Reversal" else "volatility"
    return CAT_H2L.get(r["CATEGORY2"], "other")


def main() -> None:
    info = json.loads((ROOT / ".data/tmp/tonglian_truth/info.json").read_text(encoding="utf-8"))
    hi = pd.DataFrame(info["h2l"]).set_index("FACTOR_NAME")
    di = pd.DataFrame(info["der"]).set_index("FACTOR_NAME")
    rows, drop = [], []
    # ---- H2L ----
    best = pd.read_csv(ALIGN / "h2l_best.csv").set_index("h2l")
    for h in hi.index:
        cand = []
        if h in best.index and pd.notna(best.loc[h, "abs"]) and not str(best.loc[h].get("src", "")).startswith("crack"):
            b = best.loc[h]   # src = crack_* 的行是新口径的登记记录, 由 H2L_DIRECT / H2L_TRANSFORM 生成规格
            pre = MIN_P if (ROOT / ".data/matrix" / f"{MIN_P}{b.der.lower()}").exists() else L2_P
            if "+" not in str(b.der):
                cand.append((float(b["abs"]), pre + b.der.lower(), "mean" if b.tf.endswith("m") else "std", 20))
        if h in H2L_DIRECT:
            col, st, win, a = H2L_DIRECT[h]
            cand.append((a, MIN_P + col.lower(), st, win))
        if h in H2L_TRANSFORM:
            st, col, refs, win, mp, a = H2L_TRANSFORM[h]
            cand.append((a, MIN_P + col.lower(), st, win, ",".join(MIN_P + r.lower() for r in refs.split(",")), mp))
        if not cand:
            drop.append({"code": h, "kind": "H2L", "abs_corr": np.nan, "reason": "无可用来源"})
            continue
        a, mx, st, win, *ext = max(cand, key=lambda z: z[0])
        rec = {"code": h, "cn": hi.loc[h, "FACTOR_NAME_CH"], "kind": "H2L", "matrix": mx, "stat": st, "window": win,
               "min_periods": ext[1] if ext else max(2, win // 2), "abs_corr": round(a, 4), "status": "ok" if a >= 0.95 else "partial",
               "direction": "high", "category": h2l_cat(hi.loc[h]), "refs": ext[0] if ext else ""}
        (rows if a >= KEEP else drop).append(rec if a >= KEEP else {**rec, "reason": "一致度 < 0.80"})
    # ---- DER 分钟线类 ----
    mv = pd.read_csv(ALIGN / "cn_eq_stock_tonglian_der_min_vs_truth.csv").set_index("col")
    for c in mv.index:
        if c.startswith("D_"):   # H2L 日值不单独成 DER 因子
            continue
        a = float(mv.loc[c, "spearman_med"])
        rec = {"code": f"DER_{c}", "cn": f"通联 DER {c}", "kind": "DER", "matrix": MIN_P + c.lower(), "stat": "raw", "window": 1, "min_periods": 1,
               "abs_corr": round(a, 4), "status": "ok" if a >= 0.95 else "partial", "direction": "high",
               "category": CAT_DER.get(di.loc[c, "CATEGORY1"], "other") if c in di.index else "other"}
        (rows if a >= KEEP else drop).append(rec if a >= KEEP else {**rec, "reason": "一致度 < 0.80"})
    # ---- DER 逐笔 / 快照 / 竞价类 (第二层; 别名列指向源列, 下面按同来源同变换去重记别名) ----
    full = pd.read_csv(ALIGN / "der_l2c_vs_truth.csv").set_index("col")["median"]
    for c in [*L2_STATUS, *L2_ALIAS]:
        src = L2_ALIAS[c][0] if c in L2_ALIAS else c
        a = float(full[c]) if c in full.index else float(L2_STATUS[src][1])
        if c in mv.index or not np.isfinite(a):
            continue
        rec = {"code": f"DER_{c}", "cn": f"通联 DER {c}", "kind": "DER", "matrix": L2_P + src.lower(), "stat": "raw", "window": 1, "min_periods": 1,
               "abs_corr": round(float(a), 4), "status": "ok" if a >= 0.95 else "partial", "direction": "high",
               "category": CAT_DER.get(di.loc[c, "CATEGORY1"], "other") if c in di.index else "other"}
        (rows if a >= KEEP else drop).append(rec if a >= KEEP else {**rec, "reason": "一致度 < 0.80"})
    # ---- 已有尾盘三因子 (L2_TAIL_*) 对应 DER HCVOLES2 / LCVOLES1 / LCPES, 不重复生成 ----
    have = {r["code"].removeprefix("DER_") for r in rows} | {r["code"].removeprefix("DER_") for r in drop}
    for c in di.index:
        if c not in have and c not in ("HCVOLES2", "LCVOLES1", "LCPES"):
            drop.append({"code": f"DER_{c}" if c not in hi.index or True else c, "kind": "DER", "abs_corr": np.nan,
                         "reason": f"未破 ({di.loc[c, 'CATEGORY3']})"})
    exists = lambda m: (ROOT / ".data/matrix" / m).exists() or (ROOT / ".data/matrix" / f"{m}.parquet").exists()
    ready = lambda r: exists(r["matrix"]) and all(exists(x) for x in str(r.get("refs") or "").split(",") if x)
    pend = [r for r in rows if not ready(r)]
    rows = [r for r in rows if ready(r)]
    drop += [{**r, "reason": "matrix 待建 (逐笔类全量未完成)"} for r in pend]
    specs = pd.DataFrame(rows)
    # 完全重复 (同 matrix + 同变换 + 同窗口) 只留一致度最高的一个, 其余记别名 (沿用用户 2026-11-21「重复每组只留一个」裁定)
    specs = specs.sort_values("abs_corr", ascending=False)
    specs["refs"] = specs.get("refs", pd.Series("", index=specs.index)).fillna("")
    key = specs["matrix"] + "|" + specs["stat"] + "|" + specs["window"].astype(str) + "|" + specs["refs"]
    alias = specs.groupby(key)["code"].apply(lambda x: list(x)[1:])
    specs["aliases"] = key.map(lambda k: ",".join(alias.get(k, [])))
    dup = specs[key.duplicated(keep="first")]
    drop += [{**r, "reason": f"与 {specs.loc[key == k].iloc[0]['code']} 完全相同 (同来源同变换)"} for k, r in zip(key[key.duplicated(keep="first")], dup.to_dict("records"))]
    specs = specs[~key.duplicated(keep="first")].sort_values(["kind", "code"])
    for dcode, kcode in RANK_DUP.items():
        if dcode in set(specs["code"]):
            r = specs[specs["code"] == dcode].iloc[0].to_dict()
            drop.append({**r, "reason": f"与 {kcode} 截面排序完全相同或相反"})
            specs.loc[specs["code"] == kcode, "aliases"] = ",".join(x for x in [str(specs.loc[specs["code"] == kcode, "aliases"].iloc[0] or ""), dcode] if x and x != "nan")
            specs = specs[specs["code"] != dcode]
    old = HERE / "_factor_specs.csv"
    if old.exists():  # 保留已定方向
        prev = pd.read_csv(old).set_index("code")["direction"]
        specs["direction"] = specs["code"].map(prev).fillna(specs["direction"])
    specs.to_csv(old, index=False)
    # 未破列的真值 IC 筛选 (truth_ic_screen.py, 用户 2026-11-23 裁定: 无预测力的记不收录, 不再反推)
    scr = [pd.read_csv(f) for f in sorted(ALIGN.glob("truth_ic_screen*.csv"))]
    if scr:
        scr = pd.concat(scr).drop_duplicates("col", keep="last").set_index("col")
        for r in drop:
            c = str(r["code"]).removeprefix("DER_").removeprefix("AUC_")
            if c in scr.index and "predictive" in scr.columns and pd.notna(scr.loc[c, "predictive"]):
                pr = str(scr.loc[c, "predictive"]) == "True"
                r["reason"] = f"{r['reason']}; 真值 IC {'有预测力 → 待破' if pr else '无预测力 → 不收录'} (5 日 IC {scr.loc[c, 'ic5']}, t {scr.loc[c, 't5']})"
    pd.DataFrame(drop).to_csv(ALIGN / "unreplicated.csv", index=False)
    print("收录", len(specs), "(H2L", (specs.kind == "H2L").sum(), "/ DER", (specs.kind == "DER").sum(), ") ok", (specs.status == "ok").sum(),
          "| 未收录", len(drop))


if __name__ == "__main__":
    main()
