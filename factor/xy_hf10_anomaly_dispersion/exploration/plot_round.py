"""单轮回测汇报图 (时序为主体): IC 时序 / 多头绝对净值 / 多头相对净值, 每个因子一个子图。

读平台标准产物 (`ic_series.parquet` / `long_nav.parquet` / `summary.parquet` / `processed_score.parquet` / `params.json`),
不重算任何回测数值; 本地只做两件事: ① 调仓期 > 1 时多头主线取各调仓起点净值的逐日平均 (平台轻量引擎 long_nav 只取第 0 个起点);
② 估算多头换手 (最优组相隔一个调仓期的成分变化) → 费用拖累 = 换手 × 买卖双边千 1.5 × 年交易日 ÷ 调仓期。

用法:
  .venv/bin/python3 factor/panyue/xy_hf10_anomaly_dispersion/exploration/plot_round.py --round r2 --set paper
  .venv/bin/python3 factor/panyue/xy_hf10_anomaly_dispersion/exploration/plot_round.py --round r3 --set paper --compare r2   # 20 日调仓, 叠日频灰线
  .venv/bin/python3 factor/panyue/xy_hf10_anomaly_dispersion/exploration/plot_round.py --round r9 --set l2 --family-round r3 # L2 20 日, 叠同族原文灰线
  .venv/bin/python3 factor/panyue/xy_hf10_anomaly_dispersion/exploration/plot_round.py --round r10 --set cmp --family-round r10 # 合成 vs 同轮基线
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
COST_ROUND_TRIP = 0.003          # P13: 单边千 1.5, 买卖双边
TRADING_DAYS = 244

SETS = {
    "paper": [
        ("BAYES_HIGHVOL_ONSET", "贝叶斯放量分歧命中"), ("VR_QUANTILE_RESID_CORR", "上下分位残差相关"),
        ("HIGHVOL_ONSET", "放量分歧命中"), ("LOWVOL_ONSET", "缩量分歧命中"),
        ("SR_DISPERSION_MEAN_VWAP", "分歧分钟相对均价"), ("BAYES_LOWVOL_ONSET", "贝叶斯缩量分歧命中"),
        ("SR_DISPERSION_STDNUMTRADES", "分歧分钟成交笔数离散度"), ("SR_DISPERSION_VOLUME_ABSRET_CORR", "分歧分钟量与波动相关"),
        ("LR_BETA2_AFT_MINUS_MOR", "午后减早盘非线性响应"), ("VR_Q80_RET_CORR", "异常放量与收益相关"),
        ("LR_SCORE_MOR", "早盘相对市场偏离拟合优度"),
    ],
    "l2": [
        ("L2_TAKERBUY_ONSET", "主动买异常后分歧概率"), ("L2_TAKERSELL_ONSET", "主动卖异常后分歧概率"),
        ("L2_NEWORDER_ONSET", "新增委托异常后分歧概率"), ("L2_CANCEL_ONSET", "撤单异常后分歧概率"),
        ("L2_HIGHVOL_BUY_MINUS_SELL_ONSET", "放量按主动方向拆分"), ("L2_DISP_TAKER_IMBALANCE", "分歧分钟主动买卖失衡"),
        ("L2_DISP_CANCEL_RATIO", "分歧分钟撤单相对委托"), ("L2_DISP_FASTCANCEL_SHARE", "分歧分钟快撤占比"),
        ("L2_CANCEL_QUANTILE_RESID_CORR", "撤单上下分位残差相关"), ("L2_NEWORDER_QUANTILE_RESID_CORR", "委托上下分位残差相关"),
    ],
    "cmp": [   # SPEC §10.5 合成对照; 灰线基线 = 同轮同窗口只含原文因子的合成 / 单因子
        ("CMP_HV_TAKERBUY", "贝叶斯放量 + 主动买异常"), ("CMP_HV_TAKERSELL", "贝叶斯放量 + 主动卖异常"),
        ("CMP_HV_NEWORDER", "贝叶斯放量 + 新增委托异常"), ("CMP_HV_CANCEL", "贝叶斯放量 + 撤单异常"),
        ("CMP_HV_HIGHVOL_BUY_MINUS_SELL", "贝叶斯放量 + 放量方向拆分"), ("CMP_SR_DISP_TAKER_IMBALANCE", "分歧分钟三因子 + 主动买卖失衡"),
        ("CMP_SR_DISP_CANCEL_RATIO", "分歧分钟三因子 + 撤单相对委托"), ("CMP_SR_DISP_FASTCANCEL_SHARE", "分歧分钟三因子 + 快撤占比"),
        ("CMP_VR_CANCEL_QRC", "上下分位残差相关 + 撤单版"), ("CMP_VR_NEWORDER_QRC", "上下分位残差相关 + 委托版"),
        ("CMP_ALL_PAPER_L2", "原文 11 + L2 10 总合成"),
    ],
}
BASE_NAMES = {"CMP_SR_PAPER": "分歧分钟三因子合成", "CMP_ALL_PAPER": "原文 11 因子合成"}


def _setup_fonts():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager as fm
    have = {f.name for f in fm.fontManager.ttflist}
    cjk = next((f for f in ("Hiragino Sans GB", "Heiti TC", "STHeiti", "Arial Unicode MS") if f in have), None)
    if cjk is None:
        raise RuntimeError("matplotlib 找不到可用中文字体")
    plt.rcParams["font.sans-serif"] = [cjk, "DejaVu Sans"]   # DejaVu 兜底负号等符号
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def _params(d: Path) -> dict:
    p = json.load(open(d / "params.json", encoding="utf-8"))
    return p.get("backtest", p)


# L2 扩展 (SPEC §10.3 方向不预设, 一律 direction=high 回测): 多头组按 IC 符号取 —— IC < 0 时取处理后值最低的十分之一 (G1)。
# 灰线对照 = 同族原文因子 (SPEC §10.4 增量检验的同族; SR 三个取同窗口 IC 最高的「分歧分钟量与波动相关」) 在同一窗口的多头。
FAMILY_REF = {
    **{c: "BAYES_HIGHVOL_ONSET" for c in ("L2_TAKERBUY_ONSET", "L2_TAKERSELL_ONSET", "L2_NEWORDER_ONSET", "L2_CANCEL_ONSET",
                                          "L2_HIGHVOL_BUY_MINUS_SELL_ONSET")},
    **{c: "SR_DISPERSION_VOLUME_ABSRET_CORR" for c in ("L2_DISP_TAKER_IMBALANCE", "L2_DISP_CANCEL_RATIO", "L2_DISP_FASTCANCEL_SHARE")},
    **{c: "VR_QUANTILE_RESID_CORR" for c in ("L2_CANCEL_QUANTILE_RESID_CORR", "L2_NEWORDER_QUANTILE_RESID_CORR")},
    # 合成对照 (§10.5): 基线在同一轮
    **{c: "BAYES_HIGHVOL_ONSET" for c in ("CMP_HV_TAKERBUY", "CMP_HV_TAKERSELL", "CMP_HV_NEWORDER", "CMP_HV_CANCEL",
                                          "CMP_HV_HIGHVOL_BUY_MINUS_SELL")},
    **{c: "CMP_SR_PAPER" for c in ("CMP_SR_DISP_TAKER_IMBALANCE", "CMP_SR_DISP_CANCEL_RATIO", "CMP_SR_DISP_FASTCANCEL_SHARE")},
    **{c: "VR_QUANTILE_RESID_CORR" for c in ("CMP_VR_CANCEL_QRC", "CMP_VR_NEWORDER_QRC")},
    "CMP_ALL_PAPER_L2": "CMP_ALL_PAPER",
}


def _bottom_side(d: Path) -> bool:
    """IC 为负 → 多头取最低组。原文因子已按方向调整, IC 恒为正, 不受影响。"""
    return float(pd.read_parquet(d / "summary.parquet").iloc[0]["ic"]) < 0


def _long_turnover(d: Path, period: int) -> float:
    """多头组 (十分组) 相隔一个调仓期的成分变化均值 (单边; 遍历所有起点)。
    平台 processed_score 已按方向调整 (负向因子取负号), 最优组为处理后值最高的十分之一; IC < 0 时取最低的十分之一。"""
    s = pd.read_parquet(d / "processed_score.parquet")
    bp = _params(d)
    n_groups = int(bp.get("n_groups", 10))
    bottom = _bottom_side(d)
    tops: list[set | None] = []
    for _, row in s.iterrows():
        r = row.dropna()
        if len(r) < 100:
            tops.append(None)
            continue
        k = max(1, len(r) // n_groups)
        tops.append(set((r.nsmallest(k) if bottom else r.nlargest(k)).index))
    tos = [1 - len(a & b) / len(b) for a, b in zip(tops[:-period], tops[period:]) if a and b]
    return float(np.mean(tos)) if tos else float("nan")


def _long_paths(d: Path, period: int) -> tuple[pd.Series, pd.DataFrame | None, pd.Series]:
    """(多头净值主线, 各起点净值 或 None, 基准净值)。调仓期 > 1 时主线 = 各起点净值逐日平均 (平台轻量引擎的 long_nav 只取第 0 个起点)。
    IC < 0 时多头 = 最低组 group_nav 第一列; 平台只给最高组的各起点净值, 故此时只有第 0 个起点。"""
    ln = pd.read_parquet(d / "long_nav.parquet")
    bench = ln["benchmark_nav"]
    if _bottom_side(d):
        g = pd.read_parquet(d / "group_nav.parquet")
        return g[g.columns[0]].reindex(ln.index), None, bench
    if period > 1 and (d / "start_offset_long_nav.parquet").exists():
        off = pd.read_parquet(d / "start_offset_long_nav.parquet").reindex(ln.index)
        return off.mean(axis=1), off, bench
    return ln["long_nav"], None, bench


def _ann(nav: pd.Series) -> float:
    nav = nav.dropna()
    return float(nav.iloc[-1] / nav.iloc[0]) ** (252 / max(len(nav) - 1, 1)) - 1


def _family_paths(family_round: str, code: str, idx: pd.DatetimeIndex) -> tuple[pd.Series, pd.Series] | None:
    """同族原文因子在 family_round 的多头净值与基准净值, 截到 idx 的首末日并以首日为 1。"""
    ref = FAMILY_REF.get(code)
    d = ROOT / "rounds" / family_round / "factors" / f"XYHF10_{ref}"
    if ref is None or not (d / "long_nav.parquet").exists():
        return None
    long, _, bench = _long_paths(d, int(_params(d).get("rebalance_period", 1)))
    long, bench = long.loc[idx[0]:idx[-1]], bench.loc[idx[0]:idx[-1]]
    return long / long.iloc[0], bench / bench.iloc[0]


def plot(round_name: str, which: str, compare: str | None = None, family_round: str | None = None) -> list[Path]:
    plt = _setup_fonts()
    import matplotlib.dates as mdates
    fac = ROOT / "rounds" / round_name / "factors"
    cmp_fac = ROOT / "rounds" / compare / "factors" if compare else None
    names = {**dict(SETS["paper"]), **BASE_NAMES}
    ref_lab = "基线 (只含原文因子)" if which == "cmp" else "同族原文因子"
    items = [(c, n) for c, n in SETS[which] if (fac / f"XYHF10_{c}" / "summary.parquet").exists()]
    out_dir = ROOT / "rounds" / round_name / "charts_report"
    out_dir.mkdir(parents=True, exist_ok=True)
    ncol = 4
    nrow = math.ceil(len(items) / ncol)
    meta, period = {}, 1
    for c, _ in items:
        d = fac / f"XYHF10_{c}"
        period = int(_params(d).get("rebalance_period", 1))
        s = pd.read_parquet(d / "summary.parquet").iloc[0]
        long, _, bench = _long_paths(d, period)
        to = _long_turnover(d, period)
        meta[c] = {"ic": float(s["ic"]), "icir_p": float(s["icir"]) / math.sqrt(252 / period),   # 平台按 √(252/调仓期) 年化, 还原为每期
                   "long_group": "最低组" if _bottom_side(d) else "最高组",
                   "long_ann": _ann(long), "rel_ann": _ann(long / bench),
                   "turnover_per_rebalance": to, "drag": to * COST_ROUND_TRIP * TRADING_DAYS / period}
        fam = _family_paths(family_round, c, long.index) if family_round else None
        if fam is not None:
            meta[c].update({"family": FAMILY_REF[c], "family_long_ann": _ann(fam[0]), "family_rel_ann": _ann(fam[0] / fam[1])})
    freq = "日频调仓" if period == 1 else f"{period} 日调仓 (主线 = {period} 个调仓起点平均, 色带 = 起点间最高到最低; 最低组只有第 0 个起点)"
    cmp_lab = f"灰线: {compare} 日频" if compare else (f"灰线: {ref_lab} ({family_round}, 同窗口)" if family_round else "")
    grp = "多头组 (IC 为正取最高十分之一, 为负取最低十分之一)" if which == "l2" else "最优十分之一组"
    paths = []
    for kind, title in (("ic", f"IC 时序 ({period} 日收益; 柱: 月均 IC; 线: 累计 IC{'÷' + str(period) if period > 1 else ''}, 右轴)"),
                        ("long_abs", f"多头绝对净值 ({grp}, 等权, {freq}, 扣单边千 1.5)"),
                        ("long_rel", f"多头相对净值 (多头组 ÷ 中证全指 000985; {freq})")):
        fig, axes = plt.subplots(nrow, ncol, figsize=(5 * ncol, 3.9 * nrow), squeeze=False)
        for ax, (c, name) in zip(axes.flat, items):
            d = fac / f"XYHF10_{c}"
            m = meta[c]
            if kind == "ic":
                ic = pd.read_parquet(d / "ic_series.parquet").iloc[:, 0].dropna()
                mon = ic.groupby(ic.index.to_period("M")).mean()
                x = mon.index.to_timestamp()
                ax.bar(x, mon.values, width=25, color=np.where(mon.values >= 0, "#1e8e3e", "#d93025"), alpha=0.75)
                ax.axhline(m["ic"], color="#5f6368", ls="--", lw=0.9)
                ax.axhline(0, color="black", lw=0.6)
                ax.set_ylabel("月均 IC", fontsize=9)
                ax2 = ax.twinx()
                ax2.plot(ic.index, ic.cumsum().values / period, color="#1a73e8", lw=1.2)
                ax2.tick_params(labelsize=8, colors="#1a73e8")
                sub = f"IC {m['ic']:.4f} · {'日' if period == 1 else '每期'} ICIR {m['icir_p']:.3f}"
            else:
                long, off, bench = _long_paths(d, period)
                if kind == "long_abs":
                    y, band = long, off
                    ax.plot(bench.index, bench.values, color="black", lw=1, ls="--", label="中证全指")
                    sub = f"多头年化 {m['long_ann']:+.1%} · 估算费用拖累 {m['drag']:.1%}/年"
                else:
                    y = long / bench
                    band = off.divide(bench, axis=0) if off is not None else None
                    ax.axhline(1, color="black", lw=0.6)
                    sub = f"相对年化 {m['rel_ann']:+.1%} · 每次调仓换手 {m['turnover_per_rebalance']:.0%}"
                if band is not None:
                    ax.fill_between(y.index, band.min(axis=1), band.max(axis=1), color="#1a73e8" if kind == "long_abs" else "#e37400", alpha=0.18, lw=0)
                ax.plot(y.index, y.values, color="#1a73e8" if kind == "long_abs" else "#e37400", lw=1.3, label=f"多头 ({period} 日)")
                if cmp_fac is not None and (cmp_fac / f"XYHF10_{c}" / "long_nav.parquet").exists():
                    cl = pd.read_parquet(cmp_fac / f"XYHF10_{c}" / "long_nav.parquet")
                    cy = cl["long_nav"] if kind == "long_abs" else cl["long_relative_nav"]
                    ax.plot(cy.index, cy.values, color="#9aa0a6", lw=1, label=f"多头 ({compare} 日频)")
                fam = _family_paths(family_round, c, y.index) if family_round else None
                if fam is not None:
                    fy = fam[0] if kind == "long_abs" else fam[0] / fam[1]
                    ax.plot(fy.index, fy.values, color="#9aa0a6", lw=1, label=ref_lab)
                    sub += f"\n{'基线' if which == 'cmp' else '同族原文'} {names.get(FAMILY_REF[c], FAMILY_REF[c])}: " + (
                        f"{meta[c]['family_long_ann']:+.1%}" if kind == "long_abs" else f"{meta[c]['family_rel_ann']:+.1%}")
                if m["long_group"] == "最低组":
                    sub = "[多头 = 最低组] " + sub
            ax.set_title(f"{name}\n{sub}", fontsize=10.5)
            ax.grid(alpha=0.3)
            ax.tick_params(labelsize=8)
            ax.xaxis.set_major_locator(mdates.YearLocator())
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        if kind != "ic":
            axes.flat[0].legend(fontsize=8, loc="upper left")
        for ax in list(axes.flat)[len(items):]:
            ax.axis("off")
        fig.suptitle(f"兴业高频十 {round_name} · {title}" + (f" · {cmp_lab}" if cmp_lab and kind != "ic" else ""), fontsize=13)
        fig.tight_layout(rect=(0, 0, 1, 0.96))
        path = out_dir / f"{which}_{kind}.png"
        fig.savefig(path, dpi=110)
        plt.close(fig)
        paths.append(path)
        print(f"→ {path}")
    pd.DataFrame(meta).T.to_csv(out_dir / f"{which}_meta.csv", encoding="utf-8")
    return paths


def plot_rel_benchmark(round_name: str, which: str, code: str, bm_name: str) -> Path:
    """多头相对另一只现成指数的净值 (主线), 叠加相对中证全指 (灰线); 定义同平台 long_relative_nav = 多头净值 ÷ 基准净值。"""
    from quant_core.matrix import MatrixAdapter
    plt = _setup_fonts()
    fac = ROOT / "rounds" / round_name / "factors"
    items = [(c, n) for c, n in SETS[which] if (fac / f"XYHF10_{c}" / "summary.parquet").exists()]
    idx = MatrixAdapter().get_matrix("ricequant_cn_eq_index_quote_1d_close", start="2010-01-01", columns=[code], warn_stale=False)[code]
    idx.index = pd.DatetimeIndex(idx.index)
    ncol = 4
    nrow = math.ceil(len(items) / ncol)
    fig, axes = plt.subplots(nrow, ncol, figsize=(5 * ncol, 3.9 * nrow), squeeze=False)
    rows, period = [], 1
    for ax, (c, name) in zip(axes.flat, items):
        d = fac / f"XYHF10_{c}"
        period = int(_params(d).get("rebalance_period", 1))
        long, off, bench = _long_paths(d, period)
        bm = idx.reindex(long.index).ffill()
        bm = bm / bm.dropna().iloc[0]
        rel = long / bm
        rel_cs = long / bench
        if off is not None:
            band = off.divide(bm, axis=0)
            ax.fill_between(rel.index, band.min(axis=1), band.max(axis=1), color="#e37400", alpha=0.18, lw=0)
        ax.plot(rel_cs.index, rel_cs.values, color="#9aa0a6", lw=1, label="相对中证全指")
        ax.plot(rel.index, rel.values, color="#e37400", lw=1.3, label=f"相对{bm_name}")
        ax.axhline(1, color="black", lw=0.6)
        a_bm, a_cs = _ann(rel), _ann(rel_cs)
        rows.append({"因子": name, f"相对{bm_name}年化": a_bm, "相对中证全指年化": a_cs, "多头年化": _ann(long)})
        ax.set_title(f"{name}\n相对{bm_name} {a_bm:+.1%} · 相对中证全指 {a_cs:+.1%}", fontsize=10.5)
        ax.grid(alpha=0.3)
        ax.tick_params(labelsize=8)
    axes.flat[0].legend(fontsize=8, loc="upper left")
    for ax in list(axes.flat)[len(items):]:
        ax.axis("off")
    bm_ann = _ann(idx.loc[long.index[0]:long.index[-1]])
    freq = "日频调仓" if period == 1 else f"{period} 日调仓 (主线 = {period} 个调仓起点平均, 色带 = 起点间最高到最低)"
    fig.suptitle(f"兴业高频十 {round_name} · 多头相对净值: ÷ {bm_name} ({code}, 同期年化 {bm_ann:+.1%}) · {freq}", fontsize=13)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    out_dir = ROOT / "rounds" / round_name / "charts_report"
    path = out_dir / f"{which}_long_rel_{code.replace('.', '_')}.png"
    fig.savefig(path, dpi=110)
    plt.close(fig)
    pd.DataFrame(rows).to_csv(out_dir / f"{which}_long_rel_{code.replace('.', '_')}.csv", index=False, encoding="utf-8")
    print(f"→ {path}")
    return path


def plot_domain_long_abs(code: str, name: str, domains: list[tuple[str, str, str, str]], tag: str) -> Path:
    """同一因子在若干股票池的多头绝对净值: 每个池一个面板, 日频 (蓝) + 20 日调仓 (橙, 起点平均 + 色带) + 基准 (黑虚线)。
    domains: [(域名, 日频轮次, 20 日轮次, 基准名)]"""
    plt = _setup_fonts()
    fig, axes = plt.subplots(1, len(domains), figsize=(8 * len(domains), 5.4), squeeze=False)
    rows = []
    for ax, (dom, r_d, r_20, bm_name) in zip(axes.flat, domains):
        lines = []
        for rnd, color, lab in ((r_d, "#1a73e8", "日频调仓"), (r_20, "#e37400", "20 日调仓")):
            d = ROOT / "rounds" / rnd / "factors" / f"XYHF10_{code}"
            period = int(_params(d).get("rebalance_period", 1))
            long, off, bench = _long_paths(d, period)
            if off is not None:
                ax.fill_between(long.index, off.min(axis=1), off.max(axis=1), color=color, alpha=0.18, lw=0)
            ax.plot(long.index, long.values, color=color, lw=1.4, label=f"多头 {lab}")
            ic = float(pd.read_parquet(d / "summary.parquet").iloc[0]["ic"])
            rows.append({"股票池": dom, "调仓": lab, "IC": ic, "多头年化": _ann(long), f"基准年化": _ann(bench), "相对基准年化": _ann(long / bench)})
            lines.append(f"{lab}: 年化 {_ann(long):+.1%} · 相对 {_ann(long / bench):+.1%} · IC {ic:.3f}")
        ax.plot(bench.index, bench.values, color="black", lw=1, ls="--", label=f"{bm_name} (年化 {_ann(bench):+.1%})")
        ax.axhline(1, color="#9aa0a6", lw=0.6)
        ax.set_title(f"{dom}\n" + "\n".join(lines), fontsize=11)
        ax.legend(fontsize=9, loc="upper left")
        ax.grid(alpha=0.3)
        ax.tick_params(labelsize=9)
    fig.suptitle(f"兴业高频十 · {name} · 多头绝对净值 (最优十分之一组, 等权, 扣单边千 1.5; 20 日调仓主线 = 20 个起点平均, 色带 = 起点间最高到最低)", fontsize=12.5)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    out_dir = ROOT / "rounds" / domains[0][1] / "charts_report"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{tag}_long_abs.png"
    fig.savefig(path, dpi=110)
    plt.close(fig)
    pd.DataFrame(rows).to_csv(out_dir / f"{tag}_long_abs.csv", index=False, encoding="utf-8")
    print(f"→ {path}")
    return path


# SPEC §10.5 合成对照汇总图: 每行一组对照, 每列一个 (股票池 × 调仓); 线 = 多头组 ÷ 该轮基准 的相对净值
PAIR_ROWS = [
    ("总合成", [("CMP_ALL_PAPER", "原文 11 因子", "#9aa0a6", "-"), ("CMP_ALL_PAPER_REWEIGHT", "权重对照 (全为原文因子)", "black", "--"),
             ("CMP_ALL_PAPER_L2", "原文 11 + L2 10", "#e37400", "-")]),
    ("分歧分钟族", [("CMP_SR_PAPER", "分歧分钟三因子", "#9aa0a6", "-"), ("CMP_SR_DISP_FASTCANCEL_SHARE", "三因子 + 快撤占比", "#e37400", "-"),
               ("L2_DISP_FASTCANCEL_SHARE", "快撤占比单独", "#1a73e8", ":")]),
    ("上下分位残差相关族", [("VR_QUANTILE_RESID_CORR", "原文 (成交量版)", "#9aa0a6", "-"), ("CMP_VR_CANCEL_QRC", "原文 + 撤单版", "#e37400", "-"),
                    ("L2_CANCEL_QUANTILE_RESID_CORR", "撤单版单独", "#1a73e8", ":"), ("L2_NEWORDER_QUANTILE_RESID_CORR", "委托版单独", "#1e8e3e", ":")]),
]


def plot_pairs(cols: list[tuple[str, str, str, str]], tag: str, out_round: str) -> Path:
    """cols: [(列标题, 合成所在轮次, L2 单因子所在轮次, 基准名)]。L2 单因子 IC 为负时按 _long_paths 取最低组。"""
    plt = _setup_fonts()
    import matplotlib.dates as mdates
    fig, axes = plt.subplots(len(PAIR_ROWS), len(cols), figsize=(5.6 * len(cols), 4.3 * len(PAIR_ROWS)), squeeze=False)
    rows = []
    for i, (row_name, lines) in enumerate(PAIR_ROWS):
        for j, (col_name, r_cmp, r_l2, bm) in enumerate(cols):
            ax = axes[i, j]
            txt = []
            for code, name, color, ls in lines:
                d = ROOT / "rounds" / (r_l2 if code.startswith("L2_") else r_cmp) / "factors" / f"XYHF10_{code}"
                if not (d / "long_nav.parquet").exists():
                    continue
                period = int(_params(d).get("rebalance_period", 1))
                long, _, bench = _long_paths(d, period)
                rel = (long / bench).dropna()
                a = _ann(rel)
                ic = float(pd.read_parquet(d / "summary.parquet").iloc[0]["ic"])
                ax.plot(rel.index, rel.values, color=color, ls=ls, lw=1.5 if color == "#e37400" else 1.1, label=name)
                txt.append(f"{name} {a:+.1%}")
                rows.append({"对照组": row_name, "股票池×调仓": col_name, "对象": name, "代码": code, "IC": ic,
                             "多头组": "最低组" if _bottom_side(d) else "最高组", "多头年化": _ann(long), "相对基准年化": a})
            ax.axhline(1, color="black", lw=0.6)
            ax.set_title(f"{row_name} · {col_name}\n" + "\n".join(" / ".join(txt[k:k + 2]) for k in range(0, len(txt), 2)), fontsize=9.5)
            ax.grid(alpha=0.3)
            ax.tick_params(labelsize=8)
            ax.xaxis.set_major_locator(mdates.YearLocator())
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
            if j == 0:
                ax.legend(fontsize=8, loc="upper left")
    bms = " / ".join(dict.fromkeys(c[3] for c in cols))
    fig.suptitle(f"兴业高频十 · 合成对照: 多头组相对基准净值 ({bms}; 扣单边千 1.5; 20 日调仓 = 20 个起点平均; L2 单因子 IC 为负时多头取最低组)", fontsize=12.5)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    out_dir = ROOT / "rounds" / out_round / "charts_report"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{tag}.png"
    fig.savefig(path, dpi=105)
    plt.close(fig)
    pd.DataFrame(rows).to_csv(out_dir / f"{tag}.csv", index=False, encoding="utf-8")
    print(f"→ {path}")
    return path


PAIR_COLS = {
    "market": [("全市场 · 日频", "r10", "r8", "中证全指"), ("全市场 · 20 日", "r11", "r9", "中证全指")],
    "domain": [("沪深300 · 日频", "r12", "r12", "沪深300"), ("沪深300 · 20 日", "r13", "r13", "沪深300"),
               ("中证1800 · 日频", "r14", "r14", "中证全指"), ("中证1800 · 20 日", "r15", "r15", "中证全指")],
}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", choices=sorted(PAIR_COLS), default=None, help="合成对照汇总图 (§10.5): market = r10/r11 + r8/r9, domain = r12-r15")
    ap.add_argument("--round", default=None)
    ap.add_argument("--set", choices=sorted(SETS), default="paper")
    ap.add_argument("--compare", default=None, help="叠加另一轮 (如日频 r2) 的多头净值灰线")
    ap.add_argument("--benchmark", default=None, help="只出相对该现成指数的多头净值图, 如 866007.RI")
    ap.add_argument("--benchmark-name", default=None)
    ap.add_argument("--family-round", default=None, help="L2 集: 叠加同族原文因子在该轮 (日频 r2 / 20 日 r3) 同窗口的多头灰线")
    a = ap.parse_args()
    if a.pairs:
        plot_pairs(PAIR_COLS[a.pairs], f"cmp_pairs_{a.pairs}", PAIR_COLS[a.pairs][0][1])
    elif a.round is None:
        ap.error("--round 必填 (除非用 --pairs)")
    elif a.benchmark:
        plot_rel_benchmark(a.round, a.set, a.benchmark, a.benchmark_name or a.benchmark)
    else:
        plot(a.round, a.set, a.compare, a.family_round)
