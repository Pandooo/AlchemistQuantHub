"""r11 之五 (SPEC.4.28): 金融业在价值风格里的四种处理 —— 不处理 / 整体剔除 / 分开标准化 / 指标适用性。
都在「纠错 + 归属复核」的 10 个特征上; 复用 r11b 的全部口径 (导入即重跑规则链)。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r11b_value_candidates as R  # noqa: E402
import r11_value_diagnosis as D  # noqa: E402

L, E, K0, T, sig, cols, U, MV, ind, univ = R.L, R.E, R.K0, R.T, R.sig, R.cols, R.U, R.MV, R.ind, R.univ
POOL, fin = list(R.POOL3), R.fin
NA_FIN = {"V4", "V9", "V13n"}                       # 做法 ③: 对金融业不适用的指标 (其余不适用的在数据里本来就缺失)
_z0 = R.zmat
MODE = {"m": "N0"}


def zmat(k, mask):
    if MODE["m"] == "N2":                           # 金融 / 非金融 分开去极值与标准化
        a, b = _z0(k, mask & ~fin), _z0(k, mask & fin)
        return np.where(fin.values, b, a)
    z = _z0(k, mask)
    if MODE["m"] == "N3" and k in NA_FIN:
        z = np.where(fin.values, np.nan, z)
    return z


R.zmat = zmat
NAMES = {"N0": "N0 不处理", "N1": "N1 整体剔除", "N2": "N2 分开标准化", "N3": "N3 指标适用性"}
rows = []
for m in ("N0", "N1", "N2", "N3"):
    MODE["m"] = m
    rows.append(R.evaluate(NAMES[m], POOL, R.NOFIN if m == "N1" else R.ALL))
TAB = pd.DataFrame(rows).set_index("版本")
bm_m, idx_m = E.bench_m, E.idx_m
others = pd.read_csv(R.SRC / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
ex_o = E._period(others[["lvd", "micro", "growth"]], "ME").sub(bm_m, axis=0).loc["2013-01":]
size_ex = (idx_m["000300.XSHG"] - idx_m["000852.XSHG"]).loc["2013-01":]
cons_ex = (idx_m["000932.XSHG"] - bm_m).loc["2013-01":]


def partial(a, b, c):
    d = pd.concat([a, b, c], axis=1).dropna(); x, y, z = d.iloc[:, 0], d.iloc[:, 1], d.iloc[:, 2]
    return float(np.corrcoef(x - np.polyval(np.polyfit(z, x, 1), z), y - np.polyval(np.polyfit(z, y, 1), z))[0, 1])


ext, who = [], {}
for nm in TAB.index:
    V = R.SERIES[nm]["score"]
    V.astype("float32").to_parquet(R.OUT / f"style_score_valq__金融处理_{nm.split(' ')[0]}.parquet")
    ex = (E._period(R.SERIES[nm]["idx"], "ME") - bm_m).loc["2013-01":]
    picks = E.picks(V.iloc[K0:])
    bank, nonbank, cnt = [], [], {}
    for j, p in enumerate(picks):
        t = K0 + j
        w = np.sqrt(MV[t, p]); w = w / w.sum()
        bank.append(w[ind[t, p] == 801780].sum()); nonbank.append(w[np.isin(ind[t, p], [801790, 801190])].sum())
        if t >= T - 12:
            for c in cols[p][np.isin(ind[t, p], R.FIN)]:
                cnt[c] = cnt.get(c, 0) + 1
    who[nm] = sorted(cnt.items(), key=lambda kv: -kv[1])[:12]
    v = V.values.astype(float)
    finz = float(np.nanmean(v[K0:][(fin.values & U)[K0:]]))
    ext.append({"版本": nm, "银行占比%": np.mean(bank) * 100, "非银占比%": np.mean(nonbank) * 100, "金融业的价值得分均值": finz,
                "与中证消费": ex.corr(cons_ex), "剔除大小盘后: 与中证消费": partial(ex, cons_ex, size_ex), "与大盘减小盘": ex.corr(size_ex),
                "剔除大小盘后: 与低波红利": partial(ex, ex_o["lvd"], size_ex), "剔除大小盘后: 与高波低流": partial(ex, ex_o["micro"], size_ex),
                "剔除大小盘后: 与成长": partial(ex, ex_o["growth"], size_ex)})
EXT = pd.DataFrame(ext).set_index("版本")
OUTT = pd.concat([TAB[["特征个数", "价值单独解释比例%", "价值独有贡献%", "合成保留比例", "价值与其余风格月超额相关(最大绝对值)", "月超额相关 低波红利×价值", "月超额相关 高波低流×价值", "月超额相关 价值×成长",
                       "截面解释力比", "宽基", "行业", "行业归属", "阶段命中", "未命中", "价值里金融业占比%", "价值里消费类占比%", "价值年化超额%", "价值超额最大回撤%"]], EXT], axis=1)
OUTT.round(4).to_csv(R.OUT / "financials_treatment.csv", encoding="utf-8")
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40); pd.set_option("display.max_colwidth", 90)
print("\n[金融业处理的四种做法]\n", OUTT.drop(columns=["未命中"]).round(3).T.to_string())
print("\n[未命中]"); [print(" ", k, "→", v) for k, v in OUTT["未命中"].items()]
print("\n[最近 12 个月入选价值的金融股 (代码: 入选月数)]"); [print(" ", k, "→", v) for k, v in who.items()]
print("DONE")
