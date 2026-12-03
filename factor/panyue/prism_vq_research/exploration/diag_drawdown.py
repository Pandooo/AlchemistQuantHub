"""r5b 诊断 (SPEC.4.24 追加行 ③): 前 10% 组合的超额按 行业 / 风格 / 个股特有 拆解, 定位 2021 年年中相对回撤的来源。

口径: 每个交易日都当作一次调仓起点, 持有 20 日 (ret_20d = C_{t+20}/C_{t+1} − 1), 前 10% 等权相对当日成分等权, 不扣费。
每日在成分内做一次截面回归: 20 日收益 ~ 行业哑变量 + 11 个 Barra 风格暴露 (成分内标准化, 滞后一日), 得到当期的行业收益与风格收益;
前 10% 的超额 = Σ 行业 (组合权重 − 成分权重) × 行业收益 + Σ 风格 (组合平均暴露 − 成分平均暴露) × 风格收益 + 个股特有 (回归残差在前 10% 内的均值)。三项相加严格等于超额。
用法 (AQH 根目录, PYTHONPATH=项目根):  python .../diag_drawdown.py <打分名...> [--lo 2021-02-01 --hi 2021-09-30]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_r5 as E  # noqa: E402

STY = ["size", "non_linear_size", "beta", "momentum", "residual_volatility", "liquidity", "book_to_price", "earnings_yield", "growth", "leverage", "dividend_yield"]
CN = dict(zip(STY, ["市值", "非线性市值", "贝塔", "动量", "残差波动", "流动性", "账面市值比", "盈利", "成长", "杠杆", "股息"]))


def attribution(s: pd.DataFrame, start: str = "2018-01-01") -> pd.DataFrame:
    """逐日拆解, 返回 index=date, 列 = 超额 / 行业 / 各风格 / 特有 (均为 20 日持有期收益, 未年化)。"""
    B = pd.read_parquet(E.OUT / "inputs" / "barra_hs300.parquet")
    df = E.label_frame()[["date", "symbol", "ret_20d"]].merge(s, on=["date", "symbol"]).merge(B, on=["date", "symbol"]).dropna(subset=["ret_20d", "pred", "industry"])
    df = df[df["date"] >= start]
    rows = []
    for d, x in df.groupby("date"):
        y = x["ret_20d"].to_numpy(np.float64)
        Z = x[STY].fillna(0.0).to_numpy(np.float64)
        Z = (Z - Z.mean(0)) / np.where(Z.std(0) > 0, Z.std(0), 1.0)
        D = pd.get_dummies(x["industry"].astype(int), dtype=float).to_numpy()
        A = np.column_stack([D, Z])
        coef, *_ = np.linalg.lstsq(A, y, rcond=None)
        res = y - A @ coef
        top = (x["pred"].rank(pct=True) > 0.9).to_numpy()
        f_ind, f_sty = coef[: D.shape[1]], coef[D.shape[1]:]
        ind = float(((D[top].mean(0) - D.mean(0)) * f_ind).sum())
        sty = (Z[top].mean(0) - Z.mean(0)) * f_sty
        rows.append({"date": d, "超额": float(y[top].mean() - y.mean()), "行业": ind, **{CN[k]: float(v) for k, v in zip(STY, sty)}, "特有": float(res[top].mean() - res.mean())})
    return pd.DataFrame(rows).set_index("date")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="+")
    ap.add_argument("--lo", default="2021-02-01")
    ap.add_argument("--hi", default="2021-09-30")
    ap.add_argument("--tag", default="dd2021")
    a = ap.parse_args(argv)
    k = 252 / 20
    full, win, mon = {}, {}, {}
    for n in a.names:
        t = attribution(E.score(n))
        t["风格合计"] = t[list(CN.values())].sum(axis=1)
        assert np.allclose(t["超额"], t["行业"] + t["风格合计"] + t["特有"], atol=1e-9)
        full[n] = t.mean() * k
        w = t.loc[a.lo:a.hi]
        win[n] = w.mean() * k
        mon[n] = t.loc["2020-10":"2022-03", ["超额", "行业", "风格合计", "特有"]].resample("ME").mean() * k
        t.to_parquet(E.OUT / "report" / f"{a.tag}_attr_{n.replace(':', '_').replace('#', '_').replace('@', '_')}.parquet")
    pd.set_option("display.width", 260)
    pd.set_option("display.max_columns", 40)
    print("== 2018 年起全样本, 年化 (%)")
    print((pd.DataFrame(full).T * 100).round(1).to_string())
    print(f"== 信号日在 {a.lo} ~ {a.hi} 之间, 年化 (%)")
    print((pd.DataFrame(win).T * 100).round(1).to_string())
    for n in a.names[:3]:
        print(f"== {n}: 逐月 (信号日所在月的均值, 年化 %)")
        print((mon[n] * 100).round(0).T.to_string())
    (pd.DataFrame(full).T * 100).round(2).to_csv(E.OUT / "report" / f"{a.tag}_full.csv", encoding="utf-8")
    (pd.DataFrame(win).T * 100).round(2).to_csv(E.OUT / "report" / f"{a.tag}_window.csv", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
