#!/usr/bin/env python3
"""gild → wind 字段映射对齐验证（数值级）

对 2024/2025 全 A 股 BS/IS/CF，按 mapping.yaml 逐字段比对:
- 对齐主键: gild(secucode, enddate, max infopubldate, ifmerged=1) ↔ wind(wind_code, report_period, statement_type=合并本期, 最新 ann_dt)
- 容差: |gild - wind| / max(|wind|, 1) < 1%  AND  |gild - wind| < 10元 (任一满足即一致)
- 对每个 wind_en 字段: 统计一致率 + 收集异常样本

输出:
- logs/align_reports/{rpt}_diff_summary.md — 人读总结
- logs/align_reports/{rpt}_diff_detail.json — 机读明细
"""
from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]  # data_pipeline/sources/gild/cn_eq_stock_fininfo_wind → project root
MAPPING_PATH = HERE / "mapping.yaml"
OUT_DIR = ROOT / "logs/align_reports"
OUT_DIR.mkdir(parents=True, exist_ok=True)

YEARS = list(range(2015, 2026))  # 2015-2025 (11年, 覆盖新旧准则过渡)

WIND_STATEMENT_TYPE_MAIN = "408001000"  # 合并本期 (原始)
WIND_STATEMENT_TYPE_ADJUSTED = "408004000"  # 合并调整后 (修正后) — 若存在优先使用 (对齐 gild 修正版)


def load_gild(rpt):
    dfs = []
    for y in YEARS:
        fp = ROOT / f".cache/gild/cn_eq_stock_fininfo/{rpt}/MRQ/{y}.parquet"
        dfs.append(pd.read_parquet(fp))
    df = pd.concat(dfs, ignore_index=True)
    # 只要合并报表 (已是默认)
    df = df[df["ifmerged"] == 1].copy()
    # 每 (secucode, enddate) 取最新 infopubldate
    df = df.sort_values("infopubldate").drop_duplicates(["secucode", "enddate"], keep="last")
    # 构造 wind_code: secumarket 83->SH, 90->SZ
    exch_map = {83: "SH", 90: "SZ"}
    df["_wind_code"] = df["secucode"].astype(str).str.zfill(6) + "." + \
                       df["secumarket"].map(exch_map)
    df["_report_period"] = df["enddate"].dt.strftime("%Y%m%d")
    return df


def load_wind(rpt):
    """加载 wind 数据, 取 408001000 (合并本期).

    数据探索确认 wind 408001000 已经是追溯修正后的最终值 (wind 对修正报告做了覆盖写入,
    而不是保留 PIT 历史), 因此对齐 gild max(infopubldate) 最新版时, 用 408001000 即可。
    408004000 (合并调整后) 只在追溯调整场景出现, 不作为主对齐源。
    """
    dfs = []
    for y in YEARS:
        fp = ROOT / f".cache/wind/cn_eq_stock_fininfo/{rpt}/MRQ/{y}.parquet"
        dfs.append(pd.read_parquet(fp))
    df = pd.concat(dfs, ignore_index=True)
    df["statement_type"] = df["statement_type"].astype(str)
    df = df[df["statement_type"] == WIND_STATEMENT_TYPE_MAIN].copy()
    df = df.sort_values("ann_dt").drop_duplicates(["wind_code", "report_period"], keep="last")
    return df


def diff_numeric(g: pd.Series, w: pd.Series, rel_tol=0.01, abs_tol=10.0):
    """只在两边都有值的样本上做对比。返回 (ok_mask, both_has_mask)

    ok_mask[i]: True=一致, False=不一致 (仅在 both_has 上有效)
    both_has_mask[i]: True=两侧都有值
    """
    both_has = g.notna() & w.notna()
    diff_abs = (g - w).abs()
    wind_abs = w.abs().replace(0, 1.0)
    diff_rel = diff_abs / wind_abs
    ok = (diff_abs < abs_tol) | (diff_rel < rel_tol)
    return ok, both_has


