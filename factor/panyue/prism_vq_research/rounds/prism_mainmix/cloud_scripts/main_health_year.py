import argparse
import json
from pathlib import Path
import statistics

from main_health import DOMAINS, require, save


def mean(values):
    values = [x for x in values if x is not None]
    return statistics.fmean(values) if values else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    inventory = json.loads((args.output / "inventory.json").read_text())
    evaluations = [json.loads(p.read_text()) for p in sorted((args.output / "evaluations").glob("*.json"))]
    checkpoints = {(r["key"], r["year"], r["seed"]): r["sha256"] for r in inventory["records"] if r["stage"] == 2}
    seen = set()
    for evaluation in evaluations:
        identity = (evaluation["key"], evaluation["year"], evaluation["seed"])
        require(identity not in seen, f"Duplicate evaluation: {identity}")
        seen.add(identity)
        require(evaluation["inputs"]["checkpoint"] == checkpoints.get(identity), f"Evaluation/inventory checkpoint mismatch: {identity}")
    report = []
    for key in DOMAINS:
        rows = [r for r in inventory["records"] if r["key"] == key]
        errors = [r for r in inventory["errors"] if r["key"] == key]
        s1, s2 = ([r for r in rows if r["stage"] == stage] for stage in (1, 2))
        ev = [r for r in evaluations if r["key"] == key]
        years = sorted({r["year"] for r in ev})
        by_year = {}
        for year in years:
            selected = [r for r in ev if r["year"] == year]
            by_year[str(year)] = {"seeds": sorted(r["seed"] for r in selected)}
            for split in ("train", "train_recent", "valid", "test"):
                by_year[str(year)][split] = {metric: mean([r["summary"][split][metric] for r in selected])
                                             for metric in ("rank_ic", "mse", "zero_mse", "skill_vs_zero", "prediction_std", "scored_fraction")}
                by_year[str(year)][split]["days_per_seed"] = [r["summary"][split]["days"] for r in selected]
        parity = [p for r in ev for p in r["native_test_parity"].values()]
        parity_summary = {"evaluated_seed_days": len(parity),
                          "cross_device_code_flips": sum(p["code_flips"] for p in parity),
                          "strict_parity_failed_seed_days": sum(not p["strict_parity_pass"] for p in parity),
                          "max_abs_difference": max((p["max_abs_difference"] for p in parity), default=None),
                          "min_rank_correlation": min((p["rank_correlation"] for p in parity if p["rank_correlation"] is not None), default=None)}
        ties = [p for p in parity if p.get("router_tie_rows")]
        parity_summary["router_tie"] = {
            "rule": "rows whose code has a two-expert gate margin below the float32 machine epsilon; excluded from same-code parity",
            "evaluations_with_tie_codes": sum(bool(r.get("router_tie", {}).get("codes")) for r in ev),
            "seed_days_with_tie_rows": len(ties), "tie_rows": sum(p["router_tie_rows"] for p in ties),
            "max_abs_difference": max((p["router_tie_max_abs_difference"] for p in ties), default=None)}
        row = {"key": key, "stage1_verified": len(s1), "stage2_verified": len(s2), "errors": errors,
               "cross_device_reference": parity_summary,
               "best_epoch_median": statistics.median(r["best_epoch"] for r in s2) if s2 else None,
               "checkpoint_log_mismatches": sum(r.get("log_matches_checkpoint_history") is False for r in rows),
               "native_evaluations": len(ev), "by_year": by_year,
               "evidence": "integrity_issue" if errors else "descriptive_generalization_evidence" if ev else "checkpoint_integrity_only",
               "overfit_diagnosis": "not_identified_by_this_audit"}
        report.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    save(args.output / "summary.json", {"version": 2, "domains": report,
         "limits": ["No strong-overfit threshold or domain health ranking is used.",
                    "Positive test IC and early stopping do not prove absence of overfitting.",
                    "Five seeds share dates and training data; seed count is not sample size.",
                    "Sampled blocked-date statistics are descriptive, not significance tests.",
                    "Train/test gaps also include regime, membership, and label-availability shifts."]})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
