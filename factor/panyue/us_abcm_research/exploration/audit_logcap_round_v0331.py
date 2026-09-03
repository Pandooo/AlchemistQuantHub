#!/usr/bin/env python3
"""v0.3.31 logcap 轮次事后审计 (只读, 不训练, 不改任何研究口径)。

★ 本脚本审计的是 **r3 / v0331 轮次**的既有产物, 因此保留旧的 month_end / week_end
分组档名与 20 日窗口读数 —— 那是 r3 产物的真实结构, 不是待修的残留。
SPEC 0.3.32 起新轮次改用 hold_short / hold_long, 新轮审计应另写脚本。

只消费 r3 已落地产物:
  · rounds/r3/results/market_cap_distribution/*_observations.csv   (CN/US 市值-收益横截面)
  · rounds/r3/results/.../group_diagnostics/{month_end,week_end}/membership.parquet
  · rounds/r3/checkpoints/.../seed_990203.epoch_metrics.jsonl

回答四问:
  A. 剔非正股后, 美股「市值-波动」结构是否仍与 A 股不同
  B. 等权 / log1p(cap) / 线性市值 三种权重下, R² 分母 (SST) 被哪一档市值占据
  C. 分组组合在四种权重方案下的净值与单调性; 数据异常标的的权重与收益贡献
  D. 逐 epoch 学习过程审计 (加权 R² / 等权 R² / IC / 梯度 的走势是否自洽)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SUITE = "common_stock_logcap_r2_v0329/common_logcap_r2"
VARIANT = "us_abcm_daily_r3_ohlcv_ohlc4_ex_atri"
GROUP_ROOT = ROOT / "rounds/r3/results/stage1_diagnostic" / SUITE / VARIANT / "2019/group_diagnostics"
EPOCH_METRICS = (
    ROOT / "rounds/r3/checkpoints/stage1_diagnostic" / SUITE / VARIANT / "2019"
    / "seed_990203.epoch_metrics.jsonl"
)
MCAP_DIR = ROOT / "rounds/r3/results/market_cap_distribution"

# 数据异常判据 (三条独立证据, 取并集)
PRICE_SCALE_LIMIT = 5_000.0     # 复权价上限; 2019 年真实美股仅 BRK-A 超过
CAP_JUMP_LIMIT = 20.0           # 同一 symbol 年内市值 max/min
MEGA_CAP_FLOOR = 1.5e11         # 真巨头年内市值稳定, jump 应 < 3
MEGA_CAP_JUMP = 3.0


def latest_observations() -> pd.DataFrame:
    files = sorted(MCAP_DIR.glob("*_observations.csv"))
    if not files:
        raise FileNotFoundError(f"缺少市值分布 observations: {MCAP_DIR}")
    frame = pd.read_csv(files[-1], parse_dates=["date"])
    return frame[frame["view"].isin(["listed_security", "security_line"])].copy()


def cap_deciles(frame: pd.DataFrame) -> pd.DataFrame:
    def _tag(group: pd.DataFrame) -> pd.DataFrame:
        group = group[np.isfinite(group["market_cap"]) & (group["market_cap"] > 0)].copy()
        group["decile"] = pd.qcut(group["market_cap"].rank(method="first"), 10, labels=False) + 1
        return group

    return frame.groupby(["market", "date"], group_keys=False)[frame.columns].apply(_tag)


def section_a(obs: pd.DataFrame) -> None:
    print("=" * 96)
    print("A. 剔非正股后的市值-波动结构 (US = 当前普通股非 ADR 且剔 ATRI; CN = 米筐全市场 membership)")
    print("=" * 96)
    table = obs.pivot_table(index="decile", columns="market", values="vol_long", aggfunc="median")
    table["US/CN"] = table["US"] / table["CN"]
    print("\n市值十分档的 已实现波动 (LONG_HORIZON 窗) (中位数):")
    print(table.round(4).to_string())
    for market in ("CN", "US"):
        col = table[market]
        print(f"  {market}: D1={col.iloc[0]:.4f}  D10={col.iloc[-1]:.4f}  D1/D10={col.iloc[0] / col.iloc[-1]:.2f}x")

    rows = []
    for (market, date), group in obs.groupby(["market", "date"]):
        valid = group[np.isfinite(group["vol_long"])]
        rows.append({
            "market": market,
            "date": date.date(),
            "rho_vol20": np.log(valid["market_cap"]).corr(valid["vol_long"], method="spearman"),
            "rho_abs_fwd_long": np.log(valid["market_cap"]).corr(valid["fwd_long"].abs(), method="spearman"),
        })
    rho = pd.DataFrame(rows)
    print("\n逐日 Spearman(log 市值, vol_long):")
    print(rho.pivot(index="date", columns="market", values="rho_vol20").round(3).to_string())
    print("\n汇总:")
    print(rho.groupby("market")[["rho_vol20", "rho_abs_fwd_long"]].agg(["mean", "min", "max"]).round(3).to_string())


def section_b(obs: pd.DataFrame) -> None:
    print()
    print("=" * 96)
    print("B. R² 分母 (横截面 fwd_long 总平方和) 在各市值档的份额 % — 决定早停 R² 实际在拟合谁")
    print("=" * 96)
    rows = []
    for (market, date), group in obs.groupby(["market", "date"]):
        group = group[np.isfinite(group["fwd_long"])].copy()
        schemes = {
            "equal": np.ones(len(group)),
            "log1p_cap": np.log1p(group["market_cap"] / group["market_cap"].median()).to_numpy(),
            "linear_cap": group["market_cap"].to_numpy(),
        }
        for label, weight in schemes.items():
            weight = weight / weight.mean()
            centered = group["fwd_long"] - (weight * group["fwd_long"]).sum() / weight.sum()
            sq = weight * centered ** 2
            share = sq.groupby(group["decile"]).sum()
            share = share / share.sum() * 100
            for decile, value in share.items():
                rows.append({"market": market, "scheme": label, "decile": int(decile), "share": value})

    share = pd.DataFrame(rows).pivot_table(index="decile", columns=["market", "scheme"], values="share")
    share = share.reindex(columns=pd.MultiIndex.from_product([["CN", "US"], ["equal", "log1p_cap", "linear_cap"]]))
    print(share.round(2).to_string())
    print()
    for market in ("CN", "US"):
        for scheme in ("equal", "log1p_cap", "linear_cap"):
            col = share[(market, scheme)]
            print(f"  {market} {scheme:11s} D1={col.iloc[0]:5.1f}%  D1-D3={col.iloc[:3].sum():5.1f}%  D8-D10={col.iloc[-3:].sum():5.1f}%")


def flag_anomalies(weekly: pd.DataFrame) -> set[str]:
    """三条独立证据的并集; 只标记, 不修改任何产物。"""
    stats = weekly.groupby("symbol")["market_cap"].agg(["min", "max", "size"])
    stats["jump"] = stats["max"] / stats["min"]
    price_scale = set(weekly.loc[(weekly["entry_close"] > PRICE_SCALE_LIMIT) & (weekly["symbol"] != "BRK-A"), "symbol"])
    cap_jump = set(stats.index[(stats["size"] >= 5) & (stats["jump"] > CAP_JUMP_LIMIT)])
    fake_mega = set(stats.index[(stats["max"] > MEGA_CAP_FLOOR) & (stats["jump"] > MEGA_CAP_JUMP)])
    print(f"  价格尺度异常={len(price_scale)}  年内市值跳变>{CAP_JUMP_LIMIT:.0f}x={len(cap_jump)}  伪巨头={len(fake_mega)}")
    return price_scale | cap_jump | fake_mega


def duplicate_lines(monthly: pd.DataFrame) -> set[str]:
    """同期 (市值, 建仓价, 收益) 三元组完全相同 => 同一公司的重复证券线。"""
    key = monthly.groupby(["period_id", "market_cap", "entry_close", "asset_return"])["symbol"]
    groups = key.agg(["size", lambda s: tuple(sorted(s))])
    groups.columns = ["n", "symbols"]
    out: set[str] = set()
    for names in groups.loc[groups["n"] > 1, "symbols"]:
        out.update(names)
    return out


def group_navs(frame: pd.DataFrame, weight_col: str) -> pd.Series:
    out = {}
    for name, part in frame.groupby("group"):
        ret = part.groupby("period_id").apply(
            lambda x: (x[weight_col] / x[weight_col].sum() * x["asset_return"]).sum(),
            include_groups=False,
        )
        out[name] = float((1 + ret).prod())
    return pd.Series(out).sort_index()


def section_c() -> None:
    print()
    print("=" * 96)
    print("C. 分组组合权重方案对比 + 数据异常标的的权重/收益贡献 (2019 毛净值, 未扣费)")
    print("=" * 96)
    weekly = pd.read_parquet(GROUP_ROOT / "week_end/membership.parquet")
    print("\n异常标的判据命中:")
    suspects = flag_anomalies(weekly)
    duplicates = duplicate_lines(pd.read_parquet(GROUP_ROOT / "month_end/membership.parquet"))
    print(f"  合计去重异常标的={len(suspects)}   重复证券线 symbol={len(duplicates)}")

    for mode in ("month_end", "week_end"):
        mem = pd.read_parquet(GROUP_ROOT / f"{mode}/membership.parquet")
        mem["suspect"] = mem["symbol"].isin(suspects)
        mem["equal"] = 1.0
        mem["linear_cap"] = mem["market_cap"]
        mem["sqrt_cap"] = np.sqrt(mem["market_cap"])
        mem["contrib"] = mem["executed_weight"] * mem["asset_return"]

        repro = mem.groupby(["period_id", "group"]).apply(
            lambda g: (g["executed_weight"] * g["asset_return"]).sum(), include_groups=False)
        audit = pd.read_parquet(GROUP_ROOT / f"{mode}/period_audit.parquet").set_index(["period_id", "group"])
        err = (repro - audit["gross_return"]).abs().max()
        print(f"\n--- {mode} --- (复现官方 gross_return 最大误差 {err:.2e})")

        navs = pd.DataFrame({
            "equal": group_navs(mem, "equal"),
            "log1p_cap(现行)": group_navs(mem, "executed_weight"),
            "sqrt_cap": group_navs(mem, "sqrt_cap"),
            "linear_cap": group_navs(mem, "linear_cap"),
            "log1p_cap(剔异常)": group_navs(mem[~mem["suspect"]], "executed_weight"),
            "equal(剔异常)": group_navs(mem[~mem["suspect"]], "equal"),
        })
        print(navs.round(4).to_string())
        rank = pd.Series(range(20))
        print("  G20-G01 : " + "  ".join(
            f"{c}={navs[c].loc['G20'] - navs[c].loc['G01']:+.4f}" for c in navs.columns))
        print("  组序单调ρ: " + "  ".join(
            f"{c}={pd.Series(navs[c].values).corr(rank, method='spearman'):+.3f}" for c in navs.columns))

        weight = mem.groupby("group")["executed_weight"].sum()
        w_sus = mem[mem["suspect"]].groupby("group")["executed_weight"].sum().reindex(weight.index).fillna(0)
        c_all = mem.groupby("group")["contrib"].sum()
        c_sus = mem[mem["suspect"]].groupby("group")["contrib"].sum().reindex(c_all.index).fillna(0)
        detail = pd.DataFrame({
            "异常标的权重占比%": w_sus / weight * 100,
            "组累计毛收益": c_all,
            "其中异常标的贡献": c_sus,
        })
        print("\n  异常标的在各组的权重与收益贡献 (仅列两端):")
        print(detail.loc[["G01", "G02", "G03", "G18", "G19", "G20"]].round(4).to_string())


def section_d() -> None:
    print()
    print("=" * 96)
    print("D. 逐 epoch 学习过程审计")
    print("=" * 96)
    rows = [json.loads(line) for line in EPOCH_METRICS.read_text().splitlines() if line.strip()]
    frame = pd.DataFrame({
        "epoch": [r["epoch"] for r in rows],
        "weighted_r2": [r["validation"]["faithful_r2"] for r in rows],
        "equal_r2": [r["validation"]["faithful_r2_equal"] for r in rows],
        "ic_long": [r["validation"]["alpha_ic_long"] for r in rows],
        "rankic_long": [r["validation"]["alpha_rankic_long"] for r in rows],
        "val_mse": [r["validation"]["mse"] for r in rows],
        "val_rsq": [r["validation"]["rsq"] for r in rows],
        "grad_mean": [r["gradient"]["preclip_mean"] for r in rows],
        "clip_rate": [r["gradient"]["clip_rate"] for r in rows],
    }).set_index("epoch")

    order = pd.Series(frame.index, index=frame.index)
    print("\n各指标全程走势 (与 epoch 的 Spearman 显示方向):")
    for col in frame.columns:
        print(f"  {col:12s} ep1={frame[col].iloc[0]:+.4f}  末轮={frame[col].iloc[-1]:+.4f}  "
              f"Δ={frame[col].iloc[-1] - frame[col].iloc[0]:+.4f}  ρ(epoch)={frame[col].corr(order, method='spearman'):+.3f}")

    best = int(frame["weighted_r2"].idxmax())
    plateau = frame.loc[23:, "weighted_r2"]
    print(f"\n早停选点: best_epoch={best} (weighted_r2={frame['weighted_r2'].max():.5f})")
    print(f"  平台期 ep23-{frame.index[-1]}: mean={plateau.mean():.5f} std={plateau.std():.5f} 极差={plateau.max() - plateau.min():.5f}")
    print(f"  best 高于平台均值 {(frame['weighted_r2'].max() - plateau.mean()) / plateau.std():.2f} 个标准差")
    gain = frame["weighted_r2"].loc[best] - frame["weighted_r2"].iloc[0]
    early = frame["weighted_r2"].loc[3] - frame["weighted_r2"].iloc[0]
    print(f"  总提升 {gain:+.5f}; 其中 ep1→ep3 贡献 {early:+.5f} ({100 * early / gain:.0f}%), 剩余 {best - 3} 个 epoch 贡献 {100 * (1 - early / gain):.0f}%")
    print(f"\n  corr(加权R², 等权R²) 跨 epoch = {frame['weighted_r2'].corr(frame['equal_r2']):+.3f}")
    print(f"  等权 R² 衰减 {100 * (1 - frame['equal_r2'].iloc[-1] / frame['equal_r2'].iloc[0]):.0f}%")
    print(f"  IC_long 信噪比 mean/std = {frame['ic_long'].mean() / frame['ic_long'].std():.2f}; 梯度裁剪触发率恒为 {frame['clip_rate'].max():.3f}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sections", default="abcd", help="要跑的小节, 如 'ac'")
    args = parser.parse_args()
    pd.set_option("display.width", 260)

    if set("ab") & set(args.sections):
        obs = cap_deciles(latest_observations())
        if "a" in args.sections:
            section_a(obs)
        if "b" in args.sections:
            section_b(obs)
    if "c" in args.sections:
        section_c()
    if "d" in args.sections:
        section_d()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
