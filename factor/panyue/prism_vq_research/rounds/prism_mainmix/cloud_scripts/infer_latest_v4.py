import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import torch

from prepare_mix import DOMAINS


MAIN_SOURCE = {"csi500": "r3_csi500", "chinext": "r3_chinext", "consumer": "r3_consumer", "allA": "r3_cold"}
SUFFIX = Path("h05_l20/style6/Y2026")


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


class LatestPack:
    def __init__(self, pack, bars, norm, domain, r2, device, year=2026, member_override=None):
        meta = json.loads((pack / "meta.json").read_text())
        dates, symbols = pd.to_datetime(meta["dates"]), meta["symbols"]
        member = np.load(pack / "member.npy").copy()
        if member_override is not None:
            require(member_override.shape == member.shape and member_override.dtype == np.bool_, "Daily index-member override mismatch")
            member = member_override.copy()
        if domain:
            member &= r2.domain_mask(domain, dates, symbols)
        columns = np.flatnonzero(member.any(axis=0))
        require(len(columns) > 1, "Empty inference universe")
        self.symbols = [symbols[i] for i in columns]
        self.H, self.seq_len, self.device = 5, 20, device
        self.bars_per_day, self.bar_step, self.alpha_neutral = 0, 1, False
        self.extra_h = (4, 9)
        if bars:
            bm = json.loads((bars / "meta.json").read_text())
            require(bm["dates"] == meta["dates"] and bm["symbols"] == symbols, "Daily/bar axes mismatch")
            self.bars_per_day, self.bar_step = int(bm["bars_per_day"]), int(bm.get("step_days", 1))
            require(norm["bars"]["bars_per_day"] == self.bars_per_day and norm["bars"].get("step_days", 1) == self.bar_step, "Checkpoint frequency mismatch")
        B = max(1, self.bars_per_day)
        first_test = int(dates.searchsorted(f"{year}-01-01"))
        begin = max(0, first_test - self.seq_len * self.bar_step)
        self.dates = dates[begin:]
        first = np.load(pack / "first_idx.npy")[columns]
        t = np.arange(begin, len(dates))
        eligible = member[begin:, columns] & (t[:, None] >= first) & (t[:, None] >= self.seq_len - 1)
        last_prior = pd.Timestamp(meta["priors"]["style6"]["last_daily_date"])
        last = dates[min(int(dates.searchsorted(last_prior, side="right")), len(dates) - 1)]
        days = np.flatnonzero((self.dates >= f"{year}-01-01") & (self.dates <= min(last, pd.Timestamp(f"{year}-12-31"))))
        self.idx_dev = {"test": [(int(d), torch.as_tensor(np.flatnonzero(eligible[d]), device=device))
                                 for d in days if int(eligible[d].sum()) >= 2]}
        require(self.idx_dev["test"], "No inference days")
        source = bars / "feat_bars.npy" if bars else pack / "feat_raw.npy"
        host = np.load(source, mmap_mode="r")
        require(host.dtype == np.float32 and host.shape == (len(dates) * B, len(symbols), 158), "Feature contract mismatch")
        self.feat = torch.from_numpy(np.ascontiguousarray(host[begin * B:, columns])).to(device)
        fit = norm["bars"] if bars else norm
        med = torch.tensor(fit["feature_median"], dtype=torch.float32, device=device)
        scale = torch.tensor(fit["feature_scale"], dtype=torch.float32, device=device)
        require(med.shape == scale.shape == (158,), "Checkpoint normalization dimension mismatch")
        for lo in range(0, len(self.feat), 256):
            block = ((self.feat[lo:lo + 256] - med) / scale).clamp_(-3, 3)
            self.feat[lo:lo + 256] = torch.nan_to_num(block, nan=0.0)
        self.n_feat = self.feat.shape[-1]
        prior = np.load(pack / "prior_raw_style6_w20.npy")[begin:].astype(np.float64)
        prior = np.clip((prior - np.asarray(norm["prior_median"])) / np.asarray(norm["prior_scale"]), -3, 3)
        prior[np.isnan(prior)] = 0.0
        self.prior = torch.from_numpy(prior.astype(np.float32)).to(device)
        self.n_prior = self.prior.shape[-1]
        self.raw = torch.from_numpy(np.ascontiguousarray(np.load(pack / "labels.npy", mmap_mode="r")[begin:, columns, :5])).to(device)
        self.first_idx = torch.as_tensor(first.astype(np.int64) - begin, device=device)
        self.steps = torch.arange(-self.seq_len + 1, 1, device=device)
        if bars:
            self.first_idx_bar = torch.as_tensor(np.load(bars / "first_idx_bar.npy")[columns].astype(np.int64) - begin * B, device=device)
            self.steps_bar = torch.arange(-self.seq_len * B + 1, 1, device=device) * self.bar_step
        self.norm = norm
        print("INFERENCE_PACK", domain, len(self.dates), len(self.symbols), list(self.feat.shape), "checkpoint normalization; no fit", flush=True)

    def batch(self, split, i):
        require(split == "test", "Inference-only pack cannot train")
        d, s = self.idx_dev[split][i]
        if self.bars_per_day:
            end = d * self.bars_per_day + self.bars_per_day - 1
            raw, first = end + self.steps_bar[None, :], self.first_idx_bar[s][:, None]
            if self.bar_step > 1:
                idx = torch.where(raw < first, first + torch.remainder(end - first, self.bar_step), raw)
            else:
                idx = torch.maximum(raw, first)
        else:
            idx = torch.maximum(d + self.steps[None, :], self.first_idx[s][:, None])
        x = self.feat[idx, s[:, None]]
        prior = self.prior[d].unsqueeze(0).expand(len(s), -1)
        labels = self.raw[d, s]
        return d, s, x, prior, torch.cat([labels, labels[:, self.H - 1:self.H]], dim=1)


