#!/usr/bin/env python3
"""Smoke: state panel 路径 vs 原 PIT 路径逐 cell 等价性验证.

用法 (两次计算 + 一次比对):
    .venv/bin/python3 ...smoke_state_panels.py run --factor-py exploration/factor_r4ref.py --out /tmp/r4_smoke/ref
    .venv/bin/python3 ...smoke_state_panels.py run --factor-py exploration/factor.py --out /tmp/r4_smoke/new
    .venv/bin/python3 ...smoke_state_panels.py compare --ref /tmp/r4_smoke/ref --new /tmp/r4_smoke/new
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[4]
assert (PROJECT_ROOT / ".data" / "matrix").is_dir()
sys.path.insert(0, str(PROJECT_ROOT))

TARGETS = [
    "EV_SLHTZB", "REC_TO_PAY_SLHTZB", "EBEV_SLHTZB", "EBITEV_SLHTZB",
    "PEPS_SLHTZB", "PEQUITY_SLHTZB", "PNP_CAG_2Y_SLHTZB",
    "PNP_REVISION_1M_SLHTZB", "PNP_REVISION_1W_SLHTZB", "PNP_REVISION_1Y_SLHTZB",
    "PNP_REVISION_3M_SLHTZB", "PNP_REVISION_6M_SLHTZB", "PNP_SLHTZB", "PROE_SLHTZB",
    "PSALEG_YOY_SLHTZB", "PSALE_SLHTZB", "PBP_SLHTZB", "PEGP_2Y_SLHTZB",
    "PEP_SLHTZB", "PSP_SLHTZB",
    "PEGP_1Y_SLHTZB", "PEGP2_1Y_SLHTZB", "PEGP2_2Y_SLHTZB",
    "PEGP3_1Y_SLHTZB", "PEGP3_2Y_SLHTZB",
    "PNPG_YOY_SLHTZB", "PNPG_YOY_NEXT_SLHTZB", "PEP_ROLL_ZSCORE_SLHTZB",
]

# W2 跨 5 月 1 日 consensus base year 切换
WINDOWS = [
    ("w1", "2012-06-04", "2012-06-15"),
    ("w2", "2019-04-24", "2019-05-13"),
    ("w3", "2024-10-28", "2024-11-08"),
]


def _select_targets(args) -> list[str]:
    if getattr(args, "targets", None):
        return [t.strip() for t in args.targets.split(",") if t.strip()]
    return TARGETS


def _load_classes(factor_py: Path, targets: list[str]):
    spec = importlib.util.spec_from_file_location("whf_smoke_mod", factor_py)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    from quant_core.factor import BaseFactor
    by_code = {}
    for c in vars(mod).values():
        if isinstance(c, type) and issubclass(c, BaseFactor) and c is not BaseFactor:
            code = getattr(c, "factor_code", None)
            if code:
                by_code[code] = c
    missing = [t for t in targets if t not in by_code]
    assert not missing, f"targets missing in {factor_py}: {missing}"
    return [by_code[t] for t in targets]


def cmd_run(args) -> None:
    from quant_core.factor import FactorRunner

    classes = _load_classes(Path(args.factor_py), _select_targets(args))
    runner = FactorRunner(
        user="panyue",
        factor_name="legacy_whf_smoke",
        close_field="ricequant_cn_eq_stock_quote_1d_close",
        adj_factor_field="ricequant_cn_eq_stock_quote_1d_adj_factor",
    )
    out_root = Path(args.out)
    for tag, start, end in WINDOWS:
        score_dir = out_root / tag / "factors"
        score_dir.mkdir(parents=True, exist_ok=True)
        print(f"[{tag}] {start}..{end} running {len(classes)} factors", flush=True)
        runner.run_many(
            factors=classes,
            score_dir=score_dir,
            stage="research",
            start=start,
            end=end,
            universe="all_market",
            keep_results=False,
        )
        print(f"[{tag}] done", flush=True)


def cmd_compare(args) -> None:
    ref_root, new_root = Path(args.ref), Path(args.new)
    targets = _select_targets(args)
    n_pass = n_fail = 0
    for tag, start, end in WINDOWS:
        for code in targets:
            rp = ref_root / tag / "factors" / code / "score.parquet"
            np_ = new_root / tag / "factors" / code / "score.parquet"
            if not rp.exists() or not np_.exists():
                print(f"FAIL {tag} {code}: missing parquet ref={rp.exists()} new={np_.exists()}")
                n_fail += 1
                continue
            a = pd.read_parquet(rp)
            b = pd.read_parquet(np_)
            if not a.index.equals(b.index):
                print(f"FAIL {tag} {code}: index mismatch {a.shape} vs {b.shape}")
                n_fail += 1
                continue
            cols = a.columns.union(b.columns)
            a = a.reindex(columns=cols)
            b = b.reindex(columns=cols)
            av, bv = a.to_numpy(dtype="float64"), b.to_numpy(dtype="float64")
            nan_mismatch = int((np.isnan(av) != np.isnan(bv)).sum())
            both = ~np.isnan(av) & ~np.isnan(bv)
            if both.any():
                diff = np.abs(av[both] - bv[both])
                denom = np.maximum(np.abs(av[both]), 1.0)
                max_rel = float((diff / denom).max())
                n_diff = int((diff / denom > 1e-9).sum())
            else:
                max_rel, n_diff = 0.0, 0
            if nan_mismatch == 0 and n_diff == 0:
                n_pass += 1
            else:
                n_fail += 1
                print(f"FAIL {tag} {code}: nan_mismatch={nan_mismatch} "
                      f"value_diff_cells={n_diff} max_rel={max_rel:.3e}")
    print(f"\n=== smoke compare: PASS {n_pass} / FAIL {n_fail} "
          f"({len(targets)} factors x {len(WINDOWS)} windows) ===")
    sys.exit(1 if n_fail else 0)


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_run = sub.add_parser("run")
    p_run.add_argument("--factor-py", required=True)
    p_run.add_argument("--out", required=True)
    p_run.add_argument("--targets", default="", help="逗号分隔 factor_code 子集; 空=全部")
    p_run.set_defaults(func=cmd_run)
    p_cmp = sub.add_parser("compare")
    p_cmp.add_argument("--ref", required=True)
    p_cmp.add_argument("--new", required=True)
    p_cmp.add_argument("--targets", default="", help="逗号分隔 factor_code 子集; 空=全部")
    p_cmp.set_defaults(func=cmd_compare)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
