#!/usr/bin/env python3
"""报告 ③ 流水线 (SPEC 0.4.8): 逐域专训 IC 目标长短树 → 历史最优比值 walk-forward → 各域 Top10 月末日度回测。

用户 2026-09-06: "如果单独为了一个域使用长短树专门训练 ic 目标, 并使用历史最好比值来确定 raw 短 长的比值, 然后跑多个域的 top10 回测"。

## 口径
- 树: tree_stage2.py --domain <d> --label cs_rank (特征与标签都在域内截面排名), 64 特征 (daily+weekly 各 32, 逐 seed 等权), 31 叶;
  短树 = 12 月滚动 / 月更, 长树 = Y−1 整年 / 年更。文件 tree_score_<d>_cs_rank_h20_dom_<d>_{short,long}.parquet。
- 比值: 单纯形 0.1 步长 66 格点 (raw, 短, 长)。**walk-forward, 滚动 3 年** (用户 2026-09-06): 年 Y 的权重 = 用 Y 之前最近 ≤3 年
  (2020←2019; 2021←2019–20; 2022←2019–21; 2023←2020–22; …) 的月末 Top10 累计相对收益最优的格点; 若历史不足 12 期 (2019 serving 缺失时的 2020)
  用先验 (0.9, 0.05, 0.05)。raw = 96 α 头均值 (`--raw-parquet`, build_raw96.py), 缺省回落 weekly alpha_mean。同时给出全样本最优 (样本内, 仅参考)。
- 回测: multi_universe_daily.py --universes <d> --top-n 10 (月末信号 / T+1 收盘 / 日度净值 / 千 1.5), 逐年权重合成后的分数。

用法: python domain_walkforward_top10.py --output-dir <dir> [--domains sp500,value,...]
"""
from __future__ import annotations
import argparse, json, shutil, subprocess, sys, warnings
from itertools import product
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import blend_sweep as B, ensemble_group_backtest as E, index_domain_backtest as IDB, multi_universe_backtest as MU, multi_universe_daily as D
from gild_vs_fmp_backtest import _wide

O = Path("factor/panyue/us_abcm_research/rounds/r3/stage2_tree")
EX = Path(__file__).resolve().parent
PRIOR = (0.9, 0.05, 0.05)
LOOKBACK_YEARS = 3
MIN_HIST_PERIODS = 12
TOP_N = 10