def check_overlap(old_path, new):
    old = pd.read_parquet(old_path).set_index(["date", "symbol"]).sort_index()
    end = old.index.get_level_values("date").max()
    repaired = pd.Timestamp("2026-07-09")   # raw 空日修复 (SPEC.4.42): 修复前建的训练包, 旧预测没有这一天
    keep = new.date <= end
    if (old.index.get_level_values("date") == repaired).any():
        repaired = None                      # 旧预测已含这一天 (修复后建的包), 按全部日期对账
    else:
        keep &= new.date != repaired
    got = new[keep].set_index(["date", "symbol"]).sort_index()
    require(old.index.is_unique and got.index.equals(old.index), "Prediction overlap keys differ")
    require(np.isfinite(got.pred).all(), "Nonfinite prediction")
    delta = np.abs(old.pred.to_numpy() - got.pred.to_numpy())
    require(np.isfinite(delta).all() and float(delta.max()) <= 1e-5,
            f"Prediction overlap failed: max absolute difference {float(np.nanmax(delta))}")
    return {"rows": len(old), "max_abs_difference": float(delta.max()), "start": str(old.index.get_level_values("date").min().date()),
            "end": str(end.date()), "repaired_dates_inside_overlap": ["2026-07-09"] if repaired is not None else []}


