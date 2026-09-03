from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[7]
ROUND_DIR = ROOT / "factor/panyue/xlstm_factorvae_multifreq/rounds/r3"
RESULTS_DIR = ROUND_DIR / "results"
RUN_SCRIPT = Path(__file__).with_name("run_full_xgb_weak_oos_serving.py")
DATASETS = ("daily", "weekly", "intraday")
YEARS = tuple(range(2018, 2027))
SEEDS = tuple(range(5))
FULL_RUNS = (
    {
        "label": "formal_score",
        "out_root": RESULTS_DIR / "stage2_xgb_formal_full_2018_2026",
        "feature_mode": "score_only",
        "run_name": "xgb2_formal_score",
    },
    {
        "label": "weak_score_variance",
        "out_root": RESULTS_DIR / "stage2_xgb_weak_full_2018_2026",
        "feature_mode": "score_variance_weak",
        "run_name": "xgb2_weak",
    },
    {
        "label": "weak_score_no_variance",
        "out_root": RESULTS_DIR / "stage2_xgb_score_weak_full_2018_2026",
        "feature_mode": "score_weak",
        "run_name": "xgb2_score_weak",
    },
)


def _expected_feature_count(feature_mode: str) -> int:
    if feature_mode == "score_only":
        return len(DATASETS) * len(SEEDS)
    if feature_mode == "score_variance":
        return len(DATASETS) * len(SEEDS) * 2
    if feature_mode == "score_weak":
        return len(DATASETS) * len(SEEDS) * (1 + 64)
    if feature_mode == "score_variance_weak":
        return len(DATASETS) * len(SEEDS) * (2 + 64)
    raise ValueError(f"unknown feature_mode: {feature_mode}")


def _artifacts_match_run(out_root: Path, feature_mode: str) -> tuple[bool, str]:
    expected_feature_count = _expected_feature_count(feature_mode)
    for year in YEARS:
        manifest_path = out_root / "yearly" / str(year) / "manifest.json"
        if not manifest_path.exists():
            return False, f"missing manifest: {manifest_path}"
        try:
            meta = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            return False, f"bad manifest: {manifest_path}: {type(exc).__name__}: {exc}"
        expected_train_years = [int(y) for y in YEARS if y <= year]
        checks = {
            "year": int(year),
            "feature_mode": feature_mode,
            "target_horizon": 10,
            "train_years": expected_train_years,
            "feature_count_xgb1": expected_feature_count,
        }
        for key, expected in checks.items():
            if meta.get(key) != expected:
                return (
                    False,
                    f"stale manifest {manifest_path}: {key} got={meta.get(key)!r} expected={expected!r}",
                )
    return True, ""


def check_complete() -> tuple[bool, list[str], list[str]]:
    missing: list[str] = []
    bad: list[str] = []

    for scope, kinds in (("stage1_oos", ("score", "variance")), ("stage1_serving", ("score", "variance"))):
        for dataset in DATASETS:
            for year in YEARS:
                for seed in SEEDS:
                    for kind in kinds:
                        path = RESULTS_DIR / scope / dataset / str(year) / f"seed_{seed}_{kind}.parquet"
                        if not path.exists():
                            missing.append(str(path))
                            continue
                        try:
                            meta = pq.ParquetFile(path).metadata
                            if meta.num_rows <= 0:
                                bad.append(f"{path}: empty")
                        except Exception as exc:  # noqa: BLE001
                            bad.append(f"{path}: {type(exc).__name__}: {exc}")

    weak_cols = [f"weak_{i:03d}" for i in range(64)]
    for scope in ("stage1_oos_weak", "stage1_serving_weak"):
        for dataset in DATASETS:
            for year in YEARS:
                for seed in SEEDS:
                    path = RESULTS_DIR / scope / dataset / str(year) / f"seed_{seed}_weak.parquet"
                    if not path.exists():
                        missing.append(str(path))
                        continue
                    try:
                        parquet = pq.ParquetFile(path)
                        names = set(parquet.schema_arrow.names)
                        missing_cols = [col for col in ("date", "order_book_id", *weak_cols) if col not in names]
                        if parquet.metadata.num_rows <= 0 or missing_cols:
                            bad.append(f"{path}: rows={parquet.metadata.num_rows} missing_cols={missing_cols[:8]}")
                    except Exception as exc:  # noqa: BLE001
                        bad.append(f"{path}: {type(exc).__name__}: {exc}")

    return not missing and not bad, missing, bad