def main() -> int:
    warnings.filterwarnings("ignore")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--domains", default="ndx100,sp500,r1000,tmt,value,growth,highdiv")
    ap.add_argument("--raw-parquet", default=str(O / "raw96_alpha_mean.parquet"), help="raw 成分 (缺省 96 α 头均值); 传 weekly 回落 weekly alpha_mean")
    ap.add_argument("--tree-prefix", default="dom192", help="树文件 tag 前缀: tree_score_<d>_cs_rank_h20_<prefix>_<d>_{short,long}")
    a = ap.parse_args(); out = Path(a.output_dir); out.mkdir(parents=True, exist_ok=True)
    import torch
    E.GROUP_COUNT, E.LEG_SIZE = 10, TOP_N
    pack = torch.load(E.PACK_PATH, map_location="cpu", weights_only=False)
    dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize(); symbols = np.asarray(pack["symbols"]).astype(str)
    close = (_wide(E.MDL_CLOSE).reindex(index=dates, columns=symbols).to_numpy(dtype="float64") * _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols).to_numpy(dtype="float64"))
    raw, _ = E.load_ensemble_scores(); idx = raw.index
    if a.raw_parquet != "weekly":
        r96 = pd.read_parquet(a.raw_parquet); r96.index = pd.DatetimeIndex(pd.to_datetime(r96.index)).normalize()
        idx = pd.DatetimeIndex(sorted(set(idx) | set(r96.index)))          # 含 2019 (若有)
        raw = r96
    RW = B.rank_pct(raw.reindex(index=idx, columns=symbols))
    masks = MU.build_masks(dates, symbols)
    sig = D.month_end_signals(pd.DatetimeIndex(idx), dates); me = dates[sig]
    grid = [(i / 10, j / 10, (10 - i - j) / 10) for i, j in product(range(11), repeat=2) if i + j <= 10]
    years = sorted(set(idx.year))
    selection = {}; merged = {"config": None, "universes": {}}
    for d in a.domains.split(","):
        fs, fl = O / f"tree_score_{d}_cs_rank_h20_{a.tree_prefix}_{d}_short.parquet", O / f"tree_score_{d}_cs_rank_h20_{a.tree_prefix}_{d}_long.parquet"
        if not (fs.is_file() and fl.is_file()):
            print(f"✗ {d}: 树文件缺失, 跳过"); continue
        def load(p):
            x = pd.read_parquet(p); x.index = pd.DatetimeIndex(pd.to_datetime(x.index)).normalize(); return B.rank_pct(x.reindex(index=idx, columns=symbols))
        S, L = load(fs), load(fl); mask = masks[d][0]
        m_me = pd.DataFrame(mask, index=dates, columns=symbols).loc[me].to_numpy()
        # 每个格点: 月末 Top10 逐期收益 (对域基准的逐期超额)
        bench_ret = None; per = {}
        for w in grid:
            sc = pd.DataFrame(B.blend([RW, S, L], w), index=idx, columns=symbols).loc[me]
            r = E.simulate(sc.where(m_me), dates, symbols, close, step=1); lr = r["ls_returns"]["long"].dropna()
            if bench_ret is None:
                if MU.UNIVERSES[d]["bench"]:
                    bench_ret = IDB.index_returns(MU.UNIVERSES[d]["bench"], r["ls_nav"].index)[0].reindex(lr.index).fillna(0)
                else:
                    ent = sig + 1; ext = np.r_[ent[1:], min(ent[-1] + 20, len(dates) - 1)]   # 末期不越过日期轴 (highdiv 曾 IndexError)
                    ew = IDB.equal_weight_returns(mask, close, dates, ent, ext, sig)              # 索引 = 各期建仓日
                    bench_ret = ew.reindex(lr.index).fillna(0.0)                                  # 按日期对齐 (期数含 2019 后曾 93 vs 90 错位)
            per[w] = ((1 + lr) / (1 + bench_ret) - 1)          # 逐期相对收益
        per_df = pd.DataFrame(per); per_df.index = pd.DatetimeIndex(per_df.index)
        # walk-forward 选权重
        chosen = {}; tie_years = []
        for y in years:
            hist = per_df[(per_df.index.year < y) & (per_df.index.year >= y - LOOKBACK_YEARS)]   # 滚动 ≤3 年
            if len(hist) < MIN_HIST_PERIODS:
                chosen[y] = PRIOR; continue
            cum = (1 + hist).prod() - 1
            if float(cum.max() - cum.min()) < 1e-9:              # 全格点平手 = 历史里只有 raw (2019 无树预测) → 用先验并标注
                chosen[y] = PRIOR; tie_years.append(y); continue
            best = cum.sort_values(ascending=False)
            top = best.iloc[0]; cands = best[best >= top - 1e-12].index.tolist()
            chosen[y] = max(cands, key=lambda w: w[0])           # 平手取 raw 更高者
        full_best = ((1 + per_df).prod() - 1).idxmax()
        selection[d] = {"walk_forward": {str(y): list(w) for y, w in chosen.items()}, "tie_to_prior_years": tie_years, "full_sample_best": list(full_best),
                        "full_sample_best_cum_rel": float(((1 + per_df[full_best]).prod() - 1)), "prior": list(PRIOR)}
        print(f"[{MU.UNIVERSES[d]['label']:<18}] 全样本最优 {full_best}  walk-forward(滚动3年): " + " ".join(f"{y}:{w[0]:.1f}/{w[1]:.1f}/{w[2]:.1f}" for y, w in chosen.items() if y >= 2020), flush=True)
        # 逐年权重合成 → 分数文件 → 日度引擎 (只跑本域)
        blended = np.full(RW.shape, np.nan)
        for y, w in chosen.items():
            if y < 2020: continue                                   # 2019 只做比例历史, 不进回测 (SPEC: 2019 不进 formal 回测)
            rows = np.flatnonzero(idx.year == y); blended[rows] = B.blend([RW[rows], S[rows], L[rows]], w)
        keep_rows = idx.year >= 2020                                    # 分数文件只含回测年 (2019 行不写, 否则日度引擎会从 2019 空仓起算)
        sf = out / f"score_wf_{d}.parquet"; pd.DataFrame(blended[keep_rows], index=idx[keep_rows], columns=symbols).to_parquet(sf)
        dd = out / f"run_{d}"
        desc = f"逐域专训 IC 目标长短树 (域内 cs_rank, 192 特征) · 滚动 3 年历史最优比值 (" + "; ".join(f"{y} {w[0]:.1f}/{w[1]:.1f}/{w[2]:.1f}" for y, w in chosen.items() if y >= 2020) + ")"
        subprocess.run([sys.executable, str(EX / "multi_universe_daily.py"), "--output-dir", str(dd), "--score-parquet", str(sf), "--top-n", str(TOP_N), "--universes", d, "--score-desc", desc], check=True)
        (dd / "selection.json").write_bytes(json.dumps(selection[d], ensure_ascii=False, indent=2).encode("utf-8"))
        for f in dd.glob(f"{d}__*.parquet"): shutil.copy(f, out / f.name)
    # 合并: 收集输出目录下**全部**已完成的 run_<d> (允许分批补跑某个域)
    for d in MU.UNIVERSES:
        dd = out / f"run_{d}"
        if not (dd / "multi_universe.json").is_file(): continue
        payload = json.loads((dd / "multi_universe.json").read_text(encoding="utf-8"))
        merged["config"] = merged["config"] or payload["config"]; merged["universes"][d] = payload["universes"][d]
        sel_f = dd / "selection.json"
        merged["universes"][d]["walk_forward_weights"] = json.loads(sel_f.read_text(encoding="utf-8")) if sel_f.is_file() else selection.get(d)
        selection.setdefault(d, merged["universes"][d]["walk_forward_weights"])
    merged["config"]["score_desc"] = f"逐域专训 IC 目标（cs_rank）长短树（2 路径 × 3 seed × 32 头 = 192 特征，域内截面）· raw = 96 α 头均值 · 滚动 3 年历史最优比值 walk-forward（历史不足时先验 raw {PRIOR[0]} / 短 {PRIOR[1]} / 长 {PRIOR[2]}）· Top{TOP_N}"
    merged["config"]["selection"] = selection
    (out / "multi_universe.json").write_bytes(json.dumps(merged, ensure_ascii=False, indent=2).encode("utf-8"))
    print(f"写出 {out}/multi_universe.json ({len(merged['universes'])} 域)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
