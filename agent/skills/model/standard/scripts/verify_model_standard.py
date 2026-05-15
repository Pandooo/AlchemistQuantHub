#!/usr/bin/env python3
"""verify_model_standard.py — model/standard/.../v{N}/ 契约检查 (类比 factor verify_standard).

4 项 (最小版, 后续扩展到 9 项与 factor 看齐):
  1. 2 必需文件 (model.py + MANIFEST.json)
  2. P11 — model.py 通过 quant_core.model 加载 (import 不外漏)
  3. MANIFEST schema (含 model_code / version / source_factors / metrics / audited_by)
  4. factor_dependencies 在 FactorRegistry standard 中全命中 (不允许依赖 research factor)

后续 (中期路线图) 待补:
  5. cache 第三层产物 (ModelStandardPipeline)
  6. catalog.yaml 编目
  7. peer_delta_ic_top3 全 horizon > 0 (sanity)
  8. align_pass = True
  9. SPEC.md cache 路径一致性

用法:
    .venv/bin/python3 agent/skills/model/standard/scripts/verify_model_standard.py \\
        model/standard/<category>/<name>/v{N}/

退出码: 0 全 PASS / 1-4 第 N 项 FAIL
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

REQUIRED_FILES = ("model.py", "MANIFEST.json")
MANIFEST_REQUIRED_KEYS = (
    "model_code", "version", "source_factors", "metrics", "audited_by",
    "category", "scorer_hint",
)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("target_dir", help="model/standard/<cat>/<name>/v{N}/")
    p.add_argument("--skip-cp4", action="store_true",
                   help="跳过 P4 (FactorRegistry 解析) — sandbox 友好")
    args = p.parse_args()

    target = Path(args.target_dir)
    if not target.exists():
        print(f"[FAIL] 目标目录不存在: {target}", file=sys.stderr)
        return 1

    # ── 1 ──
    print("=== Check 1/4: 2 必需文件 ===")
    missing = [f for f in REQUIRED_FILES if not (target / f).exists()]
    if missing:
        print(f"[FAIL] 缺文件: {missing}", file=sys.stderr)
        return 1
    print("[PASS] model.py + MANIFEST.json")

    # ── 2 ──
    print("=== Check 2/4: P11 — model.py 通过 quant_core.model 加载 ===")
    from quant_core.model import load_model_class, validate_model
    try:
        cls = load_model_class(target / "model.py")
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] load_model_class: {e}", file=sys.stderr)
        return 2
    ok, errs = validate_model(cls)
    if not ok:
        print(f"[FAIL] validate_model ({len(errs)} 项):", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 2
    print(f"[PASS] {cls.model_code} v{cls.version} validate OK")

    # ── 3 ──
    print("=== Check 3/4: MANIFEST schema ===")
    try:
        manifest = json.loads((target / "MANIFEST.json").read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] MANIFEST.json 解析: {e}", file=sys.stderr)
        return 3
    missing_keys = [k for k in MANIFEST_REQUIRED_KEYS if k not in manifest]
    if missing_keys:
        print(f"[FAIL] MANIFEST 缺字段: {missing_keys}", file=sys.stderr)
        return 3
    if not manifest.get("source_factors"):
        print(f"[FAIL] MANIFEST.source_factors 为空", file=sys.stderr)
        return 3
    print(f"[PASS] {len(MANIFEST_REQUIRED_KEYS)} 字段齐全, source_factors={manifest['source_factors']}")

    # ── 4 ──
    print("=== Check 4/4: factor_dependencies standard 命中 ===")
    if args.skip_cp4:
        print("[SKIP] --skip-cp4")
    else:
        try:
            from quant_core.factor.registry import FactorRegistry
            reg = FactorRegistry().discover()
        except Exception as e:  # noqa: BLE001
            print(f"[FAIL] FactorRegistry: {e}", file=sys.stderr)
            return 4
        non_standard: list[str] = []
        for dep in cls.factor_dependencies:
            try:
                entry = reg.get(
                    dep.factor_code,
                    version=dep.factor_version or None,
                )
                if entry.source != "standard":
                    non_standard.append(
                        f"{dep.factor_code} (current source={entry.source!r}, 必须 standard)"
                    )
            except KeyError:
                non_standard.append(f"{dep.factor_code} 未在 FactorRegistry 找到")
        if non_standard:
            print(f"[FAIL] {len(non_standard)} 个 dep 非 standard:", file=sys.stderr)
            for s in non_standard:
                print(f"  - {s}", file=sys.stderr)
            return 4
        print(f"[PASS] {len(cls.factor_dependencies)} 个 dep 全在 standard 库")

    print("\n[OK] 全部 verify 通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
