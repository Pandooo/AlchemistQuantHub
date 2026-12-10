"""H2L 实验台第一批候选日值 (无现成 DER 的 H2L 因子)。"""
import sys
from pathlib import Path
import numpy as np
from scipy import stats as st
sys.path.insert(0, str(Path(__file__).resolve().parent))
from h2l_lab import run_pass

def rco(d): return d["c"] / d["o"] - 1
def rcc(d): c = d["c"]; return np.c_[c[:, :1] / d["open"][:, None] - 1, c[:, 1:] / c[:, :-1] - 1]
def W(d, a, b, v=None): return np.nansum((d["v"] if v is None else v)[:, a:b], 1)
def vc(d): v = d["v"].copy(); v[:, 0] -= np.nan_to_num(d["oa_v"]); return v
def amp(d): return (d["h"] - d["l"]) / d["o"]
def apt(d): return d["a"] / np.where(d["n"] > 0, d["n"], np.nan)
def hi(x, q): return x >= np.nanquantile(x, q, axis=1, keepdims=True)
def rowcorr(x, y, m=None):
    if m is not None: x = np.where(m, x, np.nan); y = np.where(m, y, np.nan)
    ok = np.isfinite(x) & np.isfinite(y); x = np.where(ok, x, np.nan); y = np.where(ok, y, np.nan)
    xc = x - np.nanmean(x, 1, keepdims=True); yc = y - np.nanmean(y, 1, keepdims=True)
    return np.nansum(xc * yc, 1) / np.sqrt(np.nansum(xc**2, 1) * np.nansum(yc**2, 1))
def lag(a): o = np.full_like(a, np.nan); o[:, 1:] = a[:, :-1]; return o
def smart(d, frac=0.2):
    r = np.abs(rcc(d)); v = d["v"]; s = r / np.sqrt(np.where(v > 0, v, np.nan)); out = np.full(v.shape[0], np.nan)
    p = d["a"] / np.where(v > 0, v, np.nan)
    for i in range(v.shape[0]):
        o = np.argsort(-np.nan_to_num(s[i], nan=-1)); cv = np.cumsum(np.nan_to_num(v[i][o])); tot = cv[-1]
        if tot <= 0: continue
        k = np.searchsorted(cv, frac * tot) + 1; idx = o[:k]
        vs = np.nansum(v[i][idx]); out[i] = (np.nansum(d["a"][i][idx]) / vs) / (np.nansum(d["a"][i]) / tot) if vs > 0 else np.nan
    return out
def mild(d, k):
    r = rcc(d)[:, :60]; s = np.nanstd(rcc(d), 1, keepdims=True); return np.nansum(np.where(np.abs(r) <= k * s, r, 0), 1)
def vr(x, k):
    n = x.shape[1] // k * k; xk = x[:, :n].reshape(x.shape[0], -1, k).sum(2); return np.nanvar(xk, 1) / (k * np.nanvar(x, 1))
