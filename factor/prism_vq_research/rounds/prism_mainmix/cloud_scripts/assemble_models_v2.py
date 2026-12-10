import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from prepare_mix import DOMAINS, atomic_json


MAIN_SOURCE = {"csi500": "r3_csi500", "chinext": "r3_chinext", "consumer": "r3_consumer", "allA": "r3_cold"}
SP = Path("preds/h05_l20/style6")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def ranked_mean(series):
    require(len(series) in (3, 5), "Expected three scales or five seeds")
    index = series[0].index
    require(index.is_unique and all(s.index.equals(index) and np.isfinite(s.to_numpy()).all() for s in series), "Component coverage mismatch/nonfinite score")
    return pd.concat([s.groupby(level="date").rank(pct=True) for s in series], axis=1).mean(axis=1).rename("pred")


def source_dir(rounds, key, model, scale, year, cpu_main=False):
    if key == "csi300":
        if (model, scale, year) == ("MIX", "w5", 2026):
            return rounds / "prism_mainmix/latest/PRISM_VQ_MIX_csi300_w5", True
        name = "r2_y" if model == "MAIN" and year == 2026 else "r2" if model == "MAIN" else {
            "d": "r5_n_fd2_h20eq_x" if year == 2026 else "r5_n_fd2_h20eq",
            "m30": "r7_m30_x" if year == 2026 else "r7_m30",
            "w5": "r8_w5x" if year == 2026 else "r8_w5"}[scale]
        return rounds / name / SP / f"Y{year}", False
    if key == "tech":
        name = ("r3_tech_y2" if year == 2026 else "r3_tech") if model == "MAIN" else f"tmt_{scale}_r" if year == 2026 else {"d": "tmt_d", "m30": "tmt_m30", "w5": "tmt_w5"}[scale]   # 2026: 科技域成员修复后的只推断轮次 (SPEC.4.42)
        return rounds / name / SP / f"Y{year}", False
    if year == 2026:
        folder = "latest_cpu_v2" if model == "MAIN" and cpu_main else "latest"
        return rounds / "prism_mainmix" / folder / f"PRISM_VQ_{model}_{key}_{scale}", True
    name = MAIN_SOURCE.get(key, "PRISM_VQ_MAIN_" + key) if model == "MAIN" else f"PRISM_VQ_MIX_{key}_{scale}"
    return rounds / name / SP / f"Y{year}", False


def ensemble_year(rounds, key, model, scale, year, calendar, provenance, cpu_main=False):
    folder, latest = source_dir(rounds, key, model, scale, year, cpu_main)
    marker = folder / "complete.json"
    if latest:
        require(marker.exists(), f"Inference not verified: {folder}")
        info = json.loads(marker.read_text())
        members = [info.get("member_override")] + [p for p in info["inputs"] if p.endswith("csi300_member_ext.npz")]
        require(info["end"] == "2026-12-02" and any(members), "Inference cutoff or membership override differs")
        if cpu_main and model == "MAIN":
            require(info["runtime"]["device"] == "cpu" and all(v.get("same_backend_parity_pass") for v in info["overlap"].values()), "CPU extension replay not verified")
        provenance[str(marker)] = sha(marker)
    series = []
    for seed in range(5):
        path = folder / f"s{seed}.parquet"
        require(path.exists() and (folder / f"s{seed}.json").exists(), f"Incomplete seed: {path}")
        if not latest:
            checkpoint = folder.parents[3] / "checkpoints/h05_l20/style6" / f"Y{year}" / f"stage2_s{seed}.pt"
            require(checkpoint.exists(), f"Missing trained checkpoint: {checkpoint}")
            if model == "MAIN":
                require(checkpoint.with_name("stage1_s42.pt").exists(), f"Missing MAIN stage1: {checkpoint.parent}")
        digest = sha(path)
        if latest:
            require(digest == info["outputs"][str(seed)], f"Prediction changed: {path}")
        frame = pd.read_parquet(path, columns=["date", "symbol", "pred"])
        frame["date"] = pd.to_datetime(frame.date)
        require(not frame.duplicated(["date", "symbol"]).any(), f"Duplicate prediction: {path}")
        require(pd.DatetimeIndex(frame.date.unique()).sort_values().equals(calendar), f"Calendar mismatch: {path}; actual {frame.date.min()}..{frame.date.max()}")
        series.append(frame.set_index(["date", "symbol"]).pred.sort_index())
        provenance[str(path)] = digest
    return ranked_mean(series)


