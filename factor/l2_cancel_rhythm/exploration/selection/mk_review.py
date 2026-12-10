"""贴市与市价波动 × 小单因子 结果页 (SPEC 实验 E25) → logs/runs/mk_review{_data.json,.html} (模板 mk_review.html, 占位符 DATA_BLOB)

输入: rounds r71 (全市场) / r72 (中证1000) 的 15 个 `L2C7_*` 回测 (20 组月末), 先由 bench/bench_export.py 导出为 logs/runs/mk_bench_data.json:
  .venv/bin/python3 factor/panyue/l2_cancel_rhythm/exploration/bench/bench_export.py --round-a r71 --round-b r72 --prefix L2C7_ \
      --out logs/runs/mk_bench_data.json --names-file factor/panyue/l2_cancel_rhythm/exploration/factor_mkt_move.py
  对照: 两个正式因子 (r65 / r66, 读 logs/runs/bench_data.json)。
内容: 两域 20 组柱状图 / 多头净值 / 20 组净值扇形 / 累计 IC / 逐年单调性 / 子人群样本量 (每股每天中位数, 读 matrix) /
  与两个正式因子的截面秩相关 / 与股价·流通市值·波动率·换手率的秩相关及剔除后的月度 IC / 对照核验 (全部小单重算 = 正式因子)。
用法 (项目根): .venv/bin/python3 factor/panyue/l2_cancel_rhythm/exploration/selection/mk_review.py
"""
from __future__ import annotations

import json
import pathlib
import sys
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[5]
EXP = ROOT / "factor/panyue/l2_cancel_rhythm/exploration"
RD = ROOT / "factor/panyue/l2_cancel_rhythm/rounds"
OUT = ROOT / "logs/runs"
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(EXP / "selection")); sys.path.insert(0, str(EXP / "vwap")); sys.path.insert(0, str(EXP / "timing"))
import robust_review as RR                                                                # noqa: E402
import rolling_review as RV                                                               # noqa: E402

OFFICIAL = ["L2C3_TINY_ALL_AVGAMT_N5", "L2C3_DIFF_OC_TINY_N5"]
SUBS = {"NEAR": "贴市 ≤0.1%", "FAR": "非贴市 >0.1%", "CALM": "平静 ≤0.5%", "MV05": "波动 >0.5%", "MV10": "波动 >1%", "ALL": "全部小单"}
FAMILIES = [("share", "比例型: 子人群撤单占小单撤单", [f"L2C7_TINY_{x}_SHARE_N5" for x in ("NEAR", "MV05", "MV10")]),
            ("avgamt", "条件化 ①: 单笔委托额限定在子人群", [f"L2C7_{x}_AVGAMT_N5" for x in SUBS]),
            ("diffoc", "条件化 ②: 开盘减尾盘占比限定在子人群", [f"L2C7_{x}_DIFF_OC_N5" for x in SUBS])]
SUB_OF = {**{f"L2C7_TINY_{x}_SHARE_N5": x for x in ("NEAR", "MV05", "MV10")},
          **{f"L2C7_{x}_AVGAMT_N5": x for x in SUBS}, **{f"L2C7_{x}_DIFF_OC_N5": x for x in SUBS}}
REF_OF = {"avgamt": OFFICIAL[0], "diffoc": OFFICIAL[1]}


def sample_sizes() -> dict:
    """各子人群的小单撤单笔数: 每股每天中位数与 10 分位 (2020–2025 每季首个交易日的截面再取中位)。"""
    tot = RV.panel("ugreen_cn_eq_stock_l2cancel_1d_mk_all_day_c")
    tot = tot[[c for c in tot.columns if c[:2] in ("60", "68", "00", "30")]]
    days = sorted({tot.index[tot.index >= f"{y}-{m:02d}-01"][0] for y in range(2020, 2026) for m in (1, 4, 7, 10)})
    out = {}
    for x in SUBS:
        p = RV.panel(f"ugreen_cn_eq_stock_l2cancel_1d_mk_{x.lower()}_day_c").reindex(columns=tot.columns)
        s = p.loc[days].where(tot.loc[days] > 0)                                         # 当天没有任何小单撤单的标的 (停牌等) 不计
        out[x] = dict(med=round(float(s.median(axis=1).median()), 1), p10=round(float(s.quantile(0.1, axis=1).median()), 1))
    return out


