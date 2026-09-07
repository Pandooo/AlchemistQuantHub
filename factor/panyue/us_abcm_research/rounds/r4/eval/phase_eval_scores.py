"""八池 Top20/Top10 月末 + 4 相位 (0/5/10/15) 超额, 输入: label=score_parquet ... (轴取 E.PACK_PATH, 默认 r3 weekly pack 与 r4 同轴)."""
import sys, warnings; warnings.filterwarnings("ignore")
sys.path.insert(0, "/Volumes/panyue_ssd/Projects/AlchemistQuantHub/factor/panyue/us_abcm_research/exploration")
import numpy as np, pandas as pd, torch
from scipy.stats import spearmanr
import ensemble_group_backtest as E, index_domain_backtest as IDB, multi_universe_backtest as MU, multi_universe_daily as D
from gild_vs_fmp_backtest import _wide
pack = torch.load(E.PACK_PATH, map_location="cpu", weights_only=False)
dates = pd.DatetimeIndex(pd.to_datetime(pack["dates"])).normalize(); symbols = np.asarray(pack["symbols"]).astype(str)
close = (_wide(E.MDL_CLOSE).reindex(index=dates, columns=symbols).to_numpy(dtype="float64") * _wide(E.MDL_FACTOR).reindex(index=dates, columns=symbols).to_numpy(dtype="float64"))
inputs = [a.split("=", 1) for a in sys.argv[1:]]
masks = MU.build_masks(dates, symbols)
def cal_ann(nav): yrs=(nav.index[-1]-nav.index[0]).days/365.25; return nav.iloc[-1]**(1/yrs)-1
bench_cache = {}
def run(sc_full, sig, mask, bench, top):
    E.GROUP_COUNT, E.LEG_SIZE = 10, top
    sub = sc_full.loc[dates[sig]]; m = pd.DataFrame(mask, index=dates, columns=symbols).loc[dates[sig]].to_numpy()
    r = E.simulate(sub.where(m), dates, symbols, close, step=1); ln = r["ls_nav"]["long"]
    if bench == "EW": b = (1+r["group_returns"].mean(axis=1)).cumprod()
    else:
        k = (bench, tuple(sig[:3]))
        if k not in bench_cache: bench_cache[k] = (1+IDB.index_returns(bench, ln.index)[0].fillna(0)).cumprod()
        b = bench_cache[k]
    g = ((1+r["group_returns"]).prod()-1).to_numpy()
    return (cal_ann(ln)-cal_ann(b))*100, spearmanr(range(10), g).correlation, cal_ann(ln)*100
doms = [("全市场","all","EW"),("NDX","ndx100","^XNDX"),("S&P","sp500","^SP500TR"),("R1000","r1000","^RUI"),("TMT","tmt","^SP500-45"),("价值","value","^RLV"),("成长","growth","^RLG"),("高分红","highdiv","EW")]
print(f"{'域':6s} {'分数':10s} | Top20 ME 超额(ρ)  4相位均/min | Top10 ME 超额(ρ)  4相位均/min | Top20 年化")
for label, path in inputs:
    sc = pd.read_parquet(path); sc.index = pd.DatetimeIndex(pd.to_datetime(sc.index)).normalize(); sc = sc.reindex(columns=symbols)
    idx = sc.index; pos = dates.get_indexer(idx); me = D.month_end_signals(pd.DatetimeIndex(idx), dates)
    phases = {"ME": me} | {f"+{o}": pos[o::20][pos[o::20]+1 < len(dates)] for o in (0,5,10,15)}
    for dn, dk, bench in doms:
        mask = masks[dk][0] if dk != "all" else np.ones((len(dates), len(symbols)), bool)
        row = f"{dn:6s} {label:10s} |"; ann20 = None
        for top in (20, 10):
            vals = {ph: run(sc, sig, mask, bench, top) for ph, sig in phases.items()}
            p4 = [vals[f"+{o}"][0] for o in (0,5,10,15)]
            row += f" {vals['ME'][0]:+6.1f}(ρ{vals['ME'][1]:+.2f}) {np.mean(p4):+6.1f}/{min(p4):+6.1f} |"
            if top == 20: ann20 = vals['ME'][2]
        print(row + f" {ann20:+5.1f}", flush=True)
