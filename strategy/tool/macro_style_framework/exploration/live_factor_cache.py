"""延伸模式的因子月末排序分位缓存 (SPEC.4.30): 行追加。

冻结缓存 (.data/cache/panyue_macro_factor_monthend/, 因子 × 198 个月末 × 股票) 整块沿用 —— 按股票代码对齐到延伸面板的列,
只计算: ① 新增的月末; ② 延伸面板与冻结面板股票范围不一致的旧月末 (逐月核对, 不一致才重算); ③ 冻结缓存里没有的因子。
结果另存 .data/cache/panyue_macro_factor_monthend_live/, 冻结缓存不动。计算口径与 r12a_factor_monthend_cache.py 相同 (范围内排序分位)。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/live_factor_cache.py
"""
from __future__ import annotations

import json
import pickle
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import port_lib as PL  # noqa: E402
from panel import ROOT, at, load_score  # noqa: E402

from quant_core.data.adapter.cache_writer import CacheWriter  # noqa: E402
from quant_core.state_index import query  # noqa: E402

assert PL.L.LIVE, "只在延伸模式下运行: 先设 STYLE_LIVE=1"
FROZEN = ROOT / ".data" / "cache" / "panyue_macro_factor_monthend"
G = {}


def _init(path, redo):
    P = PL.L.build_cache()
    G["sig"], G["cols"], G["U"], G["redo"], G["cal"] = P["sig"], P["cols"], P["univ"].values, redo, P["days"]
    G["mm"] = np.lib.format.open_memmap(path, mode="r+")


def _one(args):
    j, code, full = args
    rows = np.arange(len(G["sig"])) if full else G["redo"]
    try:
        raw = load_score(code)
        sc = at(raw, G["sig"][rows], G["cols"]).values.astype(float)
        # 因子已经停更时, 距它最后一个有值日超过 5 个交易日的月末记缺失 (沿用最近值的容忍天数本意是交易日;
        # 停更后「来源日期 ∪ 月末」里只剩月末, 不处理会把旧得分带过 5 个月末)。只作用于最后有值日之后, 冻结样本内不变。
        has = raw.notna().any(axis=1)
        if has.any():
            last = has[has].index.max(); n0 = int(G["cal"].searchsorted(last, side="right"))
            stale = np.array([d > last and int(G["cal"].searchsorted(d, side="right")) - n0 > 5 for d in G["sig"][rows]])
            sc[stale] = np.nan
    except Exception as exc:  # noqa: BLE001
        return j, code, -1, f"{type(exc).__name__}"
    sc = np.where(G["U"][rows], sc, np.nan)
    rk = pd.DataFrame(sc).rank(axis=1, pct=True).values
    G["mm"][j, rows] = rk.astype(np.float16)
    G["mm"].flush()
    return j, code, int((~np.isnan(np.asarray(G["mm"][j], dtype=np.float32))).any(axis=1).sum()), ""


if __name__ == "__main__":
    P = PL.L.build_cache()
    sig, cols, U = P["sig"], P["cols"], P["univ"].values
    T, n = len(sig), len(cols)
    P0 = pickle.loads((PL.L.REAL_PROJ / "rounds" / "cache" / "panel.pkl").read_bytes())
    sig0, cols0, U0 = P0["sig"], P0["cols"], P0["univ"].values
    T0 = len(sig0)
    assert list(sig[:T0]) == list(sig0), "延伸面板的前段月末与冻结面板不一致"
    cmap = cols.get_indexer(cols0)
    assert (cmap >= 0).all(), "冻结面板里有延伸面板没有的股票"
    extra = np.setdiff1d(np.arange(n), cmap)                                   # 延伸面板新增的股票列
    same = np.array([np.array_equal(U[t, cmap], U0[t]) and not U[t, extra].any() for t in range(T0)])
    redo = np.concatenate([np.flatnonzero(~same), np.arange(T0, T)]).astype(int)
    print(f"月末: 冻结 {T0} / 延伸 {T}; 股票: 冻结 {len(cols0)} / 延伸 {n}; 旧月末里股票范围不一致需重算的: {int((~same).sum())} 个", flush=True)
    del P0
    meta0 = pd.read_parquet(FROZEN / "meta.parquet").sort_index()
    pos0 = {c: i for i, c in enumerate(meta0["code"].values)}
    ents = query.list_entities("factor_standard")
    codes = sorted(e["entity_code"].lower() for e in ents if (ROOT / ".data" / "factor" / "result" / e["entity_code"].lower() / "score.parquet").exists())
    cw = CacheWriter("panyue", "macro", "factor_monthend_live")
    path = cw.root / "rank_f16.npy"
    mm = np.lib.format.open_memmap(path, mode="w+", dtype=np.float16, shape=(len(codes), T, n)); mm[:] = np.nan
    R0 = np.load(FROZEN / "rank_f16.npy", mmap_mode="r")
    keep = np.flatnonzero(same)
    for j, c in enumerate(codes):
        if c in pos0:
            blk = np.full((len(keep), n), np.nan, dtype=np.float16)
            blk[:, cmap] = R0[pos0[c]][keep]
            mm[j, keep] = blk
    mm.flush(); del mm, R0
    print(f"沿用冻结缓存: {sum(c in pos0 for c in codes)} 个因子 × {len(keep)} 个月末; 冻结缓存里没有的因子: {sum(c not in pos0 for c in codes)} 个", flush=True)
    rows = []
    jobs = [(j, c, c not in pos0) for j, c in enumerate(codes)]
    with Pool(4, initializer=_init, initargs=(str(path), redo)) as pool:
        for k, r in enumerate(pool.imap_unordered(_one, jobs, chunksize=4)):
            rows.append(r)
            if (k + 1) % 100 == 0:
                print(f"  {k + 1}/{len(codes)}", flush=True)
    meta = pd.DataFrame(rows, columns=["idx", "code", "months_with_data", "error"]).sort_values("idx")
    cat = {e["entity_code"].lower(): (e["category"], e["origin"]) for e in ents}
    meta["category"] = meta["code"].map(lambda c: cat[c][0]); meta["origin"] = meta["code"].map(lambda c: cat[c][1])
    meta["model_type"] = meta["code"].str.contains(r"internal_ai_|^rnn_|abcm|agru|gru|xlstm|mamba|dtlc|factorvae|factorgcl|_tra_")
    cw.write_indicator("meta", meta.set_index("idx"))
    cw.finalize(lineage={"data_sources": ["冻结缓存 .data/cache/panyue_macro_factor_monthend (前 198 个月末沿用)", ".data/factor/result/<code>/score.parquet (新增月末)", "风格子项目延伸面板"]})
    mm = np.load(path, mmap_mode="r")
    last = {str(sig[t].date()): int((~np.isnan(np.asarray(mm[:, t], dtype=np.float32))).any(axis=1).sum()) for t in range(T0 - 1, T)}
    (cw.root / "shape.json").write_text(json.dumps({"shape": [len(codes), T, n], "dtype": "float16", "sig": [str(d.date()) for d in sig], "n_error": int((meta["error"] != "").sum()),
                                                      "redone_old_months": [str(sig[t].date()) for t in np.flatnonzero(~same)], "factors_with_data_by_month": last}, ensure_ascii=False), encoding="utf-8")
    print("完成:", len(codes), "个因子; 失败", int((meta["error"] != "").sum()), "; 各延伸月末有值的因子数:", last)