def main():
    mapping = yaml.safe_load(MAPPING_PATH.read_text(encoding="utf-8"))

    summary_rows = []  # 汇总
    for rpt in ("bs", "is", "cf"):
        print(f"\n=== Aligning {rpt.upper()} ===")
        gild_df = load_gild(rpt)
        wind_df = load_wind(rpt)
        print(f"  gild rows (latest version merged): {len(gild_df)}")
        print(f"  wind rows (408001000 latest ann): {len(wind_df)}")

        rename = mapping["reports"][rpt]["rename"]
        # inner join on (wind_code, report_period)
        left = gild_df[["_wind_code", "_report_period", "enterprisetype"] +
                       list({m["gild_en"] for m in rename.values()
                             if m["gild_en"] in gild_df.columns})]
        right = wind_df[["wind_code", "report_period", "comp_type_code"] +
                        list({we.lower() for we in rename
                              if we.lower() in wind_df.columns})]
        merged = left.merge(right,
                            left_on=["_wind_code", "_report_period"],
                            right_on=["wind_code", "report_period"],
                            how="inner")
        print(f"  joined rows: {len(merged)}")

        detail = []
        for wind_en, m in rename.items():
            wcol = wind_en.lower()
            gcol = m["gild_en"]
            if wcol not in merged.columns or gcol not in merged.columns:
                continue
            g_ser = pd.to_numeric(merged[gcol], errors="coerce")
            w_ser = pd.to_numeric(merged[wcol], errors="coerce")
            # 跳过两边全为 NaN 的字段
            n_both_not_na = (g_ser.notna() & w_ser.notna()).sum()
            n_both_na = int((g_ser.isna() & w_ser.isna()).sum())
            n_only_gild = int((g_ser.notna() & w_ser.isna()).sum())
            n_only_wind = int((g_ser.isna() & w_ser.notna()).sum())
            if n_both_not_na == 0:
                detail.append({
                    "wind_en": wind_en, "gild_en": gcol, "wind_cn": m["wind_cn"],
                    "conf": m["conf"], "n_compared": 0,
                    "n_both_na": n_both_na,
                    "n_only_gild": n_only_gild,
                    "n_only_wind": n_only_wind,
                    "n_ok": 0, "n_mismatch": 0, "consistency": None,
                    "sample_mismatch": [],
                })
                continue
            ok_mask, both_has = diff_numeric(g_ser, w_ser)
            ok_bh = ok_mask & both_has
            miss_bh = (~ok_mask) & both_has
            n_ok = int(ok_bh.sum())
            n_miss = int(miss_bh.sum())
            # consistency = 两边有值样本中一致的比例 (纯映射正确率)
            consistency = n_ok / n_both_not_na if n_both_not_na > 0 else None

            # 采样不一致项 (前 5 个) — 仅在 both_has 范围
            bad = merged[miss_bh].head(5)
            sample = []
            for _, row in bad.iterrows():
                sample.append({
                    "wind_code": row["wind_code"],
                    "report_period": row["report_period"],
                    "gild": None if pd.isna(row[gcol]) else float(row[gcol]),
                    "wind": None if pd.isna(row[wcol]) else float(row[wcol]),
                })
            detail.append({
                "wind_en": wind_en, "gild_en": gcol, "wind_cn": m["wind_cn"],
                "conf": m["conf"],
                "n_compared": int(n_both_not_na),
                "n_both_na": n_both_na,
                "n_only_gild": n_only_gild,  # gild有值,wind缺 — wind覆盖度短板
                "n_only_wind": n_only_wind,  # wind有值,gild缺 — gild覆盖度短板
                "n_ok": n_ok, "n_mismatch": n_miss,
                "consistency": consistency,
                "sample_mismatch": sample,
            })
            summary_rows.append({
                "rpt": rpt, "wind_en": wind_en, "conf": m["conf"],
                "consistency": consistency, "n": int(n_both_not_na),
                "n_only_gild": n_only_gild, "n_only_wind": n_only_wind,
            })

        # 写详情
        (OUT_DIR / f"{rpt}_diff_detail.json").write_text(
            json.dumps(detail, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8")

        # 写简要
        lines = [f"# {rpt.upper()} gild→wind 对齐报告",
                 f"- 年份: {YEARS}  (合并行数 {len(merged)}, joined on wind_code + report_period)",
                 f"- wind 过滤: statement_type={WIND_STATEMENT_TYPE_MAIN} + 最新 ann_dt",
                 f"- gild 过滤: ifmerged=1 + 最新 infopubldate",
                 f"- 容差: rel<1% 或 abs<10元",
                 "",
                 f"**一致率定义**: n_ok / n_compared  (仅统计两边都有值的样本, 纯映射正确性)",
                 f"**覆盖度统计**: n_only_gild (gild有但wind缺) / n_only_wind (wind有但gild缺)",
                 ""]
        detail_sorted = sorted(
            [d for d in detail if d["consistency"] is not None],
            key=lambda x: x["consistency"])
        # 不一致字段
        bad_fields = [d for d in detail_sorted if d["consistency"] < 0.95]
        lines.append(f"## ❌ 映射一致率 < 95% ({len(bad_fields)}) — 需要检查映射")
        lines.append("")
        lines.append("| wind_en | wind_cn | gild_en | conf | 一致率 | n_比对 | n_不符 | gild有wind缺 | wind有gild缺 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        for d in bad_fields:
            lines.append(f"| {d['wind_en']} | {d['wind_cn']} | {d['gild_en']} | {d['conf']} "
                         f"| {d['consistency']:.2%} | {d['n_compared']} | {d['n_mismatch']} "
                         f"| {d['n_only_gild']} | {d['n_only_wind']} |")
        lines.append("")
        # 中等
        mid = [d for d in detail_sorted if 0.95 <= d["consistency"] < 0.99]
        lines.append(f"## ⚠️ 95%~99% ({len(mid)}) — 边际")
        lines.append("")
        lines.append("| wind_en | wind_cn | gild_en | conf | 一致率 | n_比对 | gild有wind缺 | wind有gild缺 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
        for d in mid:
            lines.append(f"| {d['wind_en']} | {d['wind_cn']} | {d['gild_en']} | {d['conf']} "
                         f"| {d['consistency']:.2%} | {d['n_compared']} "
                         f"| {d['n_only_gild']} | {d['n_only_wind']} |")
        lines.append("")
        # 无可比数据 — 两边都 NaN 或一边 NaN 导致无法比对
        zero = [d for d in detail if d["n_compared"] == 0]
        if zero:
            lines.append(f"## ⬜ 无可比数据 ({len(zero)})")
            lines.append("")
            lines.append("定义: 两边同时有值的样本数 = 0. 说明该字段在当前样本上两源至少一方不填, 无法验证映射数值正确性.")
            lines.append("")
            lines.append("| wind_en | wind_cn | gild_en | conf | 两边NaN | gild有wind缺 | wind有gild缺 |")
            lines.append("| --- | --- | --- | --- | --- | --- | --- |")
            for d in zero:
                lines.append(f"| {d['wind_en']} | {d['wind_cn']} | {d['gild_en']} | {d['conf']} "
                             f"| {d['n_both_na']} | {d['n_only_gild']} | {d['n_only_wind']} |")
            lines.append("")
        # 99%+
        good = [d for d in detail_sorted if d["consistency"] >= 0.99]
        lines.append(f"## ✅ 一致率 ≥ 99% ({len(good)})")
        lines.append("")
        lines.append("仅列名称：")
        lines.append(", ".join(d["wind_en"] for d in good))

        (OUT_DIR / f"{rpt}_diff_summary.md").write_text("\n".join(lines),
                                                         encoding="utf-8")
        print(f"  → {OUT_DIR}/{rpt}_diff_summary.md")
        print(f"  ok={len(good)} mid={len(mid)} bad={len(bad_fields)} zero={len(zero)}")

    # 总表
    sum_df = pd.DataFrame(summary_rows)
    sum_df.to_csv(OUT_DIR / "_summary.csv", index=False)
    print(f"\nOverall summary: {OUT_DIR / '_summary.csv'}")
    print(sum_df.groupby("rpt").agg(
        mean_consistency=("consistency", "mean"),
        field_count=("consistency", "size"),
        bad_count=("consistency", lambda s: (s < 0.95).sum()),
        mid_count=("consistency", lambda s: ((s >= 0.95) & (s < 0.99)).sum()),
        good_count=("consistency", lambda s: (s >= 0.99).sum()),
    ).to_string())


if __name__ == "__main__":
    main()
