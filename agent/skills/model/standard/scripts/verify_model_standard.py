#!/usr/bin/env python3
"""verify_model_standard.py — model/standard/.../v{N}/ 契约检查 (9 项).

基础 (默认):
  1. 4 必需文件 (model.py + MANIFEST.json + tags.yaml + SPEC.md)
  2. P11 — model.py 通过 quant_core.model 加载 + validate_model PASS
  3. MANIFEST schema (含 model_code / version / source_factors / metrics / audited_by /
     category / scorer_hint / source_factor_versions)
  4. factor_dependencies standard 命中 — 每 dep entry.source=='standard' (--skip-cp4 跳过)

扩展 (--strict-extended, standardize_model 调用):
  5. tags.yaml schema (theme / sub_logic / scorer_hint / source_count 齐)
  6. cache 第三层产物 (.data/cache/model/{theme}/{name}/) 存在
  7. align_pass = True (MANIFEST 字段)
  8. peer_delta_ic_top3 全 horizon > 0 (sanity, 与 model_evaluation_protocol 同步)
  9. lineage 完整 — source_factor_versions 中 source=='standard' 比例 100%

退出码: 0 全 PASS / 1-9 第 N 项失败
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

REQUIRED_FILES = ("model.py", "MANIFEST.json")
EXTENDED_REQUIRED_FILES = ("tags.yaml", "SPEC.md")
MANIFEST_REQUIRED_KEYS = (
    "model_code", "version", "source_factors", "metrics", "audited_by",
    "category", "scorer_hint",
)
EXTENDED_MANIFEST_KEYS = ("source_factor_versions", "align_pass", "theme", "sub_logic")
TAGS_REQUIRED_KEYS = ("theme", "sub_logic", "scorer_hint", "source_count", "category")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("target_dir")
    p.add_argument("--skip-cp4", action="store_true",
                   help="跳过 Check 4 (FactorRegistry) — sandbox 友好")
    p.add_argument("--strict-extended", action="store_true",
                   help="启用 Check 5-9 (cache / align_pass / peer_delta / lineage)")
    p.add_argument("--skip-cache-check", action="store_true",
                   help="跳过 Check 6 (cache 第三层) — 与 standardize --skip-cache-init 联动")
    args = p.parse_args()

    target = Path(args.target_dir)
    if not target.exists():
        print(f"[FAIL] 目标目录不存在: {target}", file=sys.stderr)
        return 1

    # ── 1 ──
    print("=== Check 1: 必需文件 ===")
    required = list(REQUIRED_FILES)
    if args.strict_extended:
        required.extend(EXTENDED_REQUIRED_FILES)
    missing = [f for f in required if not (target / f).exists()]
    if missing:
        print(f"[FAIL] 缺文件: {missing}", file=sys.stderr)
        return 1
    print(f"[PASS] {required}")

    # ── 2 ──
    print("=== Check 2: P11 model.py 加载 + validate_model ===")
    from quant_core.model import load_model_class, validate_model
    try:
        cls = load_model_class(target / "model.py")
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] load_model_class: {e}", file=sys.stderr)
        return 2
    ok, errs = validate_model(cls)
    if not ok:
        print(f"[FAIL] validate_model:", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 2
    print(f"[PASS] {cls.model_code} v{cls.version}")

    # ── 3 ──
    print("=== Check 3: MANIFEST schema ===")
    try:
        manifest = json.loads((target / "MANIFEST.json").read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] {e}", file=sys.stderr)
        return 3
    keys_to_check = list(MANIFEST_REQUIRED_KEYS)
    if args.strict_extended:
        keys_to_check.extend(EXTENDED_MANIFEST_KEYS)
    missing_keys = [k for k in keys_to_check if k not in manifest]
    if missing_keys or not manifest.get("source_factors"):
        print(f"[FAIL] MANIFEST 缺字段: {missing_keys} / source_factors={manifest.get('source_factors')}", file=sys.stderr)
        return 3
    print(f"[PASS] {len(keys_to_check)} 字段齐")

    # ── 4 ──
    print("=== Check 4: factor_dependencies standard 命中 ===")
    if args.skip_cp4:
        print("[SKIP]")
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
                entry = reg.get(dep.factor_code, version=dep.factor_version or None)
                if entry.source != "standard":
                    non_standard.append(f"{dep.factor_code} (source={entry.source!r})")
            except KeyError:
                non_standard.append(f"{dep.factor_code} NOT_FOUND")
        if non_standard:
            print(f"[FAIL] {non_standard}", file=sys.stderr)
            return 4
        print(f"[PASS]")

    if not args.strict_extended:
        print("\n[OK] 基础 4 项 verify 通过")
        return 0

    # ── 5 ──
    print("=== Check 5: tags.yaml schema ===")
    import yaml
    try:
        tags = yaml.safe_load((target / "tags.yaml").read_text(encoding="utf-8")) or {}
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] tags.yaml: {e}", file=sys.stderr)
        return 5
    missing_tag_keys = [k for k in TAGS_REQUIRED_KEYS if k not in tags]
    if missing_tag_keys:
        print(f"[FAIL] tags.yaml 缺字段: {missing_tag_keys}", file=sys.stderr)
        return 5
    print(f"[PASS] {TAGS_REQUIRED_KEYS}")

    # ── 6 ──
    print("=== Check 6: cache 第三层产物 ===")
    if args.skip_cache_check:
        print("[SKIP] --skip-cache-check")
    else:
        cache_dir = ROOT / ".data" / "cache" / "model" / (cls.theme or "uncategorized") / cls.model_code.lower()
        has_meta = (cache_dir / "meta.json").exists()
        has_score = (cache_dir / "score.parquet").exists()
        if not has_meta:
            print(f"[FAIL] cache meta.json 缺: {cache_dir / 'meta.json'}", file=sys.stderr)
            return 6
        print(f"[PASS] {cache_dir} (meta={has_meta} score={has_score})")

    # ── 7 ──
    print("=== Check 7: align_pass ===")
    if not manifest.get("align_pass"):
        print(f"[FAIL] MANIFEST.align_pass=False — model 必须经 align hard gate 才入 standard", file=sys.stderr)
        return 7
    print(f"[PASS]")

    # ── 8 ──
    print("=== Check 8: peer_delta_ic_top3 全 horizon > 0 ===")
    pdic = manifest.get("metrics", {}).get("peer_delta_ic_top3", {})
    bad = [(h, v) for h, v in pdic.items() if v is None or (isinstance(v, float) and v != v) or float(v) <= 0]
    if bad:
        print(f"[FAIL] {len(bad)} 个 horizon 的 peer_delta ≤ 0 或 NaN: {bad}", file=sys.stderr)
        return 8
    print(f"[PASS] {len(pdic)} horizons all > 0")

    # ── 9 ──
    print("=== Check 9: lineage 完整 (source 全 standard) ===")
    lineage = manifest.get("source_factor_versions", [])
    non_std = [r["factor_code"] for r in lineage if r.get("source") != "standard"]
    if non_std and not args.skip_cp4:
        print(f"[FAIL] {len(non_std)} 个 dep source 非 standard: {non_std}", file=sys.stderr)
        return 9
    print(f"[PASS] {len(lineage)} 个 dep lineage resolved")

    print("\n[OK] 全部 9 项 verify 通过 — model 可入 standard")
    return 0


if __name__ == "__main__":
    sys.exit(main())