C = {
 "movp": lambda d: W(d, 0, 30) / W(d, 120, 150), "movp_c": lambda d: W(d, 0, 30, vc(d)) / W(d, 120, 150), "movp_inv": lambda d: W(d, 120, 150) / W(d, 0, 30),
 "aovp5": lambda d: W(d, 0, 5) / d["volume"], "aovp5_c": lambda d: W(d, 0, 5, vc(d)) / d["volume"], "aovp5_c2": lambda d: W(d, 0, 5, vc(d)) / W(d, 0, 240, vc(d)),
 "apd_cv": lambda d: np.nanstd(d["n"], 1) / np.nanmean(d["n"], 1), "apd_std": lambda d: np.nanstd(d["n"], 1),
 "vkurt_std": lambda d: st.kurtosis(d["v"], axis=1, nan_policy="omit"), "trkurt_std": lambda d: st.kurtosis(d["v"] / d["shares_circulation_a"][:, None], axis=1, nan_policy="omit"),
 "rkurt_co": lambda d: st.kurtosis(rco(d), axis=1, nan_policy="omit"), "rkurt_cc": lambda d: st.kurtosis(rcc(d), axis=1, nan_policy="omit"),
 "rskew_co": lambda d: st.skew(rco(d), axis=1, nan_policy="omit"), "rskew_cc": lambda d: st.skew(rcc(d), axis=1, nan_policy="omit"),
 "voll30": lambda d: np.nanstd(np.where(hi(d["v"], .7), rcc(d), np.nan), 1), "voll50": lambda d: np.nanstd(np.where(hi(d["v"], .5), rcc(d), np.nan), 1),
 "voll30co": lambda d: np.nanstd(np.where(hi(d["v"], .7), rco(d), np.nan), 1),
 "upp": lambda d: np.sqrt(np.nansum(d["v"] * np.where(rcc(d) > 0, rcc(d)**2, 0), 1) / np.nansum(d["v"], 1)),
 "upp_co": lambda d: np.sqrt(np.nansum(d["v"] * np.where(rco(d) > 0, rco(d)**2, 0), 1) / np.nansum(d["v"], 1)),
 "ddp": lambda d: np.nansum(d["v"] * np.where(rcc(d) > 0, rcc(d)**2, 0), 1) / np.nansum(d["v"] * rcc(d)**2, 1),
 "ddp_co": lambda d: np.nansum(d["v"] * np.where(rco(d) > 0, rco(d)**2, 0), 1) / np.nansum(d["v"] * rco(d)**2, 1),
 "corr_vpl30": lambda d: rowcorr(d["c"], d["v"], hi(d["v"], .7)), "corr_vpl50": lambda d: rowcorr(d["c"], d["v"], hi(d["v"], .5)),
 "corr_vpl_rv30": lambda d: rowcorr(rcc(d), d["v"], hi(d["v"], .7)),
 "ar_v": lambda d: rowcorr(lag(amp(d)), d["v"]), "v_ar": lambda d: rowcorr(lag(d["v"]), amp(d)),
 "ar_v_c": lambda d: rowcorr(lag(amp(d)), vc(d)), "v_ar_c": lambda d: rowcorr(lag(vc(d)), amp(d)),
 "trp0": lambda d: d["oa_v"] / d["volume"], "trp1": lambda d: W(d, 0, 60, vc(d)) / d["volume"], "trp2": lambda d: W(d, 60, 120) / d["volume"],
 "trp3": lambda d: W(d, 120, 180) / d["volume"], "trp4": lambda d: W(d, 180, 240) / d["volume"],
 "mild1": lambda d: mild(d, 1.0), "mild2": lambda d: mild(d, 2.0), "mild_co": lambda d: np.nansum(np.where(np.abs(rco(d)[:, :60]) <= np.nanstd(rco(d), 1, keepdims=True), rco(d)[:, :60], 0), 1),
 "mintval_q80": lambda d: np.nanquantile(apt(d), .8, axis=1), "mintval_q50": lambda d: np.nanquantile(apt(d), .5, axis=1),
 "mintval_skew": lambda d: st.skew(apt(d), axis=1, nan_policy="omit"),
 "mts20": lambda d: np.nansum(np.where(hi(apt(d), .8), d["a"], 0), 1) / np.nansum(d["a"], 1),
 "mte": lambda d: rowcorr(apt(d), d["c"]), "mte_r": lambda d: rowcorr(apt(d), rcc(d)),
 "smart20": lambda d: smart(d, .2), "smart10": lambda d: smart(d, .1),
 "vr_v5": lambda d: vr(d["v"], 5), "vr_v10": lambda d: vr(d["v"], 10), "vr_v30": lambda d: vr(d["v"], 30), "vr_v60": lambda d: vr(d["v"], 60),
 "rhv_rev20": lambda d: np.nansum(np.where(hi(d["v"], .8), rcc(d) * d["v"], 0), 1) / np.nansum(np.where(hi(d["v"], .8), d["v"], 0), 1),
 "rhv_rev50": lambda d: np.nansum(np.where(hi(d["v"], .5), rcc(d) * d["v"], 0), 1) / np.nansum(np.where(hi(d["v"], .5), d["v"], 0), 1),
 "rvolc20": lambda d: np.nansum(np.where(hi(d["v"], .8), rcc(d), 0), 1), "rvolc20co": lambda d: np.nansum(np.where(hi(d["v"], .8), rco(d), 0), 1),
 "raptc20": lambda d: np.nansum(np.where(hi(apt(d), .8), rcc(d), 0), 1), "raptc30co": lambda d: np.nansum(np.where(hi(apt(d), .7), rco(d), 0), 1),
 "ret_ov": lambda d: d["open"] / d["prev_close"] - 1, "ret_ov_log": lambda d: np.log(d["open"] / d["prev_close"]),
 "rev_enh": lambda d: np.where(d["open"] < d["prev_close"], d["close"] / d["c"][:, 29] - 1, np.nan),
 "gmm_jump": lambda d: np.nanmean(np.where(np.abs(rcc(d)) > 2 * np.nanstd(rcc(d), 1, keepdims=True), rcc(d), np.nan), 1),
 "gmm_d": lambda d: np.nanmean(rcc(d)[:, -30:], 1) - np.nanmean(rcc(d), 1),
}
if __name__ == "__main__":
    run_pass(C, "c1")
