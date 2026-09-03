"""
Batch 4 消融 — 财务字段口径组
RDExpenseDividedByGrossRevenue_SLHTZB  +  REC_TO_PAY_SLHTZB

公式追溯:
  RDExpenseDividedByGrossRevenue (others.py):
    Wind AShareFinancialIndicator: RD_EXPENSE / (S_FA_GRPS * TOT_SHR_TODAY * 10000)
    = cumulative_rd_expense / cumulative_revenue  (同报告期)
    缺失 r_n_d 补 0
    RQ 等价: PIT Q0 r_n_d / PIT Q0 revenue, fillna(r_n_d, 0)

  REC_TO_PAY (quality.py):
    Wind AShareBalanceSheet:
    (NOTES_RCV + ACCT_RCV + PREPAY) / (NOTES_PAYABLE + ACCT_PAYABLE + ADV_FROM_CUST)
    RQ BS 等价: (bill_receivable + net_accts_receivable + prepayment)
              / (notes_payable + accts_payable + advance_from_customers)
    PIT Q0 最新可见报表
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

PROJ = Path("/Users/panyue/Projects/AlchemistQuantHub")
LEGACY_ROOT = Path.home() / "Downloads" / "trans"
MATRIX_DIR = PROJ / ".data/matrix"

TEST_DATES = [
    "20150626", "20150629", "20150630", "20150701", "20150702",
    "20180626", "20180627", "20180628", "20180629", "20180702",
    "20200624", "20200629", "20200630", "20200701", "20200702",
    "20250626", "20250627", "20250630", "20250701", "20250702",
]

THRESHOLD = 0.90


def load_matrix(name):
    return pd.read_parquet(MATRIX_DIR / f"{name}.parquet")


def pit_slice(matrix, T):
    """PIT slice: ann_date <= T, then last per biz_date."""
    if not isinstance(matrix.index, pd.MultiIndex):
        return matrix.loc[matrix.index <= T]
    ann = matrix.index.get_level_values("ann_date")
    visible = matrix.loc[ann <= T]
    if visible.empty:
        return pd.DataFrame(columns=matrix.columns, dtype="float64")
    numeric = visible.apply(pd.to_numeric, errors="coerce").astype("float64")
    numeric = numeric.sort_index(kind="mergesort")
    filled = numeric.groupby(level="biz_date", sort=True).ffill()
    last = filled.groupby(level="biz_date", sort=True).tail(1)
    last = last.copy()
    last.index = pd.DatetimeIndex(last.index.get_level_values("biz_date"))
    return last.sort_index()


def q0_value(pit_sliced_df):
    """Get the latest (Q0) value per stock from a PIT-sliced frame."""
    vals = {}
    for col in pit_sliced_df.columns:
        s = pit_sliced_df[col].dropna()
        if len(s) > 0:
            vals[col] = float(s.iloc[-1])
        else:
            vals[col] = np.nan
    return pd.Series(vals, dtype="float64")


def decompose(legacy_vals, new_vals):
    """Three-level drift decomposition."""
    common = legacy_vals.index.intersection(new_vals.index)
    L = legacy_vals.reindex(common)
    N = new_vals.reindex(common)
    both_valid = L.notna() & N.notna()
    L = L[both_valid]
    N = N[both_valid]
    n = len(L)
    if n < 30:
        return {"n": n, "spearman": np.nan, "no_flip": np.nan, "exact": np.nan,
                "n_flip": 0, "n_changed": 0}

    sp_all, _ = spearmanr(L, N)

    sign_L = np.sign(L.values)
    sign_N = np.sign(N.values)
    flipped = (sign_L != sign_N) & (sign_L != 0) & (sign_N != 0)
    n_flip = int(flipped.sum())

    no_flip_mask = ~flipped
    if no_flip_mask.sum() >= 30:
        sp_nf, _ = spearmanr(L[no_flip_mask], N[no_flip_mask])
    else:
        sp_nf = np.nan

    rel_diff = np.abs(L.values - N.values) / (np.abs(L.values) + 1e-20)
    changed = rel_diff > 0.05
    n_changed = int(changed.sum())

    exact_mask = ~changed
    if exact_mask.sum() >= 30:
        sp_ex, _ = spearmanr(L[exact_mask], N[exact_mask])
    else:
        sp_ex = np.nan

    return {"n": n, "spearman": round(sp_all, 6), "no_flip": round(sp_nf, 6) if not np.isnan(sp_nf) else None,
            "exact": round(sp_ex, 6) if not np.isnan(sp_ex) else None,
            "n_flip": n_flip, "n_changed": n_changed}


def load_legacy(factor_name, dt):
    path = LEGACY_ROOT / factor_name / "n_raw" / f"{dt}.csv"
    if not path.exists():
        return pd.Series(dtype="float64")
    df = pd.read_csv(path, header=None, names=["code", "value"])
    return df.set_index("code")["value"].astype(float).dropna()


# ── Load matrices ──
print("Loading matrices...")
m_rnd = load_matrix("ricequant_cn_eq_stock_fin_is_all_r_n_d")
m_revenue = load_matrix("ricequant_cn_eq_stock_fin_is_all_revenue")
m_oper_revenue = load_matrix("ricequant_cn_eq_stock_fin_is_all_operating_revenue")

m_bill_recv = load_matrix("ricequant_cn_eq_stock_fin_bs_all_bill_receivable")
m_accts_recv = load_matrix("ricequant_cn_eq_stock_fin_bs_all_net_accts_receivable")
m_prepay = load_matrix("ricequant_cn_eq_stock_fin_bs_all_prepayment")
m_notes_pay = load_matrix("ricequant_cn_eq_stock_fin_bs_all_notes_payable")
m_accts_pay = load_matrix("ricequant_cn_eq_stock_fin_bs_all_accts_payable")
m_adv_cust = load_matrix("ricequant_cn_eq_stock_fin_bs_all_advance_from_customers")
print("Done loading.")

results = {}

for dt in TEST_DATES:
    T = pd.Timestamp(dt)
    print(f"\n{'='*60}")
    print(f"Date: {dt}")

    # ── RDExpenseDividedByGrossRevenue ──
    # Formula: r_n_d / revenue (both cumulative, same Q0 report period)
    # Missing r_n_d → fill 0 (legacy behavior)
    rnd_pit = pit_slice(m_rnd, T)
    rev_pit = pit_slice(m_revenue, T)
    orev_pit = pit_slice(m_oper_revenue, T)

    rnd_q0 = q0_value(rnd_pit)
    rev_q0 = q0_value(rev_pit)
    orev_q0 = q0_value(orev_pit)

    # Variant 1: r_n_d / revenue (fillna 0 for missing r_n_d)
    common_rd = rnd_q0.index.union(rev_q0.index)
    rnd_filled = rnd_q0.reindex(common_rd).fillna(0.0)
    rev_aligned = rev_q0.reindex(common_rd)
    with np.errstate(divide="ignore", invalid="ignore"):
        rdrev_v1 = rnd_filled / rev_aligned.where(rev_aligned > 0.0)
    rdrev_v1 = rdrev_v1.replace([np.inf, -np.inf], np.nan)

    # Variant 2: r_n_d / operating_revenue (fillna 0)
    orev_aligned = orev_q0.reindex(common_rd)
    with np.errstate(divide="ignore", invalid="ignore"):
        rdrev_v2 = rnd_filled / orev_aligned.where(orev_aligned > 0.0)
    rdrev_v2 = rdrev_v2.replace([np.inf, -np.inf], np.nan)

    # Variant 3: r_n_d / revenue, NO fill 0 (only stocks with actual r_n_d)
    with np.errstate(divide="ignore", invalid="ignore"):
        rdrev_v3 = rnd_q0 / rev_q0.reindex(rnd_q0.index).where(rev_q0.reindex(rnd_q0.index) > 0.0)
    rdrev_v3 = rdrev_v3.replace([np.inf, -np.inf], np.nan)

    legacy_rd = load_legacy("RDExpenseDividedByGrossRevenue_SLHTZB", dt)

    rd_results = {}
    for vname, vvals in [("rd_div_revenue_fill0", rdrev_v1),
                         ("rd_div_oper_revenue_fill0", rdrev_v2),
                         ("rd_div_revenue_nofill", rdrev_v3)]:
        d = decompose(legacy_rd, vvals)
        passed = "PASS" if d["spearman"] is not None and d["spearman"] >= THRESHOLD else "FAIL"
        print(f"  RDExp/{vname}: Spearman={d['spearman']} [{passed}]  n={d['n']}  flip={d['n_flip']}  changed={d['n_changed']}  no_flip={d['no_flip']}  exact={d['exact']}")
        rd_results[vname] = {**d, "passed": passed}

    # ── REC_TO_PAY ──
    # Formula: (bill_receivable + net_accts_receivable + prepayment)
    #        / (notes_payable + accts_payable + advance_from_customers)
    br_pit = pit_slice(m_bill_recv, T)
    ar_pit = pit_slice(m_accts_recv, T)
    pp_pit = pit_slice(m_prepay, T)
    np_pit = pit_slice(m_notes_pay, T)
    ap_pit = pit_slice(m_accts_pay, T)
    ac_pit = pit_slice(m_adv_cust, T)

    br_q0 = q0_value(br_pit)
    ar_q0 = q0_value(ar_pit)
    pp_q0 = q0_value(pp_pit)
    np_q0 = q0_value(np_pit)
    ap_q0 = q0_value(ap_pit)
    ac_q0 = q0_value(ac_pit)

    # Align all to common index
    all_stocks = br_q0.index
    for s in [ar_q0, pp_q0, np_q0, ap_q0, ac_q0]:
        all_stocks = all_stocks.union(s.index)

    recv_sum = (br_q0.reindex(all_stocks).fillna(0.0)
                + ar_q0.reindex(all_stocks).fillna(0.0)
                + pp_q0.reindex(all_stocks).fillna(0.0))
    pay_sum = (np_q0.reindex(all_stocks).fillna(0.0)
               + ap_q0.reindex(all_stocks).fillna(0.0)
               + ac_q0.reindex(all_stocks).fillna(0.0))

    with np.errstate(divide="ignore", invalid="ignore"):
        rtp_v1 = recv_sum / pay_sum.where(pay_sum > 0.0)
    rtp_v1 = rtp_v1.replace([np.inf, -np.inf], np.nan)

    # Variant 2: only use net_accts_receivable (no bill_receivable)
    recv_sum_v2 = (ar_q0.reindex(all_stocks).fillna(0.0)
                   + pp_q0.reindex(all_stocks).fillna(0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        rtp_v2 = recv_sum_v2 / pay_sum.where(pay_sum > 0.0)
    rtp_v2 = rtp_v2.replace([np.inf, -np.inf], np.nan)

    # Variant 3: check component stats
    recv_detail = {
        "bill_recv_nonzero": int((br_q0.reindex(all_stocks).fillna(0) != 0).sum()),
        "accts_recv_nonzero": int((ar_q0.reindex(all_stocks).fillna(0) != 0).sum()),
        "prepay_nonzero": int((pp_q0.reindex(all_stocks).fillna(0) != 0).sum()),
        "notes_pay_nonzero": int((np_q0.reindex(all_stocks).fillna(0) != 0).sum()),
        "accts_pay_nonzero": int((ap_q0.reindex(all_stocks).fillna(0) != 0).sum()),
        "adv_cust_nonzero": int((ac_q0.reindex(all_stocks).fillna(0) != 0).sum()),
        "total_stocks": len(all_stocks),
    }

    legacy_rtp = load_legacy("REC_TO_PAY_SLHTZB", dt)

    rtp_results = {}
    for vname, vvals in [("full_6field", rtp_v1),
                         ("no_bill_recv", rtp_v2)]:
        d = decompose(legacy_rtp, vvals)
        passed = "PASS" if d["spearman"] is not None and d["spearman"] >= THRESHOLD else "FAIL"
        print(f"  REC_TO_PAY/{vname}: Spearman={d['spearman']} [{passed}]  n={d['n']}  flip={d['n_flip']}  changed={d['n_changed']}  no_flip={d['no_flip']}  exact={d['exact']}")
        rtp_results[vname] = {**d, "passed": passed}

    # Debug stats for REC_TO_PAY
    print(f"  REC_TO_PAY components: {recv_detail}")

    # Legacy stats
    print(f"  Legacy RDExp: n={legacy_rd.notna().sum()}, median={legacy_rd.median():.4f}, zeros={(legacy_rd==0).sum()}")
    print(f"  Legacy RTP: n={legacy_rtp.notna().sum()}, median={legacy_rtp.median():.4f}")

    results[dt] = {
        "rd_expense": rd_results,
        "rec_to_pay": rtp_results,
        "rec_to_pay_components": recv_detail,
    }

# ── Summary ──
print(f"\n{'='*60}")
print("SUMMARY")
print(f"{'='*60}")

for factor_key, variant_key in [
    ("rd_expense", "rd_div_revenue_fill0"),
    ("rd_expense", "rd_div_revenue_nofill"),
    ("rec_to_pay", "full_6field"),
]:
    passed = sum(1 for dt in TEST_DATES if results[dt][factor_key][variant_key]["passed"] == "PASS")
    spears = [results[dt][factor_key][variant_key]["spearman"] for dt in TEST_DATES
              if results[dt][factor_key][variant_key]["spearman"] is not None]
    sp_min = min(spears) if spears else None
    sp_med = float(np.median(spears)) if spears else None
    print(f"{factor_key}/{variant_key}: {passed}/{len(TEST_DATES)} PASS  min={sp_min}  median={sp_med}")

# Save results
out_path = PROJ / "factor/research/panyue/legacy_whf_factors_daily/exploration/drift_ablation_fin_field_group_results.json"
with open(out_path, "w") as f:
    json.dump(results, f, indent=2, default=str)
print(f"\nResults saved to {out_path}")