def control_check() -> dict:
    """对照核验: L2C7_ALL_* (本表重算) 与正式因子 (r65 score, 原始值) 逐股逐日比较。"""
    res = {}
    for mine, off in (("L2C7_ALL_AVGAMT_N5", OFFICIAL[0]), ("L2C7_ALL_DIFF_OC_N5", OFFICIAL[1])):
        a = pd.read_parquet(RD / "r71/factors" / mine / "score.parquet"); b = pd.read_parquet(RD / "r65/factors" / off / "score.parquet")
        a.index, b.index = pd.to_datetime(a.index), pd.to_datetime(b.index)
        ix, cols = a.index.intersection(b.index), a.columns.intersection(b.columns)
        x, y = a.loc[ix, cols].to_numpy(float), b.loc[ix, cols].to_numpy(float)
        both = np.isfinite(x) & np.isfinite(y)
        rel = np.abs(x[both] - y[both]) / np.maximum(np.abs(y[both]), 1e-12)
        res[mine] = dict(official=off, n=int(both.sum()), only_mine=int((np.isfinite(x) & ~np.isfinite(y)).sum()),
                         only_off=int((~np.isfinite(x) & np.isfinite(y)).sum()), same=round(float((rel < 1e-9).mean()), 6),
                         max_rel=float(rel.max()) if rel.size else None)
    return res


def corr_official(codes: list[str]) -> dict:
    S = {}
    for c, rnd in [(c, "r71") for c in codes] + [(c, "r65") for c in OFFICIAL]:
        s = pd.read_parquet(RD / rnd / "factors" / c / "score.parquet"); s.index = pd.to_datetime(s.index); S[c] = s
    ds = sorted(set.intersection(*[set(v.index) for v in S.values()]))[::10]
    return {c: [round(float(np.nanmean([S[c].loc[d].rank().corr(S[o].loc[d].rank()) for d in ds])), 3) for o in OFFICIAL] for c in codes}


def main() -> int:
    mk = json.loads((OUT / "mk_bench_data.json").read_text())
    bench = json.loads((OUT / "bench_data.json").read_text())
    sh, shb = RR.shapes(mk), RR.shapes(bench).loc[OFFICIAL]
    codes = sorted(mk["fac"])
    print(f"{len(codes)} 个因子", flush=True)
    samp = sample_sizes(); print("样本量完成", flush=True)
    ctrl = control_check(); print("对照核验完成", ctrl, flush=True)
    sty = RV.style_checks(codes, "r71"); sty.update(RV.style_checks(OFFICIAL, "r65")); print("风格检验完成", flush=True)
    co = corr_official(codes); print("与正式因子相关完成", flush=True)
    fac = {}
    for src, ids, S in ((mk, codes, sh), (bench, OFFICIAL, shb)):
        for c in ids:
            v, r = src["fac"][c], S.loc[c]
            sub = SUB_OF.get(c)
            fac[c] = dict(n=v["n"], m=v["m"], s=v["s"], yr={"A": r.yrA, "B": r.yrB}, yrok={"A": int(r.yrokA), "B": int(r.yrokB)},
                          half={k: round(float(r[k]), 2) for k in ("loA", "hiA", "loB", "hiB")}, **sty[c],
                          sub=sub, sub_name=SUBS.get(sub), samp=samp.get(sub), co=co.get(c), official=c in OFFICIAL)
    blob = dict(dates=mk["dates"], fac=fac, families=[dict(key=k, name=n, codes=cs, ref=REF_OF.get(k)) for k, n, cs in FAMILIES],
                official=OFFICIAL, subs=SUBS, samp=samp, ctrl=ctrl)
    clean = lambda o: ({k: clean(v) for k, v in o.items()} if isinstance(o, dict) else [clean(v) for v in o] if isinstance(o, (list, tuple))   # noqa: E731
                     else None if isinstance(o, float) and not np.isfinite(o) else o)
    data = json.dumps(clean(blob), ensure_ascii=False, separators=(",", ":"), default=float, allow_nan=False)
    (OUT / "mk_review_data.json").write_text(data)
    tpl = (pathlib.Path(__file__).parent / "mk_review.html").read_text()
    assert "</script>" not in data and "DATA_BLOB" in tpl
    (OUT / "mk_review.html").write_text(tpl.replace("DATA_BLOB", data))
    print(f"写出 {OUT / 'mk_review.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
