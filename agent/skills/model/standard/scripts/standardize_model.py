#!/usr/bin/env python3
"""standardize_model.py — 把 research model 标准化入库 (类比 factor standardize).

5 步原子事务 (10 步精简版, 中期补 classify/cache 第三层):
    Step 1: _check_preconditions  — research model 完整性
    Step 2: _copy_code             — 复制 model.py → model/standard/{cat}/{name}/v{N}/
    Step 3: _gen_manifest          — 写 MANIFEST.json
    Step 4: _build_catalog         — 调 ModelRegistry.rebuild_catalog
    Step 5: _verify                — 调 verify_model_standard.py 契约检查

用法:
    .venv/bin/python3 agent/skills/model/standard/scripts/standardize_model.py \\
        --model-path model/research/<user>/<name>/exploration/model.py \\
        --version v1 \\
        --round-dir model/research/<user>/<name>/rounds/r3 \\
        [--audited-by panyue] [--force]

退出码: 0 PASS / 1 precondition FAIL / 2 copy FAIL / 3 manifest FAIL / 4 catalog FAIL / 5 verify FAIL
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.model import load_model_class, validate_model  # noqa: E402
from quant_core.model.registry import ModelRegistry  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model-path", required=True, help="research model.py 路径")
    p.add_argument("--version", required=True, help="入库版本号 (e.g. v1)")
    p.add_argument("--round-dir", required=True, help="对应 rounds/r{N}/ — 取 EVAL_REPORT + ALIGN_REPORT")
    p.add_argument("--audited-by", default=None, help="审核人 (默认与 author 一致)")
    p.add_argument("--force", action="store_true", help="覆盖已存在的 standard 版本")
    p.add_argument("--skip-verify-cp4", action="store_true",
                   help="跳过 verify Check 4 (FactorRegistry 解析) — sandbox 友好 / source factor 暂未入 standard")
    args = p.parse_args()

    model_path = Path(args.model_path)
    round_dir = Path(args.round_dir)

    # Step 1
    print("=== Step 1/5: _check_preconditions ===")
    cls, errs = _check_preconditions(model_path, round_dir)
    if errs:
        print(f"[FAIL] precondition ({len(errs)} 项):", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print(f"[PASS] model_code={cls.model_code}, category={cls.category}")

    target_dir = ROOT / "model" / "standard" / cls.category / cls.model_code.lower() / args.version

    if target_dir.exists() and not args.force:
        print(f"[FAIL] {target_dir} 已存在, 用 --force 覆盖", file=sys.stderr)
        return 1

    # Step 2
    print(f"=== Step 2/5: _copy_code → {target_dir} ===")
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy(model_path, target_dir / "model.py")
        spec_src = model_path.parent.parent / "SPEC.md"
        if spec_src.exists():
            shutil.copy(spec_src, target_dir / "SPEC.md")
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] copy: {e}", file=sys.stderr)
        return 2
    print(f"[PASS] model.py + SPEC.md copied")

    # Step 3
    print("=== Step 3/5: _gen_manifest ===")
    try:
        manifest = _gen_manifest(cls, args, round_dir)
        (target_dir / "MANIFEST.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] manifest: {e}", file=sys.stderr)
        return 3
    print(f"[PASS] MANIFEST.json — source_factors={manifest['source_factors']}, peer_delta_ic_top3={manifest['metrics'].get('peer_delta_ic_top3')}")

    # Step 4
    print("=== Step 4/5: _build_catalog (ModelRegistry.rebuild_catalog) ===")
    try:
        catalog_path = ModelRegistry().rebuild_catalog()
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] rebuild_catalog: {e}", file=sys.stderr)
        return 4
    print(f"[PASS] {catalog_path}")

    # Step 5
    print("=== Step 5/5: _verify (verify_model_standard.py) ===")
    import subprocess  # noqa: S404
    verify_script = ROOT / "agent/skills/model/standard/scripts/verify_model_standard.py"
    verify_cmd = [sys.executable, str(verify_script), str(target_dir)]
    if args.skip_verify_cp4:
        verify_cmd.append("--skip-cp4")
    r = subprocess.run(verify_cmd, capture_output=True, text=True)
    print(r.stdout, end="")
    if r.returncode != 0:
        print(f"[FAIL] verify failed:\n{r.stderr}", file=sys.stderr)
        return 5
    print(f"\n[OK] model 标准化入库完成 — {target_dir}")
    return 0


def _check_preconditions(model_path: Path, round_dir: Path) -> tuple[object, list[str]]:
    errs: list[str] = []
    if not model_path.exists():
        return None, [f"model.py 不存在: {model_path}"]
    spec = model_path.parent.parent / "SPEC.md"
    if not spec.exists():
        errs.append(f"SPEC.md 不存在: {spec}")
    if not round_dir.exists():
        errs.append(f"round_dir 不存在: {round_dir}")
    eval_rep = round_dir / "EVAL_REPORT.md"
    if not eval_rep.exists():
        errs.append(f"缺 EVAL_REPORT.md (跑 /auto-model:evaluate 先): {eval_rep}")
    metrics = round_dir / "results" / "eval_metrics.json"
    if not metrics.exists():
        errs.append(f"缺 eval_metrics.json: {metrics}")
    try:
        cls = load_model_class(model_path)
    except Exception as e:  # noqa: BLE001
        return None, errs + [f"load_model_class: {e}"]
    ok, validate_errs = validate_model(cls)
    if not ok:
        errs.extend([f"validate_model: {e}" for e in validate_errs])
    return cls, errs


def _gen_manifest(cls, args, round_dir: Path) -> dict:
    metrics: dict = {}
    metrics_path = round_dir / "results" / "eval_metrics.json"
    if metrics_path.exists():
        try:
            metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            metrics = {}
    align_pass = (round_dir / "ALIGN_REPORT.md").exists()
    return {
        "model_code": cls.model_code,
        "model_name": cls.model_name,
        "author": cls.author,
        "version": args.version,
        "category": cls.category,
        "market": cls.market,
        "frequency": cls.frequency,
        "description": cls.description,
        "origin": cls.origin,
        "scorer_hint": cls.scorer_hint,
        "theme": cls.theme,
        "sub_logic": cls.sub_logic,
        "variable_classes": list(cls.variable_classes),
        "factor_structure": cls.factor_structure,
        "source_factors": [dep.factor_code for dep in cls.factor_dependencies],
        "source_factor_versions": [
            {"factor_code": dep.factor_code, "version": dep.factor_version}
            for dep in cls.factor_dependencies
        ],
        "metrics": {
            "peer_delta_ic_top3": metrics.get("peer_delta_ic_top3", {}),
            "ic_mean": metrics.get("ic_mean", {}),
            "ir": metrics.get("ir", {}),
        },
        "audited_by": args.audited_by or cls.author,
        "align_pass": align_pass,
        "round_dir": str(round_dir),
    }


if __name__ == "__main__":
    sys.exit(main())
