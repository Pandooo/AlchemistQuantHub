"""H2L 实验台第二批候选日值。"""
import sys
from pathlib import Path
import numpy as np
from scipy import stats as st
sys.path.insert(0, str(Path(__file__).resolve().parent))
from h2l_lab import run_pass
from h2l_cands1 import rco, rcc, W, vc, amp, apt, hi, rowcorr, lag, vr
def lo_(x, q): return x <= np.nanquantile(x, q, axis=1, keepdims=True)
def cm(x, k): return np.nanmean((x - np.nanmean(x, 1, keepdims=True))**k, 1)
C = {}
for q in (0.6, 0.67, 0.8, 0.9):
    C[f"voll_co_{q}"] = lambda d, q=q: np.nanstd(np.where(hi(d["v"], q), rco(d), np.nan), 1)
    C[f"corr_vpl_{q}"] = lambda d, q=q: rowcorr(d["c"], d["v"], hi(d["v"], q))
    C[f"rhv_co_{q}"] = lambda d, q=q: np.nansum(np.where(hi(d["v"], q), rco(d) * d["v"], 0), 1) / np.nansum(np.where(hi(d["v"], q), d["v"], 0), 1)
    C[f"rhv_sum_{q}"] = lambda d, q=q: np.nansum(np.where(hi(d["v"], q), rco(d), 0), 1)
    C[f"rapt_co_{q}"] = lambda d, q=q: np.nansum(np.where(hi(apt(d), q), rco(d), 0), 1)
for k in (15, 20, 40, 48):
    C[f"vr_v{k}"] = lambda d, k=k: vr(d["v"], k)
C["vr_v30_c"] = lambda d: vr(vc(d), 30)
C["ddp_abs"] = lambda d: np.nansum(np.where(rco(d) > 0, d["v"] * np.abs(rco(d)), 0), 1) / np.nansum(d["v"] * np.abs(rco(d)), 1)
C["ddp_semi_v"] = lambda d: np.nansum(np.where(rco(d) > 0, d["v"] * rco(d)**2, 0), 1) / np.nansum(d["v"], 1) / np.nanvar(rco(d), 1)
C["mild_lowv"] = lambda d: np.nansum(np.where(lo_(d["v"], .5)[:, :60], rco(d)[:, :60], 0), 1)
C["mild_lowv_cc"] = lambda d: np.nansum(np.where(lo_(d["v"], .5)[:, :60], rcc(d)[:, :60], 0), 1)
C["mild_midr"] = lambda d: np.nansum(np.where(np.abs(rco(d)[:, :60]) <= np.nanquantile(np.abs(rco(d)), .8, axis=1, keepdims=True), rco(d)[:, :60], 0), 1)
C["n_day"] = lambda d: np.nansum(d["n"], 1)
C["apt_day"] = lambda d: np.nansum(d["a"], 1) / np.nansum(d["n"], 1)
C["trday"] = lambda d: d["volume"] / d["shares_circulation_a"]
for h, (a, b) in {"0": (None, None), "1": (0, 60), "2": (60, 120), "3": (120, 180), "4": (180, 240)}.items():
    if h == "0": C["tr0"] = lambda d: d["oa_v"] / d["shares_circulation_a"]
    else: C[f"tr{h}"] = lambda d, a=a, b=b: W(d, a, b, vc(d) if a == 0 else None) / d["shares_circulation_a"]
C["kurt_c4c2_cc"] = lambda d: cm(rcc(d), 4) / cm(rcc(d), 2)
C["skew_c3_co_raw"] = lambda d: cm(rco(d), 3)
C["skew_c3c2_co"] = lambda d: cm(rco(d), 3) / cm(rco(d), 2)
C["smart_co"] = lambda d: (lambda r, v: (lambda s: np.array([np.nan]))(None))(None, None)
if __name__ == "__main__":
    C.pop("smart_co")
    run_pass(C, "c2")
