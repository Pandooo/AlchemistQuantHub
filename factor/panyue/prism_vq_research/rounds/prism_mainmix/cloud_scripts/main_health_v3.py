import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd
import torch

DOMAINS = {
    "csi300": ("r2", None), "csi500": ("r3_csi500", "中证500"),
    "csi800": ("PRISM_VQ_MAIN_csi800", "中证800"), "allA": ("r3_cold", None),
    "chinext": ("r3_chinext", "创业板"), "dividend": ("PRISM_VQ_MAIN_dividend", "红利"),
    "tech": ("r3_tech", "科技"), "pharma": ("PRISM_VQ_MAIN_pharma", "医药"),
    "consumer": ("r3_consumer", "消费"), "newenergy": ("PRISM_VQ_MAIN_newenergy", "新能源"),
    "manufacturing": ("PRISM_VQ_MAIN_manufacturing", "制造"),
    "resource": ("PRISM_VQ_MAIN_resource", "资源周期"),
    "emerging": ("PRISM_VQ_MAIN_emerging", "新兴产业"),
}
SUFFIX = Path("h05_l20/style6")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=1).encode("utf-8"))
    os.replace(tmp, path)


def checkpoint_path(project, key, year, seed):
    name = DOMAINS[key][0]
    return project / "rounds" / name / "checkpoints" / SUFFIX / f"Y{year}" / f"stage2_s{seed}.pt"


def contract(st, key, year, seed=None):
    require((st["H"], st["L"], st["year"], st["variant"]) == (5, 20, year, "style6"), "Wrong model contract")
    require(not st.get("warm_from") and not st.get("compress"), "Not the frozen cold-start MAIN")
    require(st.get("train_domain") == DOMAINS[key][1], "Domain mismatch")
    if seed is not None:
        require(st["seed"] == seed, "Seed mismatch")
    overrides = st.get("stage2_overrides", {})
    require(all(v is None or (k == "earlystop" and v == "loss") for k, v in overrides.items()), "Unexpected MAIN override")
    require(st["segments"]["train"][1] < st["segments"]["valid"][0] < st["segments"]["test"][0], "Split order mismatch")


def history_record(st):
    history = st["history"]
    require([r["epoch"] for r in history] == list(range(1, st["epochs_run"] + 1)), "Checkpoint history is not contiguous")
    best, epoch = float("inf"), 0
    for row in history:
        require(np.isfinite([row["val"], *row["train"]]).all(), "Nonfinite training history")
        criterion = -row["val_score"] if "val_score" in row else row["val"]
        if criterion < best - 1e-5:
            best, epoch = criterion, row["epoch"]
    require(epoch == st["best_epoch"] and abs(best - st["best_val"]) <= 1e-7, "Selected epoch/criterion does not reproduce")
    for value in st["model"].values():
        if value.is_floating_point():
            require(bool(torch.isfinite(value).all()), "Nonfinite model tensor")
    first, selected, last = history[0], history[epoch - 1], history[-1]
    return {
        "epochs": st["epochs_run"], "best_epoch": epoch, "selected_val": selected["val"],
        "first_val": first["val"], "last_val": last["val"],
        "post_best_val_change": last["val"] - selected["val"],
        "post_best_train_change_not_generalization_gap": last["train"][0] - selected["train"][0],
        "patience_exhausted": st["epochs_run"] - epoch >= 15,
        "max_epochs_reached": st["epochs_run"] == 70,
        "criterion": "negative_val_score" if "val_score" in selected else "validation_total_loss",
    }


