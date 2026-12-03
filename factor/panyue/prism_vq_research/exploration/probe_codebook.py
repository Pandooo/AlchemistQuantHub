"""码本诊断 (r4b 设计前, SPEC.4.16): 阶段一码本能不能直接当股票间的公共风险因子, 分多少组合适。

只读已有产物, 不训练: 各域本域训练版的阶段一码本 (512 个原型 × 128 维) 与测试期逐股原型编号 (preds/.../Y*/s0.parquet 的 code 列)。
注意: code 列来自阶段二种子 0 的模型, 其码本在阶段二训练中有 25–50 个低使用率原型被重锚 (官方行为), 合并分组用的是阶段一码本,
这部分原型的组别有误差 (量级结论不受影响); r4b 训练时冻结模块固定在评估模式, 没有这个问题。
分组方式: 原型本身 (512), 以及把 512 个原型向量 k-means 合并成 K 组 (K = 8 / 16 / 32 / 64; 只用码本向量, 不看收益, 不看测试期)。
每个交易日、每种分组量:
  用到的组数 / 有效组数 (exp 熵) / 组大小中位数 / 落单股票占比;
  稳定性: 同一只股票相隔 5 / 20 个交易日仍在同一组的比例;
  解释度: 未来 5 日收益对组别哑变量的调整 R² (随机分组的期望为 0);
  原模型完整预测的 RankIC: 原始 / 组内 (打分与收益都减组内均值, 只算组内 ≥ 2 只的股票) / 组间 (组均值对组均值);
  打分落在组间的比例: 打分截面秩对组别哑变量的调整 R²。
输出 rounds/r4/report/codebook_probe.csv。在 AQH 根目录运行。
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prism_vq_factor import kmeans_groups  # noqa: E402  (与 r4b 训练用同一个合并函数)

ROUNDS = Path(__file__).resolve().parents[1] / "rounds"
OUT = ROUNDS / "r4" / "report"
CASES = {"沪深300": ("r2", range(2016, 2027)), "中证500": ("r3_csi500", range(2016, 2027)),
         "科技": ("r3_tech", range(2018, 2027))}
KS = (8, 16, 32, 64)


def _spearman(df: pd.DataFrame, a: str, b: str) -> pd.Series:
    r = df.groupby("date")[[a, b]].rank()
    r["date"] = df["date"].to_numpy()
    return r.groupby("date")[[a, b]].apply(lambda x: x[a].corr(x[b]) if len(x) > 2 else np.nan)


def _adj_r2(df: pd.DataFrame, y: str) -> pd.Series:
    """逐日: y 对组别哑变量的调整 R² = 1 − (1 − R²)(n − 1)/(n − g)。"""
    gm = df.groupby(["date", "g"])[y].transform("mean")
    dm = df.groupby("date")[y].transform("mean")
    t = pd.DataFrame({"date": df["date"], "ssw": (df[y] - gm) ** 2, "sst": (df[y] - dm) ** 2})
    s = t.groupby("date")[["ssw", "sst"]].sum()
    n = df.groupby("date").size()
    g = df.groupby("date")["g"].nunique()
    return 1 - (s["ssw"] / s["sst"]) * (n - 1) / (n - g).where(n > g)


def _persist(df: pd.DataFrame, lag: int) -> float:
    w = df.pivot(index="date", columns="symbol", values="g").to_numpy(dtype=float)
    a, b = w[lag:], w[:-lag]
    ok = ~np.isnan(a) & ~np.isnan(b)
    return float((a[ok] == b[ok]).mean())


def day_metrics(df: pd.DataFrame) -> dict:
    """df: date, symbol, ret, score, g (组号)。返回按日平均的指标。"""
    size = df.groupby(["date", "g"]).size().rename("n").reset_index()
    p = size["n"] / size.groupby("date")["n"].transform("sum")
    eff = np.exp(-(p * np.log(p)).groupby(size["date"]).sum())
    df = df.merge(size, on=["date", "g"])
    multi = df[df["n"] >= 2].copy()
    for c in ("ret", "score"):
        multi[c + "_w"] = multi[c] - multi.groupby(["date", "g"])[c].transform("mean")
    gmean = df.groupby(["date", "g"])[["ret", "score"]].mean().reset_index()
    return {"每日组数": size.groupby("date").size().mean(), "有效组数": eff.mean(),
            "组大小中位数": size.groupby("date")["n"].median().mean(), "落单股票占比": (df["n"] == 1).mean(),
            "5 日后同组": _persist(df, 5), "20 日后同组": _persist(df, 20),
            "收益解释度 (调整 R²)": _adj_r2(df, "ret").mean(), "打分落在组间 (调整 R²)": _adj_r2(df, "score").mean(),
            "原始 RankIC": _spearman(df, "score", "ret").mean(), "组内 RankIC": _spearman(multi, "score_w", "ret_w").mean(),
            "组间 RankIC": _spearman(gmean, "score", "ret").mean(), "组内样本占比": len(multi) / len(df)}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, (rnd, years) in CASES.items():
        base = ROUNDS / rnd
        ens = pd.read_parquet(base / "preds" / "h05_l20" / "style6" / "oos_ensemble.parquet", columns=["date", "symbol", "pred"])
        parts = {k: [] for k in ("原型", *KS)}
        for y in years:
            d = pd.read_parquet(base / "preds" / "h05_l20" / "style6" / f"Y{y}" / "s0.parquet", columns=["date", "symbol", "ret", "code"])
            d = d.merge(ens, on=["date", "symbol"], how="left").dropna(subset=["ret", "pred"])
            d["score"] = d.groupby("date")["pred"].rank(pct=True)
            E = torch.load(base / "checkpoints" / "h05_l20" / "style6" / f"Y{y}" / "stage1_s42.pt", map_location="cpu",
                           weights_only=False)["model"]["quantizer.embedding.weight"].numpy().astype(np.float64)
            for k in parts:
                lab = np.arange(len(E)) if k == "原型" else kmeans_groups(E, k)
                parts[k].append(d.assign(g=lab[d["code"].to_numpy()])[["date", "symbol", "ret", "score", "g"]])
        for k, ps in parts.items():
            # 稳定性按年内算 (码本逐年不同); 其余指标逐日, 合并后平均
            m = day_metrics(pd.concat(ps, ignore_index=True))
            for lag in (5, 20):
                m[f"{lag} 日后同组"] = float(np.mean([_persist(p, lag) for p in ps]))
            rows.append({"域": name, "分组": "512 个原型" if k == "原型" else f"合并成 {k} 组",
                         "日均只数": pd.concat(ps).groupby("date").size().mean(), **m})
            print(rows[-1], flush=True)
    tab = pd.DataFrame(rows)
    tab.to_csv(OUT / "codebook_probe.csv", index=False, encoding="utf-8")
    pd.set_option("display.width", 260)
    print(tab.round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