def write_score(path, score, inputs, details):
    marker = path.with_suffix(".json")
    if marker.exists():
        previous = json.loads(marker.read_text())
        require(previous["inputs"] == inputs and sha(path) == previous["sha256"], f"Published result changed: {path}")
        print("SKIP_VERIFIED", path.name, flush=True)
        return
    require(not path.exists(), f"Unpublished output exists: {path}")
    tmp = path.with_suffix(".tmp.parquet")
    score.reset_index().to_parquet(tmp, index=False)
    os.replace(tmp, path)
    counts = score.groupby(level="date").size()
    atomic_json(marker, {"inputs": inputs, "sha256": sha(path), "rows": len(score), "days": len(counts),
                         "start": str(counts.index.min().date()), "end": str(counts.index.max().date()),
                         "min_stocks": int(counts.min()), "max_stocks": int(counts.max()), "spec": "4.42", **details})
    print("PUBLISHED", path.name, len(score), counts.index.max(), flush=True)


def filter_domain(score, domains, name):
    rows = domains[domains.domain == name]
    me = pd.crosstab(pd.to_datetime(rows.date), rows.symbol).gt(0)
    days = pd.DatetimeIndex(score.index.get_level_values("date"))
    pos = me.index.searchsorted(days, side="right") - 1
    col = me.columns.get_indexer(score.index.get_level_values("symbol"))
    keep = (pos >= 0) & (col >= 0)
    indices = np.flatnonzero(keep)
    keep[indices] = me.to_numpy()[pos[indices], col[indices]]
    return score[keep]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--keys", nargs="+", choices=(*DOMAINS, "csi300", "tech"), default=[*DOMAINS, "csi300", "tech"])
    parser.add_argument("--models", nargs="+", choices=("MAIN", "MIX"), default=["MAIN", "MIX"])
    parser.add_argument("--cpu-main", action="store_true")
    args = parser.parse_args()
    require(not args.cpu_main or args.models == ["MAIN"], "CPU assembly is MAIN-only")
    rounds = args.project / "rounds"
    work = rounds / "prism_mainmix"
    out = work / ("scores_cpu" if args.cpu_main else "scores")
    out.mkdir(parents=True, exist_ok=True)
    meta = json.loads((rounds / "prism_px_allA_ext/cache/pack/meta.json").read_text())
    calendar = pd.to_datetime(meta["dates"])
    calendar = calendar[(calendar >= "2016-01-01") & (calendar <= "2026-12-02")]
    require(calendar[-1] == pd.Timestamp("2026-12-02"), "Incomplete final calendar")
    with (work / "assemble.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for key in args.keys:
            for model in args.models:
                inputs, years = {str(Path(__file__)): sha(Path(__file__))}, []
                for year in range(2016, 2027):
                    dates = calendar[calendar.year == year]
                    scales = ("d",) if model == "MAIN" else ("d", "m30", "w5")
                    kwargs = {"cpu_main": True} if args.cpu_main else {}
                    parts = [ensemble_year(rounds, key, model, scale, year, dates, inputs, **kwargs) for scale in scales]
                    years.append(parts[0] if model == "MAIN" else ranked_mean(parts))
                score = pd.concat(years).sort_index()
                require(score.index.is_unique and np.isfinite(score.to_numpy()).all(), "Invalid combined score")
                write_score(out / f"PRISM_VQ_{model}_{key}.parquet", score, inputs,
                            {"model": "PRISM_VQ_" + model, "domain": key, "years": list(range(2016, 2027)), "seeds": list(range(5))})
                if key == "allA":
                    source = rounds / "r3/inputs/domains_month_end.parquet"
                    domains = pd.read_parquet(source)
                    for name, suffix in (("中证1000", "csi1000"), ("中证2000", "csi2000")):
                        subset = filter_domain(score, domains, name)
                        require(pd.DatetimeIndex(subset.index.get_level_values("date").unique()).equals(calendar), f"Small-cap calendar mismatch: {name}")
                        write_score(out / f"PRISM_VQ_{model}_{suffix}.parquet", subset, {**inputs, str(source): sha(source)},
                                    {"model": "PRISM_VQ_" + model, "domain": suffix, "inferred_on": "allA", "reranked_after_filter": False})


if __name__ == "__main__":
    main()
