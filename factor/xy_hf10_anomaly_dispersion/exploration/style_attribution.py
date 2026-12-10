"""风格归因 (SPEC §7.2.3「风格归因」行): 因子最优十分之一组 (等权, 日频) 的十维风格暴露与收益贡献。

暴露与因子收益同取米筐风险模型 (mkt 源 Barra CNE5 无因子收益):
  暴露   ricequant_cn_eq_stock_risk_style_1d_<风格>     (收盘后可得, 用于次日收益 → 滞后一日)
  收益   ricequant_cn_eq_market_risk_factor_return_1d   (当日风格因子收益)
时序 (与平台 entry_lag=1 一致): T 日因子值 → T+1 收盘建仓 → 持有 T+1 收盘 → T+2 收盘;
  当日 d 的组合收益 = 组合 (T = d−2 的分组) 成分在 d 日的等权收益;
  当日 d 的风格贡献 = 组合在 d−1 日的暴露 × d 日风格因子收益。
相对中证全指: 主动暴露 = 组合暴露 − 全市场 A 股市值加权暴露 (中证全指按市值加权的近似);
  主动收益 = 组合收益 - 中证全指收益; 残差 = 主动收益 - Σ 风格贡献 (= 行业 + 个股特异 + 近似误差)。
另做多空 (最优组 - 最差组) 同样分解。收益均为费前。

用法: .venv/bin/python3 factor/panyue/xy_hf10_anomaly_dispersion/exploration/style_attribution.py [--factor SR_DISPERSION_STDNUMTRADES] [--round r2]
输出: rounds/<round>/style_attribution/<因子>/{exposure.csv, contribution_daily.parquet, summary.csv, *.png}
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

ROOT = Path(__file__).resolve().parents[1]
STYLES = ["size", "non_linear_size", "beta", "momentum", "residual_volatility", "liquidity",
          "book_to_price", "earnings_yield", "growth", "leverage"]
STYLE_CN = {"size": "市值", "non_linear_size": "中盘 (非线性市值)", "beta": "贝塔", "momentum": "动量",
            "residual_volatility": "残差波动", "liquidity": "流动性", "book_to_price": "估值 (账面市值比)",
            "earnings_yield": "盈利收益率", "growth": "成长", "leverage": "杠杆"}
N_GROUPS = 10


def _panel(ma: MatrixAdapter, name: str, start: str, end: str, cols=None) -> pd.DataFrame:
    x = ma.get_matrix(name, start=start, end=end, columns=cols, warn_stale=False)
    x.index = pd.DatetimeIndex(x.index).normalize()
    return x[~x.index.duplicated(keep="last")].sort_index()


def run(factor: str, round_name: str, end: str = "2026-07-02") -> Path:
    d = ROOT / "rounds" / round_name / "factors" / f"XYHF10_{factor}"
    # 平台 processed_score 已按方向调整 (负向因子取负号), 最优组恒为处理后值最高的十分之一
    score = pd.read_parquet(d / "processed_score.parquet")
    score.index = pd.DatetimeIndex(score.index).normalize()
    start = str(score.index.min().date())
    ma = MatrixAdapter()
    cols = list(score.columns)
    close = _panel(ma, "ricequant_cn_eq_stock_quote_1d_close", start, end, cols)
    adj = _panel(ma, "ricequant_cn_eq_stock_quote_1d_adj_factor", start, end, cols).reindex_like(close)
    ret = (close * adj).pct_change(fill_method=None)
    cap = _panel(ma, "ricequant_cn_eq_stock_valuation_1d_a_share_market_val", start, end, cols).reindex_like(close)
    expo = {s: _panel(ma, f"ricequant_cn_eq_stock_risk_style_1d_{s}", start, end, cols).reindex_like(close) for s in STYLES}
    fret = _panel(ma, "ricequant_cn_eq_market_risk_factor_return_1d", start, end)[STYLES].reindex(close.index)
    idx = _panel(ma, "ricequant_cn_eq_index_quote_1d_close", start, end, ["000985.SH"]).iloc[:, 0].reindex(close.index)   # 出口列名会被翻译为 XSHG 写法
    mkt_ret = idx.pct_change(fill_method=None)

    days = close.index
    score = score.reindex(days)
    rows, contrib_rows = [], []
    for k in range(2, len(days)):
        t, e, dd = days[k - 2], days[k - 1], days[k]          # 信号日 / 建仓日 (暴露日) / 收益日
        s = score.loc[t].dropna()
        if len(s) < 100 or not np.isfinite(mkt_ret.loc[dd]) or fret.loc[dd].isna().any():
            continue
        n = max(1, len(s) // N_GROUPS)
        top = s.nlargest(n).index
        bot = s.nsmallest(n).index
        r = ret.loc[dd]
        w = cap.loc[e]
        X = pd.DataFrame({st: expo[st].loc[e] for st in STYLES})
        okm = X.notna().all(1) & w.notna() & (w > 0)
        x_mkt = (X[okm].mul(w[okm], axis=0).sum() / w[okm].sum())
        x_top, x_bot = X.loc[top].mean(), X.loc[bot].mean()
        f = fret.loc[dd]
        r_top, r_bot = r.loc[top].mean(), r.loc[bot].mean()
        act = x_top - x_mkt
        ls = x_top - x_bot
        rows.append({"date": dd, **{f"long_{st}": x_top[st] for st in STYLES}, **{f"act_{st}": act[st] for st in STYLES},
                     **{f"ls_{st}": ls[st] for st in STYLES}})
        c_act, c_ls = act * f, ls * f
        contrib_rows.append({"date": dd, "long_ret": r_top, "mkt_ret": mkt_ret.loc[dd], "active_ret": r_top - mkt_ret.loc[dd],
                             "ls_ret": r_top - r_bot,
                             **{f"act_{st}": c_act[st] for st in STYLES}, "act_resid": (r_top - mkt_ret.loc[dd]) - c_act.sum(),
                             **{f"ls_{st}": c_ls[st] for st in STYLES}, "ls_resid": (r_top - r_bot) - c_ls.sum()})
    ex = pd.DataFrame(rows).set_index("date")
    cb = pd.DataFrame(contrib_rows).set_index("date")
    out = ROOT / "rounds" / round_name / "style_attribution" / factor
    out.mkdir(parents=True, exist_ok=True)
    ex.to_parquet(out / "exposure_daily.parquet")
    cb.to_parquet(out / "contribution_daily.parquet")
    ann = 252 / len(cb)
    summ = pd.DataFrame({
        "风格": [STYLE_CN[s] for s in STYLES] + ["残差 (行业+个股特异)", "合计"],
        "多头平均暴露": [ex[f"long_{s}"].mean() for s in STYLES] + [np.nan, np.nan],
        "相对中证全指主动暴露": [ex[f"act_{s}"].mean() for s in STYLES] + [np.nan, np.nan],
        "相对中证全指年化贡献": [cb[f"act_{s}"].sum() * ann for s in STYLES] + [cb["act_resid"].sum() * ann, cb["active_ret"].sum() * ann],
        "多空暴露差": [ex[f"ls_{s}"].mean() for s in STYLES] + [np.nan, np.nan],
        "多空年化贡献": [cb[f"ls_{s}"].sum() * ann for s in STYLES] + [cb["ls_resid"].sum() * ann, cb["ls_ret"].sum() * ann],
    })
    summ.to_csv(out / "summary.csv", index=False, encoding="utf-8")
    print(f"窗口 {cb.index.min().date()} ~ {cb.index.max().date()} ({len(cb)} 天); 年化为日贡献算术和 ×252/天数, 费前")
    with pd.option_context("display.width", 200, "display.float_format", "{:+.4f}".format):
        print(summ.to_string(index=False))
    _plot(ex, cb, out, factor)
    return out


def _plot(ex: pd.DataFrame, cb: pd.DataFrame, out: Path, factor: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    colors = plt.cm.tab10(np.arange(10))
    fig, axes = plt.subplots(2, 2, figsize=(18, 11))
    for ax, key, title in ((axes[0, 0], "act", "相对中证全指的主动暴露 (20 日均线)"), (axes[0, 1], "ls", "多空暴露差 (最优组 - 最差组, 20 日均线)")):
        for i, s in enumerate(STYLES):
            ax.plot(ex.index, ex[f"{key}_{s}"].rolling(20, min_periods=5).mean(), color=colors[i], lw=1.2, label=STYLE_CN[s])
        ax.axhline(0, color="black", lw=0.6)
        ax.set_title(title, fontsize=12)
        ax.grid(alpha=0.3)
    axes[0, 0].legend(fontsize=8, ncol=2, loc="lower left")
    for ax, key, total, title in ((axes[1, 0], "act", "active_ret", "相对中证全指收益的累计拆分 (费前)"), (axes[1, 1], "ls", "ls_ret", "多空收益的累计拆分 (费前)")):
        ax.plot(cb.index, cb[total].cumsum(), color="black", lw=2, label="合计")
        ax.plot(cb.index, cb[f"{key}_resid"].cumsum(), color="#5f6368", lw=1.6, ls="--", label="残差 (行业+个股特异)")
        for i, s in enumerate(STYLES):
            ax.plot(cb.index, cb[f"{key}_{s}"].cumsum(), color=colors[i], lw=1.1, label=STYLE_CN[s])
        ax.axhline(0, color="black", lw=0.6)
        ax.set_title(title + " · 日收益累加", fontsize=12)
        ax.grid(alpha=0.3)
    axes[1, 0].legend(fontsize=8, ncol=2, loc="upper left")
    fig.suptitle(f"兴业高频十 · {factor} 最优十分之一组 (等权, 日频) 风格归因 · 米筐风险模型", fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    path = out / "style_attribution.png"
    fig.savefig(path, dpi=110)
    plt.close(fig)
    print(f"→ {path}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--factor", default="SR_DISPERSION_STDNUMTRADES")
    ap.add_argument("--round", default="r2")
    a = ap.parse_args()
    run(a.factor, a.round)
