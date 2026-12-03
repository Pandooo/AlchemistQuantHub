"""r12 之一 (SPEC.4.21): 把每个标准因子在各月末的得分, 换成股票范围内的排序分位 (0–1), 存成一份紧凑缓存, 供风格增强与分域增强反复读取。
只做排序与对齐, 不做任何研究计算。缓存落 .data/cache/panyue_macro_factor_monthend/ (float16, 因子 × 月末 × 股票)。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r12a_factor_monthend_cache.py"""
from __future__ import annotations

import json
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

G = {}


def _init(shape, path):
    P = PL.L.build_cache()
    G["sig"], G["cols"], G["U"] = P["sig"], P["cols"], P["univ"].values
    G["mm"] = np.lib.format.open_memmap(path, mode="r+")


def _one(args):
    j, code = args
    try:
        sc = at(load_score(code), G["sig"], G["cols"]).values.astype(float)
    except Exception as exc:  # noqa: BLE001
        return j, code, 0, f"{type(exc).__name__}"
    sc = np.where(G["U"], sc, np.nan)
    rk = pd.DataFrame(sc).rank(axis=1, pct=True).values
    G["mm"][j] = rk.astype(np.float16)
    return j, code, int((~np.isnan(rk)).any(axis=1).sum()), ""


if __name__ == "__main__":
    P = PL.L.build_cache()
    T, n = len(P["sig"]), len(P["cols"])
    ents = query.list_entities("factor_standard")
    codes = sorted(e["entity_code"].lower() for e in ents if (ROOT / ".data" / "factor" / "result" / e["entity_code"].lower() / "score.parquet").exists())
    cw = CacheWriter("panyue", "macro", "factor_monthend")
    path = cw.root / "rank_f16.npy"
    mm = np.lib.format.open_memmap(path, mode="w+", dtype=np.float16, shape=(len(codes), T, n)); mm[:] = np.nan; mm.flush(); del mm
    rows = []
    with Pool(4, initializer=_init, initargs=((len(codes), T, n), str(path))) as pool:
        for k, r in enumerate(pool.imap_unordered(_one, list(enumerate(codes)), chunksize=4)):
            rows.append(r)
            if (k + 1) % 50 == 0:
                print(f"  {k + 1}/{len(codes)}", flush=True)
    meta = pd.DataFrame(rows, columns=["idx", "code", "months_with_data", "error"]).sort_values("idx")
    cat = {e["entity_code"].lower(): (e["category"], e["origin"]) for e in ents}
    meta["category"] = meta["code"].map(lambda c: cat[c][0]); meta["origin"] = meta["code"].map(lambda c: cat[c][1])
    meta["model_type"] = meta["code"].str.contains(r"internal_ai_|^rnn_|abcm|agru|gru|xlstm|mamba|dtlc|factorvae|factorgcl|_tra_")
    cw.write_indicator("meta", meta.set_index("idx"))
    cw.finalize(lineage={"data_sources": [".data/factor/result/<code>/score.parquet (标准因子原始得分)", "风格子项目面板 (股票范围与月末日历)"]})
    (cw.root / "shape.json").write_text(json.dumps({"shape": [len(codes), T, n], "dtype": "float16", "sig": [str(d.date()) for d in P["sig"]], "n_error": int((meta["error"] != "").sum())}, ensure_ascii=False), encoding="utf-8")
    print("完成:", len(codes), "个因子; 失败", int((meta["error"] != "").sum()), "; 模型类", int(meta["model_type"].sum()), "; 文件", path, round(path.stat().st_size / 1e9, 2), "GB")