def summarize_missing(missing: list[str]) -> str:
    by_scope = Counter(Path(item).relative_to(RESULTS_DIR).parts[0] for item in missing)
    by_year = Counter(Path(item).relative_to(RESULTS_DIR).parts[2] for item in missing)
    return f"missing={len(missing)} by_scope={dict(by_scope)} by_year={dict(by_year)}"


def _run_one_full_xgb(run_cfg: dict[str, str | Path]) -> int:
    out_root = Path(run_cfg["out_root"])
    out_root.mkdir(parents=True, exist_ok=True)
    lock = out_root / ".full_xgb_started"
    done = out_root / ".full_xgb_done"
    rc_path = out_root / ".full_xgb_returncode"
    if done.exists():
        matches, reason = _artifacts_match_run(out_root, str(run_cfg["feature_mode"]))
        if matches:
            print(f"full run already done: {done}", flush=True)
            return 0
        print(f"full run done marker is stale; retrying: {reason}", flush=True)
        done.unlink(missing_ok=True)
        lock.unlink(missing_ok=True)
        rc_path.unlink(missing_ok=True)
    if lock.exists():
        if rc_path.exists():
            rc_text = rc_path.read_text(encoding="utf-8").strip()
            try:
                previous_rc = int(rc_text)
            except ValueError:
                previous_rc = -999
            if previous_rc != 0:
                print(f"full run previous attempt failed rc={previous_rc}; retrying: {lock}", flush=True)
                lock.unlink(missing_ok=True)
                rc_path.unlink(missing_ok=True)
            else:
                print(f"full run has rc=0 but missing done marker; leaving for manual audit: {lock}", flush=True)
                return 0
        else:
            print(f"full run already started and not marked done: {lock}", flush=True)
            return 0
    if lock.exists():
        print(f"full run already started and not marked done: {lock}", flush=True)
        return 0
    lock.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "OMP_NUM_THREADS": "3",
            "OPENBLAS_NUM_THREADS": "3",
            "MKL_NUM_THREADS": "3",
            "NUMEXPR_NUM_THREADS": "3",
        }
    )
    cmd = [
        str(ROOT / ".venv/bin/python3"),
        str(RUN_SCRIPT),
        "--years",
        "2018-2026",
        "--output-root",
        str(out_root),
        "--feature-mode",
        str(run_cfg["feature_mode"]),
        "--run-name",
        str(run_cfg["run_name"]),
        "--xgb-only",
        "--train-history-years",
        "99",
        "--target-horizon",
        "10",
        "--backtest-workers",
        "3",
        "--n-jobs",
        "3",
        "--predict-batch-rows",
        "100000",
        "--verbose-eval",
        "50",
    ]
    print(f"starting full xgb {run_cfg['label']}:", " ".join(cmd), flush=True)
    rc = subprocess.run(cmd, cwd=ROOT, env=env, check=False).returncode
    rc_path.write_text(str(rc), encoding="utf-8")
    if rc == 0:
        done.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    return rc


def run_full_xgb() -> int:
    for run_cfg in FULL_RUNS:
        rc = _run_one_full_xgb(run_cfg)
        if rc != 0:
            return rc
    return 0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--interval-seconds", type=int, default=600)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()

    while True:
        ok, missing, bad = check_complete()
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        if ok:
            print(f"[{now}] complete; launching full xgb", flush=True)
            raise SystemExit(run_full_xgb())
        print(f"[{now}] incomplete; {summarize_missing(missing)} bad={len(bad)}", flush=True)
        if bad:
            print("bad_sample=" + repr(bad[:5]), flush=True)
        if args.once:
            raise SystemExit(1)
        time.sleep(max(60, int(args.interval_seconds)))


if __name__ == "__main__":
    main()
