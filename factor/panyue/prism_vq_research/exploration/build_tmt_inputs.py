"""SPEC.4.37: 三集等权搬到 TMT (科技域) 域内重训 —— 本机输入准备 (产物落 rounds/tmt_px/inputs/, 随训练包上云)。

  inputs     全 A 每日可投 (export_r3_inputs.investable_daily 原函数重算到本机日线 matrix 末日), 与现有 r3 可投表重叠段逐日核对;
             科技域股票轴 (2009-12 ~ 2026-10 曾进入科技域月末成分的股票) 上的成员文件 member_tmt.parquet (供 build_pack.py --member-file)
  industry   训练包 tmt_px 轴上的行业文件 industry_pack.npy (Barra CNE5 行业, T 日用 T−1 日归属, 缺失 −1; 同 SPEC.4.24),
             先在 r8y 轴上按同一方式重算, 须与现有 rounds/r8y/inputs/industry_pack.npy 逐位一致
  splice     (云端跳板机) 30 分钟线特征: 云端建到 2026-11-17 的全段 + 本机算的尾段 → rounds/tmt_bars/m30, 重叠日逐值核对 (同 SPEC.4.33 m30y)

用法 (AQH 根目录, PYTHONPATH=项目根):
  python factor/panyue/prism_vq_research/exploration/build_tmt_inputs.py inputs
  python .../build_tmt_inputs.py industry
  python .../build_tmt_inputs.py splice --full m30_to1117 --tail m30_tail --out m30 --overlap-from 2026-11-04
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
ROUNDS = PROJECT / "rounds"
INP = ROUNDS / "tmt_px" / "inputs"
DOMAIN = "科技"
IND_MATRIX = "mkt_cn_eq_stock_barra_cne5_1d_industry"


def _log(msg: str) -> None:
    print(f"[tmt {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def tmt_symbols() -> list[str]:
    dm = pd.read_parquet(ROUNDS / "r3" / "inputs" / "domains_month_end.parquet")
    return sorted(dm.loc[dm["domain"] == DOMAIN, "symbol"].unique())


def investable_ext() -> pd.DataFrame:
    """export_r3_inputs.investable_daily 的同一口径, 延伸到原始日线 matrix 末日: 复权收盘 matrix 停在更早日期时, 其后的上市天数
    改按原始收盘是否有值累计 (复权收盘有值 ⇔ 原始收盘有值); 流通市值停更后沿用最近一日的值 (最多 10 个交易日)。
    重叠段 (两个 matrix 都有值的日期) 与原函数逐格相同, 由 cmd_inputs 核对。"""
    sys.path.insert(0, str(HERE))
    import export_r3_inputs as X
    from quant_core.matrix import MatrixAdapter
    a = MatrixAdapter()
    px = X._daily(a, "ricequant_cn_eq_stock_quote_1d_close_adj")
    raw_c = X._daily(a, "ricequant_cn_eq_stock_quote_1d_close", X.START)
    tail = raw_c.loc[raw_c.index > px.index.max()]
    px = pd.concat([px, tail.reindex(columns=px.columns.union(tail.columns))]).sort_index()
    listed = px.notna().cumsum().loc[X.START:]
    cols, days = listed.columns, listed.index
    amt = X._daily(a, "ricequant_cn_eq_stock_quote_1d_total_turnover", X.START).reindex(index=days, columns=cols)
    st = X._daily(a, "ricequant_cn_cs_st", X.START).reindex(index=days, columns=cols)
    susp = X._daily(a, "ricequant_cn_eq_stock_quote_1d_suspended", X.START).reindex(index=days, columns=cols)
    mv = X._daily(a, X.MV, X.START)
    ext = X._daily(a, X.MV_NEXT, X.START)
    mv = pd.concat([mv, ext.loc[ext.index > mv.index.max()]]).sort_index()
    mv_last = mv.index[mv.notna().any(axis=1)].max()   # 末尾可能有整行空值 (11-24 实测), 以最后一个有值日为停更日
    mv = mv.reindex(index=days, columns=cols)
    after = mv.index > mv_last                         # 只补停更之后的日子; 之前的缺失照旧
    mv.loc[after] = mv.ffill(limit=10).loc[after]
    uni = (listed >= 120) & st.isna() & susp.isna() & (amt > 0) & mv.notna() & (mv > 0)
    uni = uni.loc[:, uni.any(axis=0)]
    _log(f"可投延伸: 复权收盘末日 {X._daily(a, 'ricequant_cn_eq_stock_quote_1d_close_adj').index.max().date()} (之后按原始收盘累计上市天数), "
         f"流通市值末日 {mv_last.date()} (之后沿用), ST 末日 {X._daily(a, 'ricequant_cn_cs_st', X.START).index.max().date()} (之后按非 ST); "
         f"可投 {uni.index.min().date()} ~ {uni.index.max().date()} {uni.shape}")
    return uni


def cmd_inputs(_a) -> int:
    INP.mkdir(parents=True, exist_ok=True)
    uni = investable_ext()
    old = pd.read_parquet(ROUNDS / "r3" / "inputs" / "investable_daily.parquet")
    # 重叠段逐日核对: 现有表的每一天、每只股票须与重算相同 (重算多出的列全为 False 也可)
    ov = old.index.intersection(uni.index)
    cols = old.columns.union(uni.columns)
    a = old.reindex(index=ov, columns=cols, fill_value=False).fillna(False).astype(bool)
    b = uni.reindex(index=ov, columns=cols, fill_value=False).fillna(False).astype(bool)
    diff = int((a.to_numpy() != b.to_numpy()).sum())
    _log(f"可投重算 {uni.index.min().date()} ~ {uni.index.max().date()} {uni.shape}; 与现有表重叠 {len(ov)} 日 ({ov.min().date()} ~ {ov.max().date()}), 不同 {diff} 格")
    assert diff == 0, "重算的可投表与现有 r3 表在重叠段不一致"
    uni.to_parquet(INP / "investable_daily.parquet")
    syms = tmt_symbols()
    mem = uni.reindex(columns=syms, fill_value=False).fillna(False).astype(bool)
    mem.to_parquet(INP / "member_tmt.parquet")
    never = [s for s in syms if not mem[s].any()]
    new_days = uni.index[uni.index > old.index.max()]
    _log(f"科技域股票 {len(syms)} 只 (从未可投 {len(never)} 只); 成员文件 {mem.shape}; 新增日期 {[str(d.date()) for d in new_days]}, "
         f"新增日科技股可投只数 {mem.loc[new_days].sum(axis=1).tolist()}")
    (INP / "inputs.json").write_text(json.dumps({
        "spec": "4.37", "domain": DOMAIN, "n_symbols": len(syms), "never_investable": never,
        "investable_last": str(uni.index.max().date()), "r3_investable_last": str(old.index.max().date()),
        "overlap_days": len(ov), "overlap_diff_cells": diff, "built_at": time.strftime("%Y-%m-%dT%H:%M:%S")},
        ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def _industry_pack(dates: pd.DatetimeIndex, symbols: list[str], ind: pd.DataFrame) -> np.ndarray:
    x = ind.reindex(columns=symbols).shift(1).reindex(dates)          # T 日用 T−1 日归属 (按 matrix 自身日期轴移位)
    v = x.to_numpy(dtype=float)
    return np.where(np.isnan(v), -1, v).astype(np.int16)


def cmd_industry(_a) -> int:
    from quant_core.matrix import MatrixAdapter
    ind = MatrixAdapter().get_matrix(IND_MATRIX, start="2007-12-01")
    if isinstance(ind.index, pd.MultiIndex):
        ind = ind.groupby(level=-1).last()
    _log(f"行业 matrix {ind.shape} {ind.index.min().date()} ~ {ind.index.max().date()}")
    # 生成方式核对: 在 r8y 轴上重算须与现有文件逐位一致
    m = json.loads((ROUNDS / "r8y" / "cache" / "pack" / "meta.json").read_text(encoding="utf-8"))
    ref = np.load(ROUNDS / "r8y" / "inputs" / "industry_pack.npy")
    chk = _industry_pack(pd.to_datetime(m["dates"]), m["symbols"], ind)
    assert chk.shape == ref.shape and np.array_equal(chk, ref), "行业文件生成方式与 r8y 现有文件不一致"
    _log("r8y 轴核对: 与现有行业文件逐位一致")
    m = json.loads((ROUNDS / "tmt_px" / "cache" / "pack" / "meta.json").read_text(encoding="utf-8"))
    dates, symbols = pd.to_datetime(m["dates"]), m["symbols"]
    out = _industry_pack(dates, symbols, ind)
    np.save(INP / "industry_pack.npy", out)
    last = dates[np.nonzero((out >= 0).any(axis=1))[0].max()].date()
    _log(f"tmt_px 轴行业文件 {out.shape}, 有值占比 {(out >= 0).mean():.1%}, 末个有值日 {last}, 行业数 {len(np.unique(out[out >= 0]))} → {INP / 'industry_pack.npy'}")
    return 0


def cmd_splice(a) -> int:
    """云端: full (云端行情建到 --end-date, 日期轴为训练包轴的前缀) + tail (本机按 --start-date 算的尾段, 日期轴为训练包轴的后缀) → out。
    重叠日 (overlap-from ~ full 末日) 逐值核对; 不一致的股票只允许是新增日期里不在科技域成员中的 (其特征训练与预测都用不到),
    这些股票的新增日期沿用尾段的值 (同 SPEC.4.33 m30y 的处理)。"""
    sys.path.insert(0, str(HERE))
    import train_r2 as R2
    root = ROUNDS / "r7_bars"
    fm = json.loads((root / a.full / "meta.json").read_text(encoding="utf-8"))
    tm = json.loads((root / a.tail / "meta.json").read_text(encoding="utf-8"))
    pk = ROUNDS / "tmt_px" / "cache" / "pack"
    pm = json.loads((pk / "meta.json").read_text(encoding="utf-8"))
    B = int(fm["bars_per_day"])
    assert B == int(tm["bars_per_day"]) and fm["symbols"] == tm["symbols"] == pm["symbols"]
    dates = pm["dates"]
    nf, nt = len(fm["dates"]), len(tm["dates"])
    assert fm["dates"] == dates[:nf] and tm["dates"] == dates[len(dates) - nt:], "full 须为训练包日期轴的前缀, tail 须为后缀"
    t0 = len(dates) - nt                                  # tail 第一行对应的训练包日期下标
    F = np.load(root / a.full / "feat_bars.npy", mmap_mode="r")
    T = np.load(root / a.tail / "feat_bars.npy", mmap_mode="r")
    d0 = dates.index(a.overlap_from)
    assert t0 <= d0 < nf, (t0, d0, nf)
    x, y = np.asarray(F[d0 * B: nf * B]), np.asarray(T[(d0 - t0) * B: (nf - t0) * B])
    nan_bad = np.isnan(x) != np.isnan(y)
    ok = ~np.isnan(x) & ~np.isnan(y)
    rel = np.zeros_like(x)
    rel[ok] = np.abs(x[ok] - y[ok]) / np.maximum(np.abs(x[ok]), 1e-6)
    bad_sym = (nan_bad | (rel > 1e-4)).any(axis=(0, 2))
    member = np.load(pk / "member.npy") & R2.domain_mask("科技", pd.to_datetime(dates), pm["symbols"])
    used_new = member[nf:].any(axis=0)
    bad_used = [pm["symbols"][j] for j in np.nonzero(bad_sym & used_new)[0]]
    _log(f"重叠核对 {a.overlap_from} ~ {fm['dates'][-1]} ({nf - d0} 日 × {B} 根): 不一致股票 {int(bad_sym.sum())} 只 "
         f"(其中新增日期是科技域成员的 {len(bad_used)} 只: {bad_used[:10]}); 一致股票最大相对差 {float(rel[:, ~bad_sym].max()) if (~bad_sym).any() else 0:.2e}")
    assert not bad_used, "新增日期用得到的股票, 尾段与全段在重叠日不一致"
    out = root / a.out
    out.mkdir(parents=True, exist_ok=True)
    full = np.lib.format.open_memmap(out / "feat_bars.tmp.npy", mode="w+", dtype=np.float32, shape=(len(dates) * B,) + F.shape[1:])
    step = 4096
    for i in range(0, nf * B, step):
        full[i: min(i + step, nf * B)] = F[i: min(i + step, nf * B)]
    full[nf * B:] = T[(nf - t0) * B:]
    full.flush()
    del full
    (out / "feat_bars.tmp.npy").replace(out / "feat_bars.npy")
    fi_f = np.load(root / a.full / "first_idx_bar.npy")
    np.save(out / "first_idx_bar.npy", fi_f)
    meta = dict(fm)
    meta.update(dates=dates, shape=[len(dates) * B] + list(F.shape[1:]),
                spliced={"full": a.full, "tail": a.tail, "full_last": fm["dates"][-1], "tail_first": tm["dates"][0], "overlap_from": a.overlap_from,
                         "mismatch_symbols": [pm["symbols"][j] for j in np.nonzero(bad_sym)[0]], "mismatch_used_in_new_dates": bad_used},
                built_at=time.strftime("%Y-%m-%d %H:%M:%S"))
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    _log(f"拼接 → {out} ({len(dates)} 日 × {B} 根 × {F.shape[1]} 只 × {F.shape[2]} 个)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("inputs")
    sp.add_parser("industry")
    s = sp.add_parser("splice")
    s.add_argument("--full", required=True)
    s.add_argument("--tail", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--overlap-from", required=True)
    a = ap.parse_args(argv)
    return {"inputs": cmd_inputs, "industry": cmd_industry, "splice": cmd_splice}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
