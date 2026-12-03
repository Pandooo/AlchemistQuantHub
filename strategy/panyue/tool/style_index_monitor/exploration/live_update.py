"""延伸模式的更新入口 (SPEC.4.45): 把五风格的面板、得分、风格指数推进到最近一个已走完的月末。

冻结样本 (rounds/) 不动; 本脚本的全部缓存与产物落 live/rounds/。三步:
  1. 面板: 重建行情与域、全部特征 (含来源接替)。
  2. 生成链: 按冻结样本的同一批脚本、同一顺序重跑 (第六、七轮 → 价值 → 国家风格 → 两头分开)。
  3. 验收: 历史回归、接替点连续性、每个延伸月末的特征可用情况 (SPEC.4.45 的三项, 门槛事前写定)。

用法 (项目根目录):
  STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/style_index_monitor/exploration/live_update.py [--keep-panel] [--from=<脚本名>] [--check-only]
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import style_lib as L  # noqa: E402

assert L.LIVE, "本脚本只在延伸模式下运行: 先设 STYLE_LIVE=1"
CHAIN = ["r7_adopted.py", "r12a_cashflow_candidates.py", "r12b_adopt_v2.py", "r13_five_style.py", "r15_bigcap_style.py", "r13f_two_ends_all_styles.py", "r14_two_ends_criteria.py"]   # r15: 大市值 (SPEC.4.46), 须在 r13 重写风格指数文件之后
STALE = ["rounds/r11/results/new_descriptors.pkl", "rounds/r12/results/cashflow_descriptors.pkl", "rounds/r13/cache/nation_features.pkl"]   # 按信号月末存的中间缓存
FIVE = ["lvd", "micro", "valq", "growth", "nation", "big"]                       # 名字沿用; 第六个是大市值 (SPEC.4.46)
CN5 = {**L.CN, "nation": "国家", "big": "大市值"}
LOGD = L.PROJ / "rounds" / "logs"
N_FROZEN = 198
ARGS = set(sys.argv[1:])


def build_panel():
    for rel in STALE:
        (L.PROJ / rel).unlink(missing_ok=True)
    P = L.build_cache(force=True)
    P = L.add_pool_descriptors(P)
    print("[live] 季报口径的 8 个财务特征 ...", flush=True)
    P = L.refresh_financial_descriptors(P)
    print("[live] 补数据后的 8 个特征 ...", flush=True)
    P = L.add_gap_descriptors(P)
    (L.CACHE / "splice_log.json").write_text(json.dumps(L.SPLICE_LOG, ensure_ascii=False, indent=1), encoding="utf-8")
    return P


def run_chain():
    LOGD.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "STYLE_LIVE": "1", "PYTHONPATH": str(L.ROOT)}
    start = next((x.split("=", 1)[1] for x in ARGS if x.startswith("--from=")), CHAIN[0])       # --from=<脚本名>: 从链上某一步接着跑
    for sc in CHAIN[CHAIN.index(start):]:
        t0 = time.time()
        with open(LOGD / (sc[:-3] + ".log"), "w", encoding="utf-8") as fh:
            rc = subprocess.run([sys.executable, str(HERE / sc)], cwd=str(L.ROOT), env=env, stdout=fh, stderr=subprocess.STDOUT).returncode
        print(f"[live] {sc}: 返回码 {rc}, {time.time() - t0:.0f} 秒", flush=True)
        if rc != 0:
            raise SystemExit(f"{sc} 失败, 见 {LOGD / (sc[:-3] + '.log')}")


def xcorr(a: np.ndarray, b: np.ndarray, rank=False) -> float:
    ok = ~np.isnan(a) & ~np.isnan(b)
    if ok.sum() < 50:
        return float("nan")
    x, y = (pd.Series(a[ok]).rank().values, pd.Series(b[ok]).rank().values) if rank else (a[ok], b[ok])
    return float(np.corrcoef(x, y)[0, 1])


def verify(P):
    live, frozen = L.PROJ / "rounds" / "r13" / "results", L.REAL_PROJ / "rounds" / "r13" / "results"
    sig = P["sig"]
    out = {"sig_first": str(sig[0].date()), "sig_last": str(sig[-1].date()), "n_sig": len(sig), "last_exit": str(P["exit"][-1].date()), "data_last_day": str(P["days"][-1].date()),
           "splice": json.loads((L.CACHE / "splice_log.json").read_text(encoding="utf-8")) if (L.CACHE / "splice_log.json").exists() else {}}
    # 1. 历史回归
    reg, cont = {}, {}
    for s in FIVE:
        a = pd.read_parquet(live / f"style_score_{s}.parquet"); b = pd.read_parquet(frozen / f"style_score_{s}.parquet")
        cols = a.columns.intersection(b.columns)
        c = np.array([xcorr(a.loc[d, cols].values.astype(float), b.loc[d, cols].values.astype(float)) for d in b.index])
        reg[CN5[s]] = {"最低": float(np.nanmin(c)), "中位": float(np.nanmedian(c)), "低于0.995的期数": int((c < 0.995).sum()), "最低所在月末": str(b.index[int(np.nanargmin(c))].date())}
        v = a.values.astype(float)
        adj = pd.Series([xcorr(v[t], v[t - 1], rank=True) for t in range(1, len(a))], index=a.index[1:])
        cont[CN5[s]] = {"延伸月末的相邻月末秩相关": {str(d.date()): round(float(x), 4) for d, x in adj.iloc[N_FROZEN - 1:].items()},
                        "此前12个月: 最低/中位": [round(float(adj.iloc[N_FROZEN - 13:N_FROZEN - 1].min()), 4), round(float(adj.iloc[N_FROZEN - 13:N_FROZEN - 1].median()), 4)]}
    ia = pd.read_csv(live / "style_index_ret_daily.csv", index_col=0, parse_dates=True); ib = pd.read_csv(frozen / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
    j = ia.index.intersection(ib.index)
    idx = {c: {"日收益相关": float(ia.loc[j, c].corr(ib.loc[j, c])), "日收益差的最大绝对值%": float((ia.loc[j, c] - ib.loc[j, c]).abs().max() * 100),
               "累计收益差%": float(((1 + ia.loc[j, c]).prod() / (1 + ib.loc[j, c]).prod() - 1) * 100)} for c in ib.columns}
    out["regression_score"], out["regression_index"], out["continuity"] = reg, idx, cont
    out["pass_regression"] = bool(all(v["最低"] >= 0.995 for v in reg.values()) and all(v["日收益相关"] >= 0.999 for v in idx.values()))
    # 3. 延伸月末的特征可用情况 (域内有值的比例)
    import pool as PL  # noqa: E402
    U = P["univ"]
    rows = []
    for s, ks in PL.POOL_ADOPTED.items():
        for k in ks:
            x = L.get_desc(P, k)
            cov = (x.notna() & U).sum(axis=1) / U.sum(axis=1)
            rows.append({"风格": L.CN[s], "特征": L.DESC_CN.get(k, k), "冻结样本最后12期均值": round(float(cov.iloc[N_FROZEN - 12:N_FROZEN].mean()), 3),
                         **{str(d.date()): round(float(cov.loc[d]), 3) for d in sig[N_FROZEN:]}})
    av = pd.DataFrame(rows)
    av.to_csv(L.PROJ / "rounds" / "feature_availability.csv", index=False, encoding="utf-8")
    ext = [str(d.date()) for d in sig[N_FROZEN:]]
    out["missing_features"] = {d: [f"{r['风格']}:{r['特征']}" for _, r in av.iterrows() if r[d] < 0.5 * r["冻结样本最后12期均值"]] for d in ext}
    out["index_last_day"] = str(ia.index[-1].date())
    bench = ia["bench"]
    out["excess_since_frozen_pct"] = {CN5.get(c, c): round(float(((1 + ia.loc[ib.index[-1]:, c].iloc[1:]).prod() / (1 + bench.loc[ib.index[-1]:].iloc[1:]).prod() - 1) * 100), 2) for c in ia.columns if c != "bench"}
    (L.PROJ / "rounds" / "update_log.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("sig_last", "n_sig", "last_exit", "data_last_day", "splice", "regression_score", "regression_index", "pass_regression", "missing_features",
                                          "excess_since_frozen_pct")}, ensure_ascii=False, indent=1, default=float))
    print(json.dumps(cont, ensure_ascii=False))
    return out


if __name__ == "__main__":
    if "--check-only" not in ARGS:
        P = L.build_cache() if "--keep-panel" in ARGS and (L.CACHE / "panel.pkl").exists() else build_panel()
        run_chain()
    P = L.build_cache()
    verify(P)
    print("DONE")
