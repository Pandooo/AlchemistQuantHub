"""r2 (SPEC 0.3.0: 首分钟含隔夜跳空全局 + 线性相关为主) 对 r1 的逐因子对照。

同一口径的因子按「相关系数类型」配对 (r1 无后缀 = 秩相关, r1 _PEARSON = 线性; r2 无后缀 = 线性, r2 _SPEARMAN = 秩),
这样配对后的差异只来自首分钟口径 (开盘价口径 → 含隔夜跳空)。
输出: rounds/r2/compare_r1_r2.csv + 终端表。

用法: .venv/bin/python3 factor/panyue/xy_hf10_anomaly_dispersion/exploration/compare_r1_r2.py
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
R1, R2 = ROOT / "rounds" / "r1" / "factors", ROOT / "rounds" / "r2" / "factors"

# r2 因子 → (r1 同口径因子, 原文 IC, 原文日 ICIR, 是否受分歧判定首分钟口径影响)
PAIRS = {
    "BAYES_HIGHVOL_ONSET": ("BAYES_HIGHVOL_ONSET", 0.039, 0.51, True),
    "VR_QUANTILE_RESID_CORR": ("VR_QUANTILE_RESID_CORR_PEARSON", 0.048, 0.591, False),
    "HIGHVOL_ONSET": ("HIGHVOL_ONSET", 0.027, 0.41, True),
    "LOWVOL_ONSET": ("LOWVOL_ONSET", 0.028, 0.426, True),
    "SR_DISPERSION_MEAN_VWAP": ("SR_DISPERSION_MEAN_VWAP", 0.029, 0.394, True),
    "BAYES_LOWVOL_ONSET": ("BAYES_LOWVOL_ONSET", 0.008, 0.209, True),
    "SR_DISPERSION_STDNUMTRADES": ("SR_DISPERSION_STDNUMTRADES", 0.027, 0.471, True),
    "SR_DISPERSION_VOLUME_ABSRET_CORR": ("SR_DISPERSION_VOLUME_ABSRET_CORR_PEARSON", 0.028, 0.362, True),
    "LR_BETA2_AFT_MINUS_MOR": ("LR_BETA2_AFT_MINUS_MOR", 0.015, 0.399, False),
    "VR_Q80_RET_CORR": ("VR_Q80_RET_CORR_PEARSON", 0.013, 0.418, False),
    "LR_SCORE_MOR": ("LR_SCORE_MOR", 0.014, 0.36, False),
    "VR_QUANTILE_RESID_CORR_SPEARMAN": ("VR_QUANTILE_RESID_CORR", None, None, False),
    "VR_Q80_RET_CORR_SPEARMAN": ("VR_Q80_RET_CORR", None, None, False),
    "SR_DISPERSION_VOLUME_ABSRET_CORR_SPEARMAN": ("SR_DISPERSION_VOLUME_ABSRET_CORR", None, None, True),
}
SQ = math.sqrt(252)


def _metrics(d: Path) -> dict:
    s = pd.read_parquet(d / "summary.parquet").iloc[0]
    y = pd.read_parquet(d / "summary_by_year.parquet")
    y = y[(y["year"] >= 2018) & (y["year"] <= 2025)]
    return {
        "ic": float(s["ic"]),
        "icir_d": float(s["icir"]) / SQ,
        "ls_cum": float(s["long_short_cumulative_return"]),
        "long_rel_ann": float(s["long_relative_annualized_return"]),
        "yrs_pos": f"{int((y['ic'] > 0).sum())}/{len(y)}",
    }


def _score_corr(a: Path, b: Path, sample: int = 120) -> float:
    """两轮因子值逐日截面秩相关的均值 (等距抽样 sample 天)。"""
    sa, sb = pd.read_parquet(a / "score.parquet"), pd.read_parquet(b / "score.parquet")
    days = sa.index.intersection(sb.index)
    days = days[np.linspace(0, len(days) - 1, min(sample, len(days))).astype(int)]
    cols = sa.columns.intersection(sb.columns)
    out = []
    for d in days:
        x, y = sa.loc[d, cols], sb.loc[d, cols]
        ok = x.notna() & y.notna()
        if ok.sum() > 100:
            out.append(x[ok].rank().corr(y[ok].rank()))
    return float(np.mean(out)) if out else float("nan")


def main() -> None:
    rows = []
    for c2, (c1, p_ic, p_ir, disp) in PAIRS.items():
        d1, d2 = R1 / f"XYHF10_{c1}", R2 / f"XYHF10_{c2}"
        if not (d2 / "summary.parquet").exists():
            print(f"缺 r2 产物: {c2}")
            continue
        m1, m2 = _metrics(d1), _metrics(d2)
        rows.append({
            "因子(r2)": c2, "受分歧判定口径影响": "是" if disp else "否",
            "原文IC": p_ic, "原文日ICIR": p_ir,
            "r1_IC": m1["ic"], "r2_IC": m2["ic"],
            "r1_日ICIR": m1["icir_d"], "r2_日ICIR": m2["icir_d"],
            "r1_逐年为正": m1["yrs_pos"], "r2_逐年为正": m2["yrs_pos"],
            "r1_多头相对年化": m1["long_rel_ann"], "r2_多头相对年化": m2["long_rel_ann"],
            "两轮因子值秩相关": _score_corr(d1, d2),
        })
    df = pd.DataFrame(rows)
    out = ROOT / "rounds" / "r2" / "compare_r1_r2.csv"
    df.to_csv(out, index=False, encoding="utf-8")
    with pd.option_context("display.width", 250, "display.max_columns", 30, "display.float_format", "{:.4f}".format):
        print(df.to_string(index=False))
    print(f"\n→ {out}")


NAMES = {
    "BAYES_HIGHVOL_ONSET": "贝叶斯放量分歧命中", "VR_QUANTILE_RESID_CORR": "上下分位残差相关",
    "HIGHVOL_ONSET": "放量分歧命中", "LOWVOL_ONSET": "缩量分歧命中", "SR_DISPERSION_MEAN_VWAP": "分歧分钟相对均价",
    "BAYES_LOWVOL_ONSET": "贝叶斯缩量分歧命中", "SR_DISPERSION_STDNUMTRADES": "分歧分钟成交笔数离散度",
    "SR_DISPERSION_VOLUME_ABSRET_CORR": "分歧分钟量与波动相关", "LR_BETA2_AFT_MINUS_MOR": "午后减早盘非线性响应",
    "VR_Q80_RET_CORR": "异常放量与收益相关", "LR_SCORE_MOR": "早盘相对市场偏离拟合优度",
}


def plot() -> list[Path]:
    """累计 IC (r1 / r2 / 原文斜率参考线) 与多空累计收益 (r1 / r2), 各 11 个原文因子一张图。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "DejaVu Sans"]   # 本机 matplotlib 无 PingFang SC; DejaVu 兜底负号
    out_dir = ROOT / "rounds" / "r2" / "charts_compare"
    out_dir.mkdir(parents=True, exist_ok=True)
    codes = [c for c in PAIRS if PAIRS[c][1] is not None]
    paths = []
    for kind in ("cum_ic", "long_short"):
        fig, axes = plt.subplots(3, 4, figsize=(20, 12), sharex=False)
        for ax, c2 in zip(axes.flat, codes):
            c1, p_ic, _, disp = PAIRS[c2]
            for rnd, code, color, lab in (("r1", c1, "#9aa0a6", "r1 首分钟不含跳空"), ("r2", c2, "#1a73e8", "r2 首分钟含隔夜跳空")):
                d = (R1 if rnd == "r1" else R2) / f"XYHF10_{code}"
                if kind == "cum_ic":
                    s = pd.read_parquet(d / "ic_series.parquet").iloc[:, 0]
                    y = s.fillna(0).cumsum()
                else:
                    s = pd.read_parquet(d / "long_short_returns.parquet")["long_short_return"]
                    y = (1 + s.fillna(0)).cumprod()
                ax.plot(y.index, y.values, color=color, lw=1.3, label=lab)
            if kind == "cum_ic":
                idx = pd.read_parquet(R2 / f"XYHF10_{c2}" / "ic_series.parquet").index
                ax.plot(idx, p_ic * np.arange(1, len(idx) + 1), color="#d93025", lw=1, ls="--", label=f"原文斜率 (IC {p_ic})")
            else:
                ax.set_yscale("log")
                from matplotlib.ticker import FuncFormatter
                fmt = FuncFormatter(lambda v, _: f"{v:g}")   # 不走 mathtext (其负号不用备用字体)
                ax.yaxis.set_major_formatter(fmt)
                ax.yaxis.set_minor_formatter(FuncFormatter(lambda v, _: f"{v:g}" if f"{v:.0e}"[0] in "25" else ""))
            m1, m2 = _metrics(R1 / f"XYHF10_{c1}"), _metrics(R2 / f"XYHF10_{c2}")
            tag = " [分歧类]" if disp else ""
            ax.set_title(f"{NAMES[c2]}{tag}\nIC r1 {m1['ic']:.4f} → r2 {m2['ic']:.4f} (原文 {p_ic})", fontsize=11)
            ax.grid(alpha=0.3)
            ax.tick_params(labelsize=8)
        axes.flat[0].legend(fontsize=9, loc="upper left")
        axes.flat[-1].axis("off")
        axes.flat[-1].text(0.02, 0.5, ("累计 IC: 逐日 IC 累加 (已按因子方向调整为正)\n" if kind == "cum_ic" else
                                       "多空累计收益: 平台十分组最高组减最低组, 日频调仓, 单边千 1.5\n对数纵轴\n")
                           + "窗口 2017-08-29 ~ 2026-09-30\n(成交笔数离散度 2021-07-09 起)\n相关类因子两轮均为线性相关",
                           fontsize=11, va="center")
        fig.suptitle("兴业高频十 r1 → r2: 首分钟收益含隔夜跳空 (全局)" + (" · 累计 IC" if kind == "cum_ic" else " · 多空累计收益"), fontsize=15)
        fig.tight_layout(rect=(0, 0, 1, 0.96))
        path = out_dir / f"{kind}_r1_vs_r2.png"
        fig.savefig(path, dpi=110)
        plt.close(fig)
        paths.append(path)
        print(f"→ {path}")
    return paths


if __name__ == "__main__":
    import sys
    plot() if "--plot" in sys.argv else main()
