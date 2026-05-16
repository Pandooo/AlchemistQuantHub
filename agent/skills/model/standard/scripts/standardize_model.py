#!/usr/bin/env python3
"""standardize_model.py — model 标准化入库 (8 步原子事务, 类比 factor standardize 10 步).

8 步:
  Step 1: _check_preconditions      research model 完整性 + validate_model PASS
  Step 2: _copy_code                model.py + SPEC.md → model/standard/{cat}/{name}/v{N}/
  Step 3: _emit_tags                tags.yaml (走 quant_core.model.emit_tags_yaml)
  Step 4: _gen_manifest             MANIFEST.json + lineage_track (resolve_source_versions 锁定 standard 版本)
  Step 5: _cache_init               cache 第三层 (quant_core.model.ModelStandardPipeline)
  Step 6: _build_catalog            ModelRegistry.rebuild_catalog → model/catalog.yaml
  Step 7: _verify                   verify_model_standard.py 9 项 (--strict-extended)
  Step 8: _emit_report              STANDARDIZE_REPORT.md + 路由建议

用法:
    .venv/bin/python3 agent/skills/model/standard/scripts/standardize_model.py \\
        --model-path model/research/<user>/<name>/exploration/model.py \\
        --version v1 \\
        --round-dir model/research/<user>/<name>/rounds/r{N} \\
        [--audited-by panyue] [--force] [--skip-cache-init] [--skip-verify-cp4]

退出码: 0 PASS / 1-8 对应 step N 失败
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.model import (  # noqa: E402
    load_model_class, validate_model,
    emit_tags_yaml, resolve_source_versions, ModelStandardPipeline,
)
from quant_core.model.registry import ModelRegistry  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model-path", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--round-dir", required=True)
    p.add_argument("--audited-by", default=None)
    p.add_argument("--force", action="store_true")
    p.add_argument("--skip-cache-init", action="store_true",
                   help="跳过 Step 5 cache_init (sandbox / 无 pandas 时)")
    p.add_argument("--skip-verify-cp4", action="store_true")
    p.add_argument("--cache-start", default=None, help="cache_init 跑 ModelRunner 起始日 (默认 SPEC 训练窗起)")
    p.add_argument("--cache-end", default=None, help="cache_init 跑 ModelRunner 结束日 (默认 SPEC 评估窗止)")
    args = p.parse_args()

    model_path = Path(args.model_path)
    round_dir = Path(args.round_dir)

    print("=== Step 1/8: _check_preconditions ===")
    cls, errs = _check_preconditions(model_path, round_dir)
    if errs:
        print(f"[FAIL] {len(errs)} 项:", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print(f"[PASS] model_code={cls.model_code}")

    target_dir = ROOT / "model" / "standard" / cls.category / cls.model_code.lower() / args.version
    if target_dir.exists() and not args.force:
        print(f"[FAIL] {target_dir} 已存在 — --force 覆盖", file=sys.stderr)
        return 1

    print(f"=== Step 2/8: _copy_code → {target_dir} ===")
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy(model_path, target_dir / "model.py")
        spec_src = model_path.parent.parent / "SPEC.md"
        if spec_src.exists():
            shutil.copy(spec_src, target_dir / "SPEC.md")
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] {e}", file=sys.stderr)
        return 2
    print(f"[PASS]")

    print("=== Step 3/8: _emit_tags (tags.yaml) ===")
    try:
        tags_path = emit_tags_yaml(cls, target_dir)
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] {e}", file=sys.stderr)
        return 3
    print(f"[PASS] {tags_path}")

    print("=== Step 4/8: _gen_manifest + lineage_track ===")
    try:
        lineage = resolve_source_versions(cls)
        manifest = _gen_manifest(cls, args, round_dir, lineage)
        (target_dir / "MANIFEST.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] {e}", file=sys.stderr)
        return 4
    print(f"[PASS] source_factors={manifest['source_factors']} (lineage resolved={sum(1 for r in lineage if r.get('registry_available'))})")

    print("=== Step 5/8: _cache_init (ModelStandardPipeline) ===")
    if args.skip_cache_init:
        print("[SKIP] --skip-cache-init")
    else:
        try:
            cache_meta = _cache_init(cls, args, round_dir)
            (target_dir / "cache_meta.json").write_text(
                json.dumps(cache_meta, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception as e:  # noqa: BLE001
            print(f"[FAIL] {e}", file=sys.stderr)
            return 5
        evaluator = cache_meta.get("evaluator")
        print(f"[PASS] cache_dir={cache_meta.get('cache_dir')}, evaluator={evaluator}")

    print("=== Step 6/8: _build_catalog (ModelRegistry.rebuild_catalog) ===")
    try:
        catalog_path = ModelRegistry().rebuild_catalog()
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] {e}", file=sys.stderr)
        return 6
    print(f"[PASS] {catalog_path}")

    print("=== Step 7/8: _verify (9 项 contract) ===")
    verify_script = ROOT / "agent/skills/model/standard/scripts/verify_model_standard.py"
    verify_cmd = [
        sys.executable, str(verify_script), str(target_dir), "--strict-extended",
    ]
    if args.skip_verify_cp4:
        verify_cmd.append("--skip-cp4")
    if args.skip_cache_init:
        verify_cmd.append("--skip-cache-check")
    r = subprocess.run(verify_cmd, capture_output=True, text=True)
    print(r.stdout, end="")
    if r.returncode != 0:
        print(f"[FAIL] verify exit={r.returncode}:\n{r.stderr}", file=sys.stderr)
        return 7
    print(f"[PASS]")

    print("=== Step 8/8: _emit_report ===")
    report_path = _emit_report(cls, args, target_dir, manifest)
    print(f"[PASS] {report_path}")
    print(f"\n[OK] model 入 standard 完成 — {target_dir}")
    return 0


def _check_preconditions(model_path: Path, round_dir: Path):
    errs: list[str] = []
    if not model_path.exists():
        return None, [f"model.py 不存在: {model_path}"]
    spec = model_path.parent.parent / "SPEC.md"
    if not spec.exists():
        errs.append(f"SPEC.md 不存在: {spec}")
    if not round_dir.exists():
        errs.append(f"round_dir 不存在: {round_dir}")
    if not (round_dir / "EVAL_REPORT.md").exists():
        errs.append(f"缺 EVAL_REPORT.md — 先跑 /auto-model:evaluate")
    align_report = round_dir / "ALIGN_REPORT.md"
    if not align_report.exists():
        errs.append(f"缺 ALIGN_REPORT.md — 先跑 /auto-model:align (model 入库 hard gate)")
    if not (round_dir / "results" / "eval_metrics.json").exists():
        errs.append(f"缺 eval_metrics.json")
    try:
        cls = load_model_class(model_path)
    except Exception as e:  # noqa: BLE001
        return None, errs + [f"load_model_class: {e}"]
    ok, validate_errs = validate_model(cls)
    if not ok:
        errs.extend([f"validate_model: {e}" for e in validate_errs])
    return cls, errs


def _gen_manifest(cls, args, round_dir: Path, lineage: list[dict]) -> dict:
    metrics: dict = {}
    metrics_path = round_dir / "results" / "eval_metrics.json"
    if metrics_path.exists():
        try:
            metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            metrics = {}
    align_pass = False
    align_path = round_dir / "ALIGN_REPORT.md"
    if align_path.exists():
        try:
            align_pass = "**PASS**" in align_path.read_text(encoding="utf-8")
        except Exception:  # noqa: BLE001
            align_pass = False
    return {
        "model_code": cls.model_code, "model_name": cls.model_name,
        "author": cls.author, "version": args.version,
        "category": cls.category, "market": cls.market, "frequency": cls.frequency,
        "description": cls.description,
        "origin": cls.origin, "scorer_hint": cls.scorer_hint,
        "theme": cls.theme, "sub_logic": cls.sub_logic,
        "variable_classes": list(cls.variable_classes),
        "factor_structure": cls.factor_structure,
        "source_factors": [dep.factor_code for dep in cls.factor_dependencies],
        "source_factor_versions": lineage,
        "metrics": {
            "peer_delta_ic_top3": metrics.get("peer_delta_ic_top3", {}),
            "ic_mean": metrics.get("ic_mean", {}),
            "ir": metrics.get("ir", {}),
        },
        "audited_by": args.audited_by or cls.author,
        "align_pass": align_pass,
        "round_dir": str(round_dir),
    }


def _cache_init(cls, args, round_dir: Path) -> dict:
    # 默认窗口: cache_start..cache_end, 或从 EVAL_REPORT 解析
    start = args.cache_start
    end = args.cache_end
    if not (start and end):
        eval_md = round_dir / "EVAL_REPORT.md"
        if eval_md.exists():
            import re
            m = re.search(
                r"评估窗.*?[：:`]?\s*`?(\d{4}-\d{2}-\d{2})`?\s*[~～-]+\s*`?(\d{4}-\d{2}-\d{2})`?",
                eval_md.read_text(encoding="utf-8"),
            )
            if m:
                start = start or m.group(1)
                end = end or m.group(2)
    if not (start and end):
        raise ValueError("cache_init 缺 start/end (用 --cache-start/--cache-end 或在 EVAL_REPORT 含评估窗)")

    pipeline = ModelStandardPipeline(
        model_class=cls, start=start, end=end,
        horizons=(1, 5, 21),
    )
    return pipeline.init_model()


def _emit_report(cls, args, target_dir: Path, manifest: dict) -> Path:
    md = ROOT / "model" / "standard" / cls.category / cls.model_code.lower() / args.version / "STANDARDIZE_REPORT.md"
    pdic = manifest["metrics"].get("peer_delta_ic_top3", {})
    lines = [
        f"# STANDARDIZE_REPORT — {cls.model_code} v{args.version}", "",
        f"- model_name: {cls.model_name}",
        f"- author: {cls.author}",
        f"- category: {cls.category} | theme: {cls.theme}",
        f"- scorer_hint: {cls.scorer_hint} | origin: {cls.origin}",
        f"- source_factors ({len(manifest['source_factors'])}): {manifest['source_factors']}",
        f"- align_pass: {manifest['align_pass']}",
        "",
        "## 关键指标 (peer_delta_ic_top3)", "",
        "| h | value |",
        "|---|---|",
    ]
    for h, v in (pdic or {}).items():
        lines.append(f"| {h} | {v} |")
    lines += [
        "",
        "## 产物清单", "",
        f"- `{target_dir.relative_to(ROOT)}/model.py`",
        f"- `{target_dir.relative_to(ROOT)}/SPEC.md`",
        f"- `{target_dir.relative_to(ROOT)}/MANIFEST.json`",
        f"- `{target_dir.relative_to(ROOT)}/tags.yaml`",
        f"- `{target_dir.relative_to(ROOT)}/cache_meta.json` (若 cache_init 跑成功)",
        f"- `.data/cache/model/{cls.theme}/{cls.model_code.lower()}/score.parquet` (若 cache_init)",
        f"- `model/catalog.yaml` (派生索引)",
        "",
        "## 下一步", "",
        f"- 引用方式: `ModelRegistry().load('{cls.model_code}')` 或 strategy 内 `model.score` cache 直读",
    ]
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md


if __name__ == "__main__":
    sys.exit(main())