def inventory(args):
    records, errors = [], []
    for key in args.keys:
        for year in args.years:
            for seed in (None, *range(5)):
                path = checkpoint_path(args.project, key, year, seed or 0)
                if seed is None:
                    path = path.with_name("stage1_s42.pt")
                try:
                    st = torch.load(path, map_location="cpu", weights_only=False)
                    contract(st, key, year, seed)
                    row = {"key": key, "year": year, "stage": 1 if seed is None else 2, "seed": seed,
                           "checkpoint": str(path), "sha256": digest(path), "segments": st["segments"],
                           "training_code": st.get("code", {}), **history_record(st)}
                    log = path.parents[4] / "logs" / SUFFIX / f"Y{year}" / ("stage1.jsonl" if seed is None else f"stage2_s{seed}.jsonl")
                    if log.exists():
                        logged = [json.loads(s) for s in log.read_text().splitlines() if s.strip()]
                        row["log_rows"] = len(logged)
                        row["log_matches_checkpoint_history"] = logged == st["history"]
                    if seed is not None:
                        meta = path.parents[4] / "preds" / SUFFIX / f"Y{year}" / f"s{seed}.json"
                        info = json.loads(meta.read_text())
                        require(info["best_epoch"] == st["best_epoch"], "Prediction metadata epoch mismatch")
                        row["oos_seed_rank_ic"] = info["rank_ic"]
                        row["oos_days"] = info["days"]
                        if year == 2026 and key in ("csi300", "tech"):
                            alias = args.project / "rounds" / ("r2_y" if key == "csi300" else "r3_tech_y") / "checkpoints" / SUFFIX / f"Y{year}" / path.name
                            row["extended_alias_identical"] = digest(alias) == row["sha256"]
                            require(row["extended_alias_identical"], "Extended checkpoint alias changed")
                    records.append(row)
                except Exception as exc:
                    errors.append({"key": key, "year": year, "seed": seed, "path": str(path), "error": str(exc)})
        print("INVENTORY", key, "records", len(records), "errors", len(errors), flush=True)
    output = {"version": 2, "records": records, "errors": errors,
              "warning": "Post-best rebound is descriptive only; no overfit/underfit diagnosis from early stopping or cross-domain IC."}
    save(args.output / "inventory.json", output)
    pd.DataFrame(records).to_csv(args.output / "inventory.csv", index=False)
    return 1 if errors else 0


def select_days(days, count):
    days = np.asarray(days, dtype=int)
    if not count or len(days) <= count:
        return days
    size = min(20, count)
    blocks = (count + size - 1) // size
    starts = np.linspace(0, len(days) - size, blocks).round().astype(int)
    selected = np.unique(np.concatenate([days[s:s + size] for s in starts]))
    return selected[:count]


class AuditPack:
    def __init__(self, args, key, st):
        name = st.get("pack_round", "r2" if key == "csi300" else "r3")
        self.device = torch.device(getattr(args, "device", "cpu"))
        self.path = args.project / "rounds" / name / "cache/pack"
        meta = json.loads((self.path / "meta.json").read_text())
        self.dates = pd.to_datetime(meta["dates"])
        self.symbols = np.asarray(meta["symbols"])
        self.feat = np.load(self.path / "feat_raw.npy", mmap_mode="r")
        self.labels = np.load(self.path / "labels.npy", mmap_mode="r")
        self.member = np.load(self.path / "member.npy").copy()
        self.source_hashes = {str(self.path / "meta.json"): digest(self.path / "meta.json")}
        if DOMAINS[key][1]:
            domains_path = args.project / "rounds/r3/inputs/domains_month_end.parquet"
            self.source_hashes[str(domains_path)] = digest(domains_path)
            df = pd.read_parquet(domains_path, columns=["date", "symbol", "domain"])
            df = df[df.domain == DOMAINS[key][1]]
            me = pd.crosstab(pd.to_datetime(df.date), df.symbol).gt(0).reindex(columns=self.symbols, fill_value=False)
            pos = me.index.searchsorted(self.dates, side="right") - 1
            mask = np.zeros_like(self.member)
            mask[pos >= 0] = me.to_numpy()[pos[pos >= 0]]
            self.member &= mask
        self.first = np.load(self.path / "first_idx.npy")
        self.prior_raw = np.load(self.path / "prior_raw_style6_w20.npy").astype(np.float64)
        require(self.feat.shape[2] == 158 and self.prior_raw.shape[1] == 6, "Input shape mismatch")
        self.source_stats = {str(self.path / f): [int((self.path / f).stat().st_size), int((self.path / f).stat().st_mtime_ns)]
                             for f in ("feat_raw.npy", "labels.npy", "member.npy", "first_idx.npy", "prior_raw_style6_w20.npy")}
        self.meta_sha = digest(self.path / "meta.json")
        self.set_norm(st["norm"])

    def set_norm(self, norm):
        self.norm = norm
        self.med = torch.tensor(norm["feature_median"], dtype=torch.float32, device=self.device)
        self.scale = torch.tensor(norm["feature_scale"], dtype=torch.float32, device=self.device)
        p = np.clip((self.prior_raw - np.asarray(norm["prior_median"])) / np.asarray(norm["prior_scale"]), -3, 3)
        p[np.isnan(p)] = 0
        self.prior = torch.from_numpy(p.astype(np.float32)).to(self.device)

    def eligible(self, d, test):
        base = self.member[d] & (d >= self.first) & (d >= 19)
        if not test:
            base &= ~np.isnan(self.labels[d, :, :10]).any(axis=1)
        return np.flatnonzero(base)

    def batch(self, d, test):
        s = self.eligible(d, test)
        idx = np.maximum(d + np.arange(-19, 1)[None, :], self.first[s, None])
        x = torch.from_numpy(np.array(self.feat[idx, s[:, None]], dtype=np.float32)).to(self.device)
        x = torch.nan_to_num(((x - self.med) / self.scale).clamp_(-3, 3), nan=0.0)
        return s, x, self.prior[d].unsqueeze(0).expand(len(s), -1)


