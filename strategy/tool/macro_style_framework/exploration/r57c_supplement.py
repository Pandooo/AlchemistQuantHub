"""第五十七轮补充 (事后描述, 登记之后看到结果才加, 不参与判据): 「不含进攻风格」与熊市的重叠、按市场次月涨跌拆开、后段为何变弱、只看 18 个域的横截面。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r57c_supplement.py"""
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent; R = HERE.parent / "live" / "rounds" / "r57"
PAN = pd.read_parquet(R / "results" / "panel.parquet"); CON = pickle.loads((R / "cache" / "construction_daily.pkl").read_bytes())
DC = HERE.parent / "live" / "rounds" / "r22" / "cache"


def bench_of(nm):
    if nm.startswith("构造 · "):
        return CON[nm.replace("构造 · ", "")]["bench"]
    return pickle.loads((DC / f"domain_{nm}.pkl").read_bytes())["daily"]["域基准"]


rows = []
for nm, g in PAN.groupby("样本"):
    b = bench_of(nm).fillna(0); nav = (1 + b).cumprod()
    pos = nav.index.get_indexer(pd.DatetimeIndex(g["信号日"]))
    past = nav.iloc[pos].to_numpy() / np.array([nav.iloc[max(p - 0, 0)] for p in pos])  # placeholder
    sig = pd.DatetimeIndex(g["信号日"]); prev = nav.reindex(sig - pd.DateOffset(months=12), method="ffill").to_numpy()
    g = g.assign(熊市=(nav.reindex(sig).to_numpy() / prev - 1) < 0)
    rows.append(g)
P = pd.concat(rows); H = P[P["高波动"]].copy(); H["持有"] = np.where(H["进攻风格个数"] == 0, "只持防守", "含进攻")
H["市场"] = np.where(H["基准次月%"] > 0, "市场次月涨", "市场次月跌"); H["段"] = np.where(H["信号日"] < pd.Timestamp("2021-01-01"), "2011–2020", "2021–")
out = {}
out["高波动月: 持有 × 熊市 (月数)"] = H.groupby(["持有", "熊市"]).size().unstack().to_dict()
out["高波动月: 持有 × 熊市 (次月倾斜%)"] = H.groupby(["持有", "熊市"])["次月倾斜%"].mean().unstack().round(2).to_dict()
out["高波动月: 持有 × 市场次月 (次月倾斜%)"] = H.groupby(["持有", "市场"])["次月倾斜%"].mean().unstack().round(2).to_dict()
out["高波动月: 持有 × 市场次月 (月数)"] = H.groupby(["持有", "市场"]).size().unstack().to_dict()
out["高波动月: 持有 × 段 (次月倾斜%)"] = H.groupby(["持有", "段"])["次月倾斜%"].mean().unstack().round(2).to_dict()
out["高波动月: 持有 × 段 (大跌%)"] = (H.groupby(["持有", "段"])["大跌"].mean().unstack() * 100).round(1).to_dict()
out["高波动月: 持有 × 段 (大涨%)"] = (H.groupby(["持有", "段"])["大涨"].mean().unstack() * 100).round(1).to_dict()
# 熊市内部: 持有类别是否仍有区分
per = []
for nm, g in H.groupby("样本"):
    r = {"样本": nm}
    for bear in (True, False):
        s = g[g["熊市"] == bear]; a, c = s[s["持有"] == "只持防守"], s[s["持有"] == "含进攻"]
        r[f"{'熊市' if bear else '非熊市'} 防守减进攻%"] = a["次月倾斜%"].mean() - c["次月倾斜%"].mean() if len(a) >= 3 and len(c) >= 3 else np.nan
        r[f"{'熊市' if bear else '非熊市'} 防守月数"] = len(a)
    per.append(r)
PER = pd.DataFrame(per).set_index("样本")
out["熊市内 防守减进攻 为负的样本数"] = int((PER["熊市 防守减进攻%"] < 0).sum()); out["熊市内 可判样本数"] = int(PER["熊市 防守减进攻%"].notna().sum())
out["非熊市 防守减进攻 为负的样本数"] = int((PER["非熊市 防守减进攻%"] < 0).sum()); out["非熊市 可判样本数"] = int(PER["非熊市 防守减进攻%"].notna().sum())
# 只看 18 个域的横截面: 高波动月只持防守的占比 vs 高波动月 大跌减大涨
XS = H.groupby("样本").apply(lambda g: pd.Series({"只持防守占比%": (g["持有"] == "只持防守").mean() * 100, "大跌减大涨": (g["大跌"].mean() - g["大涨"].mean()) * 100,
                                                "次月倾斜%": g["次月倾斜%"].mean()}))
d18 = XS[~XS.index.str.startswith("构造")]
out["18 域: 只持防守占比 与 大跌减大涨 秩相关"] = float(d18["只持防守占比%"].rank().corr(d18["大跌减大涨"].rank()))
out["18 域: 只持防守占比 与 高波动月次月倾斜 秩相关"] = float(d18["只持防守占比%"].rank().corr(d18["次月倾斜%"].rank()))
c8 = XS[XS.index.str.startswith("构造")]
out["8 构造: 只持防守占比 与 大跌减大涨 秩相关"] = float(c8["只持防守占比%"].rank().corr(c8["大跌减大涨"].rank()))
PER.join(XS).to_csv(R / "results" / "supplement_per_sample.csv", encoding="utf-8-sig")
# 合并时序: 高波动月次月倾斜 (各样本同月平均), 按持有类别
TS = H.groupby(["信号日", "持有"])["次月倾斜%"].mean().unstack(); pickle.dump({"TS_hold": TS, "H": H}, open(R / "results" / "supplement_series.pkl", "wb"))
(R / "results" / "r57c_supplement.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=1, default=str)); print(PER.join(XS).round(2).to_string())
