"""因子工作台数据导出: r65 (全市场 20 组) / r66 (中证1000 20 组) 全部已回测因子
→ logs/runs/bench_data.json

压缩约定 (页面侧还原):
  · 日期轴共享, 降采样到约 110 点 (每 14 个交易日 + 末点)
  · 所有净值 ×1000 存整数 (页面 /1000); 累计 IC ×1000 存整数
  · 域键 A = 全市场, B = 中证1000
每因子每域: g 二十组相对基准净值 / l 多头端绝对净值 / b 基准净值 / x 多空净值 / c 累计 IC / ga 二十组相对年化
参数 (默认即工作台): --round-a r65 --round-b r66 --prefix "" --out logs/runs/bench_data.json --names-file ...
  E19 滚动 VWAP: --round-a r69 --round-b r70 --prefix L2C6_ --out logs/runs/rv_bench_data.json --names-file .../factor_rolling_vwap.py
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "logs/runs")
sys.path.insert(0, ".")
os.environ.setdefault("VG_GRID", "c5")
from vg_data import bench_for, read  # noqa: E402

FD = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds")
STEP = 14

ap = argparse.ArgumentParser()
ap.add_argument("--round-a", default="r65"); ap.add_argument("--round-b", default="r66"); ap.add_argument("--prefix", default="")
ap.add_argument("--out", default="logs/runs/bench_data.json"); ap.add_argument("--names-file", action="append", default=None)
ARGS = ap.parse_args()
DOM = {"A": ("全市场", ARGS.round_a), "B": ("中证1000", ARGS.round_b)}
src = "".join(pathlib.Path(f).read_text() for f in (ARGS.names_file or [
    f"factor/panyue/l2_cancel_rhythm/exploration/{f}" for f in ("factor_grid_full.py", "factor_smooth_variants.py")]))
NAMES = dict(re.findall(r'factor_code = "(L2C[0-9A-Z_]+)"\s*\n\s*factor_name = "([^"]+)"', src))
ann = lambda s: float(s.iloc[-1] / s.iloc[0]) ** (244 / max(len(s) - 1, 1)) - 1
mdd = lambda s: float((s / s.cummax() - 1).min())
i1000 = lambda s: [int(round(float(v) * 1000)) for v in s]


def main() -> int:
    codes = sorted(d.name for d in (FD / ARGS.round_a / "factors").iterdir()
                   if d.is_dir() and d.name.startswith(ARGS.prefix) and (d / "summary.parquet").exists())
    codes = [c for c in codes if (FD / ARGS.round_b / "factors" / c / "summary.parquet").exists()]
    codes = [c for c in codes if not c.startswith(("L2C3_VG", "L2C4_", "L2C5_"))]   # VWAP 因子全部抛弃 (用户 2026-09-21)
    print(f"两域齐全: {len(codes)}")

    dates_ref, out = None, {}
    for k, c in enumerate(codes, 1):
        m_sm = re.search(r"_N(\d+)$", c)
        sm = int(m_sm.group(1)) if m_sm else 10          # 无后缀 = 第三章/第三轮/第四轮默认 10 日
        rec: dict = {"n": NAMES.get(c, c), "f": "vwap" if c.startswith(("L2C3_VG", "L2C4_", "L2C5_")) else "twap",
                     "sm": sm, "cell": re.sub(r"_N\d+$", "", c), "m": {}, "s": {}}
        bad = False
        for dk, (dlab, rd) in DOM.items():
            d = FD / rd / "factors" / c
            r = read(d, series=False, dom_label=dlab)
            gn = pd.read_parquet(d / "group_nav.parquet")
            ic = pd.read_parquet(d / "ic_series.parquet").iloc[:, 0]
            gn.index = pd.to_datetime(gn.index)
            ic.index = pd.to_datetime(ic.index)
            b = bench_for(dlab, gn.index)
            b = b.reindex(gn.index) if isinstance(b, pd.Series) else pd.Series(np.asarray(b, float), index=gn.index)
            mono = r.get("mono")
            if mono is None or not np.isfinite(mono) or not np.isfinite(r.get("ic") or np.nan):
                bad = True
                break
            neg = mono < 0
            li, si = (0, gn.shape[1] - 1) if neg else (gn.shape[1] - 1, 0)
            rel = gn.div(b, axis=0)
            rel = rel / rel.iloc[0]
            long_abs = gn.iloc[:, li] / gn.iloc[0, li]
            bench_abs = b / b.iloc[0]
            ls = rel.iloc[:, li] / rel.iloc[:, si]
            cum = (ic * (-1.0 if neg else 1.0)).fillna(0).cumsum().reindex(gn.index).ffill().fillna(0)
            fin = gn.iloc[-1]

            ix = list(range(0, len(gn), STEP))
            if ix[-1] != len(gn) - 1:
                ix.append(len(gn) - 1)
            if dates_ref is None:
                dates_ref = [gn.index[i].strftime("%Y-%m-%d") for i in ix]

            rec["m"][dk] = {
                "mono": round(float(mono), 3), "ic": round(float(r["ic"]), 4),
                "icw": round(float(r["ic_win"]), 3) if r.get("ic_win") is not None else None,
                "ar": round(float(ann(rel.iloc[:, li])), 4),
                "ae": round(float(ann(gn.iloc[:, li] / gn.mean(axis=1))), 4),
                "aa": round(float(ann(long_abs)), 4),
                "ls": round(float(ann(ls)), 4),
                "md": round(float(mdd(long_abs)), 4),
                "cov": round(float(r["cov"]), 3) if r.get("cov") is not None else None,
                "rk": int((fin > fin.iloc[li]).sum() + 1), "lg": int(li),
            }
            rec["s"][dk] = {
                "g": [i1000(rel.iloc[ix, j]) for j in range(gn.shape[1])],
                "l": i1000(long_abs.iloc[ix]), "b": i1000(bench_abs.iloc[ix]),
                "x": i1000(ls.iloc[ix]), "c": i1000(cum.iloc[ix]),
                "ga": [round(float(ann(rel.iloc[:, j])) * 100, 1) for j in range(gn.shape[1])],
            }
        if not bad:
            out[c] = rec
        if k % 40 == 0:
            print(f"  {k}/{len(codes)}", flush=True)

    import collections
    blob = {"dates": dates_ref, "fac": out,
            "meta": {"n_twap": sum(1 for v in out.values() if v["f"] == "twap"),
                     "n_vwap": sum(1 for v in out.values() if v["f"] == "vwap"),
                     "sm": dict(collections.Counter(v["sm"] for v in out.values())),
                     "groups": 20, "step": STEP}}
    p = pathlib.Path(ARGS.out)
    p.write_text(json.dumps(blob, ensure_ascii=False, separators=(",", ":")))
    print(f"写出 {p} {p.stat().st_size/1e6:.2f} MB | TWAP {blob['meta']['n_twap']} · VWAP {blob['meta']['n_vwap']} | 日期点 {len(dates_ref)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