FLOAT32_EPS = float(np.finfo(np.float32).eps)
ROUTER_TIE_RULE = "code whose two-expert gate margin is below the float32 machine epsilon"


def compare_reference(reference, symbols, pred, codes, report_cpu=False, tie_codes=()):
    require(reference.index.is_unique and set(reference.index) == set(symbols), "Native prediction universe mismatch")
    ref = reference.reindex(symbols)
    pred, codes = np.asarray(pred), np.asarray(codes)
    require(np.isfinite(pred).all() and np.isfinite(ref.pred).all(), "Nonfinite reference prediction")
    error = np.abs(ref.pred.to_numpy() - pred)
    same = ref.code.to_numpy() == codes
    # A tied router cannot be resolved in float32, so the expert (and prediction) may differ across devices with the same code.
    tie = np.isin(np.asarray(codes), np.asarray(sorted(tie_codes), dtype=int)) if len(tie_codes) else np.zeros(len(codes), dtype=bool)
    stable = same & ~tie
    same_max = float(error[stable].max()) if stable.any() else None
    tie_max = float(error[tie].max()) if tie.any() else None
    strict = float(error.max()) <= 1e-5
    if report_cpu:
        require(same_max is None or same_max <= 1e-5, f"Same-code CPU prediction mismatch: {same_max}")
    else:
        require(strict, f"Native prediction parity failed: max_diff={float(error.max())}")
    new = pd.Series(pred, index=ref.index)
    a, b = ref.pred.rank(), new.rank()
    corr = float(a.corr(b)) if a.std() > 0 and b.std() > 0 else None
    n = min(30, len(ref))
    return {"rows": len(ref), "code_flips": int((~same).sum()), "max_abs_difference": float(error.max()),
            "mean_abs_difference": float(error.mean()), "same_code_max_abs_difference": same_max,
            "strict_parity_pass": strict, "rank_correlation": corr,
            "top30_overlap": len(set(ref.pred.nlargest(n).index) & set(new.nlargest(n).index)),
            "top30_size": n, "mode": "cpu_reference_report" if report_cpu else "strict",
            "router_tie_codes": sorted(set(int(c) for c in codes[tie])), "router_tie_rows": int(tie.sum()),
            "router_tie_max_abs_difference": tie_max}


def day_metrics(pred, raw):
    ranked = ((pd.Series(raw).rank(pct=True).to_numpy() - 0.5) * 3.46).astype(np.float32)
    p, y = np.asarray(pred, dtype=np.float64), ranked.astype(np.float64)
    mse, baseline = float(np.mean((p - y) ** 2)), float(np.mean(y ** 2))
    rank_pred = pd.Series(p).rank().to_numpy()
    rank_y = pd.Series(raw).rank().to_numpy()
    ic = float(np.corrcoef(rank_pred, rank_y)[0, 1]) if np.std(rank_pred) > 0 and np.std(rank_y) > 0 else None
    return {"mse": mse, "zero_mse": baseline, "skill_vs_zero": 1 - mse / baseline,
            "rank_ic": ic, "prediction_std": float(p.std()), "label_std": float(y.std())}


