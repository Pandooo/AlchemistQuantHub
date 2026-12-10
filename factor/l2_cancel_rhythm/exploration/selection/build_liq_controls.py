"""构造三个对照 score 到 r63 (全市场): 换手率因子 / 换手率中性化后的撤单因子 (值空间 + 秩空间两种) / 原撤单因子软链。
中性化逐日截面: 撤单因子 对 换手率 OLS 取残差; 秩空间版本先把两者都换成截面 rank 再回归 (秩正交须在秩空间, 见 label-neutralization-design)。
"""
import sys, os, numpy as np, pandas as pd, pathlib, json
sys.path.insert(0, ".")
from quant_core.data.matrix import MatrixAdapter
A = MatrixAdapter()
def load(nm):
    m = A.get_matrix(nm, warn_stale=False)
    if m.index.nlevels > 1: m = m.groupby(level=-1).last()
    m.index = pd.to_datetime(m.index); return m.astype(float)
turn = load("ricequant_cn_eq_stock_quote_1d_total_turnover").loc["2020-01-01":"2026-03-31"]
mcap = load("ricequant_cn_eq_stock_valuation_1d_market_cap").reindex(turn.index)
cols = turn.columns.intersection(mcap.columns)
tor = (turn[cols].rolling(20, min_periods=10).mean() / mcap[cols]).replace([np.inf, -np.inf], np.nan)
SRC = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds/r59/factors/L2C5_K0_VS_F6_N5/score.parquet")
f = pd.read_parquet(SRC); f.index = pd.to_datetime(f.index)
idx = f.index.intersection(tor.index); cc = f.columns.intersection(tor.columns)
f = f.loc[idx, cc]; t = tor.loc[idx, cc]
print(f"对齐 {f.shape}")
def cs_resid(y, x, rank=False):
    out = pd.DataFrame(np.nan, index=y.index, columns=y.columns)
    for d in y.index:
        a, b = y.loc[d], x.loc[d]; m = a.notna() & b.notna()
        if m.sum() < 300: continue
        aa, bb = a[m].values, b[m].values
        if rank: aa, bb = pd.Series(aa).rank().values, pd.Series(bb).rank().values
        X = np.column_stack([np.ones(len(bb)), bb]); beta = np.linalg.lstsq(X, aa, rcond=None)[0]
        out.loc[d, m[m].index] = aa - X @ beta
    return out
R = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds/r63/factors"); R.mkdir(parents=True, exist_ok=True)
def put(code, df, desc):
    d = R / code; d.mkdir(exist_ok=True); df.to_parquet(d / "score.parquet")
    (d / "score_params.json").write_text(json.dumps({"desc": desc, "built_by": "logs/runs/build_liq_controls.py"}, ensure_ascii=False, indent=1))
    print(f"  {code}: {df.shape}, 非空率 {df.notna().mean().mean():.3f}")
# 换手率因子: 取负号, 让方向与撤单远档因子一致 (远档 IC 为负 = 换手率负溢价; 这里存 -tor 使 IC 为正, 便于对照多头端)
put("LIQ_TOR20_NEG", -t, "换手率代理 (20日均成交额÷市值) 取负")
put("LIQ_TOR20_POS", t, "换手率代理 原方向 (与撤单远档同向)")
put("L2C5_K0_VS_F6_N5_NEUT_TOR_VAL", cs_resid(f, t, rank=False), "撤单远档因子 对换手率 值空间 OLS 残差")
put("L2C5_K0_VS_F6_N5_NEUT_TOR_RANK", cs_resid(f, t, rank=True), "撤单远档因子 对换手率 秩空间 OLS 残差")
d = R / "L2C5_K0_VS_F6_N5"; d.mkdir(exist_ok=True)
if not (d / "score.parquet").exists(): os.symlink(SRC.resolve(), d / "score.parquet")
print("  L2C5_K0_VS_F6_N5: 软链原因子")
(R.parent / "_metadata.json").write_text(json.dumps({"round": "r63", "created_by": "liquidity control (第一件事)", "purpose": "撤单远档因子 vs 换手率因子 vs 换手率中性化后, 全市场同口径回测对照", "phases": {"factor_scores": "done"}}, ensure_ascii=False, indent=1))
