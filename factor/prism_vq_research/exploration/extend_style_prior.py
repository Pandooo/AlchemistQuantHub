"""六风格先验日收益延伸到 2026-12-01, 生成派生训练包 r8ys (SPEC.4.40 追加, 用户 2026-12-03 "风格更新 & 推进到12-01")。

在 AQH 根目录运行 (PYTHONPATH=项目根):
  python factor/panyue/prism_vq_research/exploration/extend_style_prior.py tail   # 风格指数管线内存计算 (asof 12-01) 取 11-24 起的不扣费日收益
  python .../extend_style_prior.py pack                                          # 拼延伸先验, 建 rounds/r8ys/cache/pack
  python .../extend_style_prior.py pack --src tmt_px --dst tmt_pxs            # 同法给科技域包延伸先验 (SPEC.4.41)

口径:
- 原先验 = 研究缓存 prism_vq_priors/prior_style6_excess (六风格不扣费日收益 − 中证全指全收益, 到 2026-11-23), 一行不改。
- 新增 11-24 ~ 12-01: 风格指数数据管线 (data/pipeline/sources/style/macro_style) 的不扣费日收益 − H00985 日涨跌。
  11-24 ~ 11-27 已由管线 update (asof 11-27) 落地到 raw; 11-30 与 12-01 取同一管线 asof=12-01 的内存计算结果 —— 这两天仍由
  10-30 信号的成分持有 (12-01 收盘换仓), 只依赖行情; 11-30 月末那一期得分要用的估值 / 风险因子 / 标准因子尚未更新, 故不落 raw。
- 派生包 r8ys = 延伸包 r8y 的全部文件 (相对软链) + 重算的六风格先验累计 (20 / 60 日) + 改写的 meta; 2026-11-24 及以前的先验行须与 r8y 逐位相同。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RD = HERE.parent / "rounds"
TAIL = RD / "r8ys" / "inputs" / "style6_ret_tail.parquet"
OLD_LAST, NEW_LAST, ASOF_RAW = pd.Timestamp("2026-11-23"), pd.Timestamp("2026-12-01"), pd.Timestamp("2026-11-27")
STY = ("lvd", "micro", "valq", "growth", "nation", "big")
sys.path.insert(0, str(HERE))


def cmd_tail(_a) -> None:
    from data.pipeline.sources.style.macro_style.cli import compute
    from data.pipeline.sources.style.macro_style import store as ST
    tables, info, _ = compute(str(NEW_LAST.date()))
    ir = tables["index_ret"]
    raw = pd.concat([pd.read_parquet(p) for p in sorted(ST.table_dir("index_ret").glob("*.parquet"))], ignore_index=True)
    m = raw.merge(ir, on=["date", "style"], suffixes=("_raw", "_mem"))
    assert len(m) == len(raw), "内存计算没有覆盖已落地的全部日收益"
    m["diff"] = (m["ret_gross_raw"] - m["ret_gross_mem"]).abs()
    d = float(m["diff"].max())
    print(f"已落地 {raw['date'].min().date()} ~ {raw['date'].max().date()} 与内存计算对账: 不扣费日收益最大差 {d:.2e}")
    bad = m[m["diff"] > 1e-12]
    drift = bad.groupby("date")["diff"].max().sort_values(ascending=False)
    print(f"有差异的交易日 {len(drift)} 个 (共 {m['date'].nunique()} 个): {', '.join(f'{k.date()} {v:.1e}' for k, v in drift.head(12).items())}")
    TAIL.parent.mkdir(parents=True, exist_ok=True)
    ir.to_parquet(TAIL.with_name("style6_ret_memory_asof20261201.parquet"), index=False)
    late = drift[drift.index >= pd.Timestamp("2026-11-24")]
    assert late.empty or float(late.max()) < 1e-12, f"新落地的 11-24 起各日与内存计算不一致: {late.to_dict()}"
    con = tables["constituent"]
    per = con[con["signal_date"] == pd.Timestamp("2026-10-30")]
    assert (per["exit_date"] == NEW_LAST).all(), "10-30 信号那一期应在 12-01 收盘换出"
    tail = ir[(ir["date"] > OLD_LAST) & (ir["date"] <= NEW_LAST)].copy()
    assert sorted(tail["date"].unique()) == list(pd.bdate_range("2026-11-24", "2026-12-01")), sorted(tail["date"].unique())
    assert (tail["ret_gross"] == tail["ret_net"]).all(), "持有段中途不应扣费"
    TAIL.parent.mkdir(parents=True, exist_ok=True)
    tail.to_parquet(TAIL, index=False)
    (TAIL.with_suffix(".json")).write_text(json.dumps({**{k: info[k] for k in ("data_last_day", "sig_last", "code_sha256")},
        "asof": str(NEW_LAST.date()), "raw_landed_to": str(raw["date"].max().date()), "raw_vs_memory_max_diff": d, "drift_dates": {str(k.date()): float(v) for k, v in drift.items()},
        "note": "11-24~12-01 不扣费日收益; 11-30/12-01 未落 raw (月末得分的输入未更新), 持仓为 10-30 信号成分"},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"→ {TAIL} ({len(tail)} 行, {tail['date'].min().date()} ~ {tail['date'].max().date()})")


def cmd_pack(a) -> None:
    src, dst = RD / a.src / "cache" / "pack", RD / a.dst / "cache" / "pack"
    from build_pack import prior_cumulative
    from quant_core.matrix import MatrixAdapter
    from quant_core.runtime.paths import research_result_dir
    old = pd.read_parquet(research_result_dir("factor", "panyue", "prism_vq_priors") / "prior_style6_excess.parquet")
    old.index = pd.to_datetime(old.index)
    assert old.index.max() == OLD_LAST and list(old.columns) == list(STY)
    ix = MatrixAdapter().get_matrix("ricequant_cn_eq_index_quote_1d_close", start="2026-10-01")
    ix = ix.groupby(level=-1).last() if isinstance(ix.index, pd.MultiIndex) else ix
    bench = ix["H00985.INDX"].astype("float64").pct_change()
    tail = pd.read_parquet(TAIL).pivot(index="date", columns="style", values="ret_gross")[list(STY)]
    new = tail.sub(bench.reindex(tail.index), axis=0)
    assert new.notna().all().all() and new.index.min() > OLD_LAST and new.index.max() == NEW_LAST
    daily = pd.concat([old, new]).astype("float64")
    meta = json.loads((src / "meta.json").read_text(encoding="utf-8"))
    dates = pd.to_datetime(meta["dates"])
    k_old = int(dates.searchsorted(OLD_LAST, side="right"))           # 原先验覆盖到这一行 (11-24) 为止
    dst.mkdir(parents=True, exist_ok=True)
    for f in sorted(src.iterdir()):
        if f.name.startswith("prior_raw_style6_") or f.name == "meta.json":
            continue
        link = dst / f.name
        if link.is_symlink() or link.exists():
            link.unlink()
        os.symlink(os.path.relpath(f, dst), link)
    for w in meta["prior_windows"]:
        arr = prior_cumulative(daily, dates, w).to_numpy().astype(np.float32)
        ref = np.load(src / f"prior_raw_style6_w{w}.npy")
        assert np.array_equal(arr[: k_old + 1], ref[: k_old + 1], equal_nan=True), f"w{w}: 11-24 及以前与 {a.src} 不一致"
        assert not np.isnan(arr[-1]).any(), f"w{w}: 末日先验仍有缺失"
        np.save(dst / f"prior_raw_style6_w{w}.npy", arr)
        print(f"w{w}: 前 {k_old + 1} 行与 {a.src} 逐位相同, 新增 {len(dates) - k_old - 1} 行 ({dates[k_old + 1].date()} ~ {dates[-1].date()})")
    meta["round"] = a.dst
    meta["priors"]["style6"]["last_daily_date"] = str(NEW_LAST.date())
    meta["derived_from"] = {"pack": a.src, "changed": ["prior_raw_style6_w20.npy", "prior_raw_style6_w60.npy", "meta.json"],
                            "style6_tail": str(TAIL.relative_to(ROOT)), "script": str(Path(__file__).relative_to(ROOT))}
    tmp = dst / "meta.json.tmp"
    tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, dst / "meta.json")
    print(f"→ {dst} (六风格先验日收益末日 {NEW_LAST.date()})")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["tail", "pack"])
    ap.add_argument("--src", default="r8y", help="pack: 源训练包轮次 (默认 r8y)")
    ap.add_argument("--dst", default="r8ys", help="pack: 派生包轮次 (默认 r8ys)")
    a = ap.parse_args(argv)
    {"tail": cmd_tail, "pack": cmd_pack}[a.cmd](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