def summarize_days(rows):
    if not rows:
        return {"days": 0}
    out = {"days": len(rows), "scored_rows": sum(r["n_scored"] for r in rows),
           "forward_rows": sum(r["n_forward"] for r in rows),
           "undefined_ic_days": sum(r["rank_ic"] is None for r in rows)}
    for field in ("mse", "zero_mse", "rank_ic", "prediction_std", "label_std"):
        values = [r[field] for r in rows if r[field] is not None]
        out[field] = float(np.mean(values)) if values else None
    out["skill_vs_zero"] = 1 - out["mse"] / out["zero_mse"]
    out["scored_fraction"] = out["scored_rows"] / out["forward_rows"]
    return out


def evaluate(args):
    sys.path.insert(0, str(args.code_dir))
    from prism_vq_model import Stage2Predictor
    for key in args.keys:
        for year in args.years:
            pack = None
            for seed in args.seeds:
                started = time.monotonic()
                path = checkpoint_path(args.project, key, year, seed)
                st = torch.load(path, map_location="cpu", weights_only=False)
                contract(st, key, year, seed)
                prediction = args.project / "rounds" / DOMAINS[key][0] / "preds" / SUFFIX / f"Y{year}" / f"s{seed}.parquet"
                fingerprint = {"checkpoint": digest(path), "script": digest(Path(__file__)),
                               "model_code": digest(args.code_dir / "prism_vq_model.py"),
                               "prediction": digest(prediction), "days_per_split": args.days,
                               "device": args.device, "torch": torch.__version__, "threads": args.threads,
                               "cpu_reference_report": args.cpu_reference_report, "router_tie_rule": ROUTER_TIE_RULE}
                target = args.output / "evaluations" / f"{key}_{year}_s{seed}.json"
                if pack is None:
                    pack = AuditPack(args, key, st)
                else:
                    pack.set_norm(st["norm"])
                for source, expected in pack.source_hashes.items():
                    require(digest(Path(source)) == expected, "Metadata/domain input changed during evaluation")
                fingerprint.update(input_stats=pack.source_stats, input_hashes=pack.source_hashes)
                if target.exists():
                    old = json.loads(target.read_text())
                    require(old["inputs"] == fingerprint, "Existing evaluation provenance changed")
                    print("SKIP", target.name, flush=True)
                    continue
                model = Stage2Predictor(158, 6, seq_len=20, pred_len=20).to(pack.device)
                model.load_state_dict(st["model"], strict=True)
                model.eval()
                # The gate reads only the code vector, so one margin per code tells whether the expert choice is resolvable.
                with torch.no_grad():
                    gate = torch.softmax(model.fusion.moe.gate(model.fusion.norm_z(model.quantizer.embedding.weight)), dim=1)
                top2 = gate.topk(2, dim=1).values
                margin = top2[:, 0] - top2[:, 1]
                tie_codes = np.flatnonzero(margin < FLOAT32_EPS).tolist()
                tie_margins = {int(c): float(margin[c]) for c in tie_codes}
                rows, overlap, summary = {}, {}, {}
                old_df = pd.read_parquet(prediction, columns=["date", "symbol", "pred", "code"])
                old_df["date"] = pd.to_datetime(old_df.date)
                require(not old_df.duplicated(["date", "symbol"]).any(), "Duplicate native prediction")
                old_groups = {pd.Timestamp(d): g.set_index("symbol") for d, g in old_df.groupby("date", sort=False)}
                for split in ("test", "valid", "train_recent", "train"):
                    segment = st["segments"]["train" if split.startswith("train") else split]
                    lo, hi = map(pd.Timestamp, segment)
                    if split == "train_recent":
                        lo = max(lo, pd.Timestamp(f"{year - 2}-01-01"))
                    days = np.flatnonzero((pack.dates >= lo) & (pack.dates <= hi))
                    eligible = [int(d) for d in days if len(pack.eligible(int(d), split == "test")) >= 2]
                    chosen = select_days(eligible, args.days)
                    result = []
                    for d in chosen:
                        s, x, prior = pack.batch(int(d), split == "test")
                        with torch.no_grad():
                            pred, aux, codes = model(x, prior)
                        yhat = pred.cpu().numpy()
                        require(np.isfinite(yhat).all(), "Nonfinite inference")
                        if split == "test":
                            overlap[str(pack.dates[d].date())] = compare_reference(
                                old_groups[pack.dates[d]], pack.symbols[s], yhat, codes.cpu().numpy(), args.cpu_reference_report, tie_codes)
                        raw = np.asarray(pack.labels[d, s, :10])
                        # Future label availability filters scoring only, never test attention inputs.
                        scored = np.isfinite(raw).all(axis=1)
                        if scored.sum() < 3:
                            continue
                        metrics = day_metrics(yhat[scored], raw[scored, 4])
                        result.append({"date": str(pack.dates[d].date()), "n_forward": len(s),
                                       "n_scored": int(scored.sum()), "aux": float(aux), **metrics})
                    require(result, f"No scoreable dates: {key}/{year}/{seed}/{split}")
                    rows[split] = result
                    summary[split] = {"eligible_days": len(eligible), "sampling": "all" if len(chosen) == len(eligible) else "deterministic_spread_blocks",
                                      **summarize_days(result)}
                    print("SPLIT", key, year, seed, split, summary[split], flush=True)
                for split in ("valid", "test"):
                    tr_ic, heldout_ic = summary["train_recent"]["rank_ic"], summary[split]["rank_ic"]
                    summary[f"train_recent_minus_{split}_ic"] = None if tr_ic is None or heldout_ic is None else tr_ic - heldout_ic
                require(digest(path) == fingerprint["checkpoint"], "Checkpoint changed during evaluation")
                require(digest(prediction) == fingerprint["prediction"], "Native prediction changed during evaluation")
                for source, expected in pack.source_hashes.items():
                    require(digest(Path(source)) == expected, "Metadata/domain input changed during evaluation")
                for source, signature in pack.source_stats.items():
                    stat = Path(source).stat()
                    require([stat.st_size, stat.st_mtime_ns] == signature, "Input changed during evaluation")
                save(target, {"version": 2, "key": key, "year": year, "seed": seed,
                              "inputs": fingerprint, "checkpoint": str(path), "selected": history_record(st),
                              "summary": summary, "daily": rows, "native_test_parity": overlap,
                              "router_tie": {"rule": ROUTER_TIE_RULE, "float32_eps": FLOAT32_EPS, "codes": tie_margins},
                              "seconds": time.monotonic() - started,
                              "limits": ["Validation selected this checkpoint; not an independent holdout.",
                                         "Test is historically inspected; no model selection is performed here.",
                                         "Temporal generalization gaps alone cannot distinguish overfitting from regime change.",
                                         "Native attention contexts retained; full10 availability filters scoring only.",
                                         "Sampled dates are descriptive, not formal significance tests; seeds are correlated.",
                                         "CPU reference-report mode records cross-device code flips; it is not a strict GPU reproduction.",
                                         "Rows whose code has a router tie below float32 resolution are reported separately and are not counted as same-code parity.",
                                         "main_health_v3.py differs from main_health.py only in router-tie handling."]})
                print("EVALUATED", target.name, "seconds", round(time.monotonic() - started, 2), flush=True)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=("inventory", "evaluate"))
    ap.add_argument("--project", type=Path, required=True)
    ap.add_argument("--code-dir", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--keys", nargs="+", choices=tuple(DOMAINS), default=list(DOMAINS))
    ap.add_argument("--years", nargs="+", type=int, default=list(range(2016, 2027)))
    ap.add_argument("--seeds", nargs="+", type=int, default=list(range(5)))
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--cpu-reference-report", action="store_true")
    args = ap.parse_args()
    require(not args.cpu_reference_report or args.device == "cpu", "Reference-report mode requires CPU")
    require(args.days >= 0 and all(0 <= s <= 4 for s in args.seeds), "Invalid diagnostic selection")
    require(args.output.is_absolute() and args.output != args.project, "Separate absolute audit output required")
    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    return inventory(args) if args.phase == "inventory" else evaluate(args)


if __name__ == "__main__":
    raise SystemExit(main())