def cpu_overlap(pack, model, old_path, new):
    from main_health import compare_reference
    old = pd.read_parquet(old_path)
    require(not old.duplicated(["date", "symbol"]).any(), "Duplicate native reference")
    groups = {pd.Timestamp(d): g.set_index("symbol") for d, g in new.groupby("date", sort=False)}
    expected = old.set_index(["date", "symbol"]).index.sort_values()
    observed = new[new.date <= old.date.max()].set_index(["date", "symbol"]).index.sort_values()
    # Dates the original pack left empty may now carry predictions (SPEC.4.42 repaired dates); nothing else may differ.
    empty_days = {pd.Timestamp(pack.dates[d]) for d in range(len(pack.dates)) if not pack.member[d].any()}
    extra_dates = {pd.Timestamp(d) for d in observed.difference(expected).get_level_values(0)}
    require(extra_dates <= empty_days and not len(expected.difference(observed)), "CPU extension overlap keys differ")
    reports, maximum = {}, 0.0
    for day, frame in old.groupby("date", sort=False):
        d = int(pack.dates.get_loc(day))
        s, x, prior = pack.batch(d, True)
        with torch.no_grad():
            pred, _, codes = model(x, prior)
        values, symbols = pred.cpu().numpy(), pack.symbols[s]
        ref = frame.set_index("symbol")
        report = compare_reference(ref, symbols, values, codes.cpu().numpy(), True)
        current = groups[pd.Timestamp(day)].reindex(symbols)
        require(set(groups[pd.Timestamp(day)].index) == set(symbols), "CPU replay universe changed")
        delta = float(np.abs(current.pred.to_numpy() - values).max())
        require(np.isfinite(delta) and delta <= 1e-5, f"CPU old/new pack parity failed: {day} {delta}")
        require(np.array_equal(current.code.to_numpy(), codes.cpu().numpy()), "CPU old/new code assignments differ")
        maximum = max(maximum, delta)
        reports[str(pd.Timestamp(day).date())] = report
    return {"rows": len(old), "max_abs_difference": maximum, "same_backend_parity_pass": True,
            "reference_device_report": reports, "start": str(old.date.min().date()), "end": str(old.date.max().date()),
            "repaired_dates_inside_overlap": sorted(str(d.date()) for d in extra_dates)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--code-dir", type=Path, required=True)
    parser.add_argument("--key", choices=(*DOMAINS, "csi300"), required=True)
    parser.add_argument("--model", choices=("MAIN", "MIX"), required=True)
    parser.add_argument("--scale", choices=("d", "w5", "m30"), default="d")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--cpu-reference-report", action="store_true")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--member-override", type=Path, default=None,
                        help="Investable membership on the pack axes; defaults to member_override_v2.npz beside this script")
    args = parser.parse_args()
    if args.member_override is None and Path(__file__).with_name("member_override_v2.npz").exists():
        args.member_override = Path(__file__).with_name("member_override_v2.npz")
    if args.member_override is not None:
        args.member_override = args.member_override.resolve()
        require(args.member_override.is_absolute() and args.member_override.is_file(), "Member override must be an existing absolute path")
    require(not args.cpu_reference_report or (args.device == "cpu" and args.model == "MAIN"), "CPU report requires MAIN on CPU")
    if args.device == "cpu":
        torch.set_num_threads(args.threads)
        torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    require(args.project.is_absolute() and args.code_dir.is_absolute(), "Absolute paths required")
    require(args.model == "MIX" or args.scale == "d", "MAIN must use daily input")
    os.environ["PRISM_R2_PROJECT"] = str(args.project)
    sys.path.insert(0, str(args.code_dir))
    import train_r2 as R2
    if args.model == "MIX":
        import train_r4 as R4
    rounds = args.project / "rounds"
    source = (MAIN_SOURCE.get(args.key, "PRISM_VQ_MAIN_" + args.key) if args.model == "MAIN" else
              "PRISM_VQ_MIX_" + args.key + "_" + args.scale)
    ckdir, olddir = rounds / source / "checkpoints" / SUFFIX, rounds / source / "preds" / SUFFIX
    member_file, member_override = None, None
    if args.key == "csi300":
        require((args.model, args.scale) == ("MIX", "w5"), "Only the missing CSI300 weekly inference needs extension")
        source = "r8_w5"
        ckdir, olddir = rounds / source / "checkpoints" / SUFFIX, rounds / source / "preds" / SUFFIX
        member_file = Path(__file__).with_name("csi300_member_ext.npz")
    pack = rounds / "prism_px_allA_ext/cache/pack"
    bars = None if args.scale == "d" else rounds / ("r8_bars" if args.scale == "w5" else "r7_bars") / ("mainmix_allA_" + args.scale + "_ext")
    metas = [pack / "meta.json"] + ([bars / "meta.json"] if bars else [])
    for path in metas:
        meta = json.loads(path.read_text())
        require(meta.get("complete") is True and meta["dates"][-1] == "2026-12-02", f"Incomplete extension: {path}")
    if member_file:
        meta = json.loads((pack / "meta.json").read_text())
        with np.load(member_file) as z:
            require(z["dates"].tolist() == meta["dates"] and z["symbols"].tolist() == meta["symbols"], "CSI300 daily membership axes mismatch")
            member_override = z["member"]
        metas.append(member_file)
    override_path = None
    if args.member_override is not None and args.key != "csi300":
        meta = json.loads((pack / "meta.json").read_text())
        with np.load(args.member_override, allow_pickle=False) as z:
            require(z["dates"].tolist() == meta["dates"] and z["symbols"].tolist() == meta["symbols"], "Investable override axes mismatch")
            require(z["member"].dtype == np.bool_ and z["member"].shape == (len(meta["dates"]), len(meta["symbols"])), "Investable override shape/dtype mismatch")
            require(z["member"][np.asarray(meta["dates"]) >= "2026-01-01"].any(axis=1).all(), "Investable override still has empty 2026 days")
            member_override = z["member"]
        override_path = args.member_override
        metas.append(override_path)
    folder = ("latest_cpu_v2" if override_path is not None else "latest_cpu") if args.cpu_reference_report else "latest"
    out = rounds / "prism_mainmix" / folder / ("PRISM_VQ_" + args.model + "_" + args.key + "_" + args.scale)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "infer.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        files = [ckdir / f"stage2_s{s}.pt" for s in range(5)]
        require(all(p.exists() and (olddir / f"s{s}.json").exists() and (olddir / f"s{s}.parquet").exists() for s, p in enumerate(files)), "All five training checkpoints/predictions must be complete")
        inputs = {str(p): sha(p) for p in metas + files + [Path(__file__), Path(__file__).with_name("prepare_mix.py")] + [olddir / f"s{s}.parquet" for s in range(5)]}
        inputs.update({str(p): sha(p) for p in (args.code_dir / name for name in ("train_r2.py", "train_r4.py", "prism_vq_model.py", "prism_vq_factor.py"))})
        reference = torch.load(files[0], map_location="cpu", weights_only=False)
        norm0 = json.dumps(reference["norm"], sort_keys=True)
        cpu_pack, runtime = None, {}
        if args.cpu_reference_report:
            from main_health import AuditPack
            cpu_pack = AuditPack(args, args.key, reference)
            inputs.update(cpu_pack.source_hashes)
            inputs[str(Path(__file__).with_name("main_health.py"))] = sha(Path(__file__).with_name("main_health.py"))
            runtime = {"device": "cpu", "torch": torch.__version__, "threads": args.threads,
                       "original_pack_stats": cpu_pack.source_stats, "cross_device_mode": "report_only"}
        del reference
        completed = out / "complete.json"
        if completed.exists():
            info = json.loads(completed.read_text())
            require(info["inputs"] == inputs and info.get("runtime", {}) == runtime and all(sha(out / f"s{s}.parquet") == info["outputs"][str(s)] for s in range(5)), "Completed inference provenance changed")
            print("SKIP_VERIFIED", out, flush=True)
            return
        domain, gp, outputs, audits = DOMAINS.get(args.key), None, {}, {}
        device = torch.device(args.device)
        for seed, path in enumerate(files):
            target, marker = out / f"s{seed}.parquet", out / f"s{seed}.json"
            if marker.exists():
                info = json.loads(marker.read_text())
                require(info["inputs"] == inputs and info.get("runtime", {}) == runtime and target.exists() and sha(target) == info["sha256"], "Completed seed provenance changed")
                outputs[str(seed)], audits[str(seed)] = info["sha256"], info["overlap"]
                print("SKIP_VERIFIED_SEED", seed, flush=True)
                continue
            require(not target.exists(), "Unpublished inference output exists; inspect before retry")
            st = torch.load(path, map_location="cpu", weights_only=False)
            require(st["year"] == 2026 and st["seed"] == seed and st["H"] == 5 and st["L"] == 20, "Checkpoint task mismatch")
            require((st.get("train_domain") or None) == domain and not st.get("warm_from") and not st.get("compress"), "Checkpoint domain/cold-start mismatch")
            require(json.dumps(st["norm"], sort_keys=True) == norm0, "Normalization differs across seeds")
            if gp is None:
                gp = LatestPack(pack, bars, st["norm"], domain, R2, device, member_override=member_override)
            R2.T1.seed_all(seed)
            if args.model == "MAIN":
                require(st.get("variant") == "style6", "MAIN prior mismatch")
                model = R2.Stage2Predictor(158, 6, seq_len=20, pred_len=20).to(device)
                predict = R2.predict
            else:
                require(st["mode"] == "e2e" and st["target_h"] == 19 and st["extra_h"] == [4, 9] and not st.get("alpha_neutral"), "MIX head contract mismatch")
                require(st.get("bars_per_day", 0) == gp.bars_per_day, "MIX checkpoint frequency mismatch")
                length = 20 * max(1, gp.bars_per_day)
                model = R4.E2EFactorModel(158, seq_len=length, pred_len=length, beta_from=st["beta_from"],
                                         split_at=st.get("split_at", 0), detach_common=st.get("detach_common", False), n_aux=2,
                                         **st.get("model_opts", {})).to(device)
                predict = R4.predict_e2e
            model.load_state_dict(st["model"], strict=True)
            with torch.no_grad():
                result = predict(model, gp)
            require(result.date.max() == pd.Timestamp("2026-12-02") and not result.duplicated(["date", "symbol"]).any()
                    and np.isfinite(result.pred).all(), "Invalid latest prediction coverage")
            expected_days = pd.DatetimeIndex(gp.dates[(gp.dates >= "2026-01-01") & (gp.dates <= "2026-12-02")])
            actual_days = pd.DatetimeIndex(result.date.unique()).sort_values()
            require(actual_days.equals(expected_days), f"Latest prediction misses trading days: {[str(d.date()) for d in expected_days.difference(actual_days)][:8]}")
            if cpu_pack is not None:
                cpu_pack.set_norm(st["norm"])
                audit = cpu_overlap(cpu_pack, model, olddir / f"s{seed}.parquet", result)
            else:
                audit = check_overlap(olddir / f"s{seed}.parquet", result)
            R2._atomic_parquet(result, target)
            outputs[str(seed)], audits[str(seed)] = sha(target), audit
            R2.T1.atomic_json({"inputs": inputs, "runtime": runtime, "sha256": outputs[str(seed)], "overlap": audit,
                               "member_override": str(override_path) if override_path else None}, marker)
            print("VERIFIED_SEED", args.key, args.model, args.scale, seed,
                  {k: v for k, v in audit.items() if k != "reference_device_report"}, flush=True)
            del model, st, result
        require(all(sha(Path(p)) == h for p, h in inputs.items()), "Inference inputs changed during execution")
        if cpu_pack is not None:
            for path, expected in cpu_pack.source_stats.items():
                stat = Path(path).stat()
                require([stat.st_size, stat.st_mtime_ns] == expected, "Original input changed during CPU replay")
        R2.T1.atomic_json({"model": args.model, "key": args.key, "scale": args.scale, "source_round": source, "runtime": runtime,
                           "end": "2026-12-02", "inputs": inputs, "outputs": outputs, "overlap": audits,
                           "member_override": str(override_path) if override_path else None,
                           "normalization": "exact checkpoint values; no refit", "spec": "4.42"}, completed)
        print("DONE_LATEST", out, flush=True)


if __name__ == "__main__":
    main()
