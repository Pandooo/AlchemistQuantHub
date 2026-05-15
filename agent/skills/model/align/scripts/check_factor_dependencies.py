#!/usr/bin/env python3
"""check_factor_dependencies.py — model factor_dependencies 5 维度合规检查.

不只是"找得到" (那是 construct CP1 的事), align 阶段更严:
1. 每个 dep 在 FactorRegistry 中存在
2. 入 standard 前: 每个 dep 必须 source='standard' (research 因子未稳定不能依赖)
3. 每个 dep 的 version 已锁定 (非空, 形如 v1 / 0.1.0)
4. 每个 dep 的 cache 第三层产物存在 (.data/cache/factor/{style}/{name}/)
5. dep 间无循环 (model 不能依赖另一个 model — model 只能依赖 factor)

用法:
    .venv/bin/python3 agent/skills/model/align/scripts/check_factor_dependencies.py \\
        --model-path model/research/<user>/<name>/exploration/model.py \\
        --output rounds/r{N}/results/dep_check.json \\
        [--mode pre-standard]   # pre-standard 时启用 #2 standard 强制

退出码: 0 全 PASS / 1 ≥1 FAIL / 2 输入错
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model-path", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--mode", choices=("research", "pre-standard"), default="research",
                   help="pre-standard 模式启用 #2 (强制 source=standard) + #3 (version 锁定)")
    p.add_argument("--skip-registry", action="store_true",
                   help="跳过 FactorRegistry 查询 (sandbox / 无 pandas)")
    args = p.parse_args()

    model_path = Path(args.model_path)
    if not model_path.exists():
        print(f"[FAIL] model.py 不存在: {model_path}", file=sys.stderr)
        return 2

    from quant_core.model import load_model_class

    try:
        cls = load_model_class(model_path)
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] load model.py: {e}", file=sys.stderr)
        return 2

    results: list[dict] = []
    deps = cls.factor_dependencies

    # ── Dim 1+2+3: registry + source + version ──
    if args.skip_registry:
        for dep in deps:
            results.append({
                "factor_code": dep.factor_code,
                "registry": "SKIPPED",
                "source": "SKIPPED",
                "version_locked": _is_version_locked(dep.factor_version),
            })
    else:
        try:
            from quant_core.factor.registry import FactorRegistry
            reg = FactorRegistry().discover()
        except Exception as e:  # noqa: BLE001
            print(f"[FAIL] FactorRegistry: {e}", file=sys.stderr)
            return 2
        for dep in deps:
            row = {"factor_code": dep.factor_code, "spec_version": dep.factor_version}
            try:
                entry = reg.get(dep.factor_code, version=dep.factor_version or None)
                row["registry"] = "FOUND"
                row["source"] = entry.source
                row["resolved_version"] = entry.version
                if args.mode == "pre-standard":
                    if entry.source != "standard":
                        row["source_check"] = f"FAIL — entry.source={entry.source!r}, 必须 standard"
                    if not _is_version_locked(dep.factor_version):
                        row["version_check"] = "FAIL — version 未锁定 (空), 入 standard 前必填"
            except KeyError:
                row["registry"] = "NOT_FOUND"
                row["source_check"] = "FAIL — 未在 FactorRegistry 找到"
            row["version_locked"] = _is_version_locked(dep.factor_version)
            results.append(row)

    # ── Dim 4: cache 第三层产物 ──
    for row in results:
        code = row["factor_code"]
        # cache 路径 (与 quant_core.factor.standard_register / FactorStandardPipeline 同款)
        cache_root = ROOT / ".data" / "cache" / "factor"
        candidates = list(cache_root.glob(f"*/{code.lower()}/score*.parquet")) + \
                     list(cache_root.glob(f"*/{code}/score*.parquet"))
        row["cache_third_layer"] = "EXISTS" if candidates else "MISSING"

    # ── Dim 5: 不依赖另一 model (model 只能依赖 factor) ──
    # factor_code 应在 FactorRegistry 而非 ModelRegistry — 上面 #1 已校验
    # 这里加补充检查: factor_code 不在 model/catalog.yaml#models 内
    try:
        from quant_core.model.registry import ModelRegistry
        model_codes = {e.model_code for e in ModelRegistry().discover()}
    except Exception:  # noqa: BLE001
        model_codes = set()
    for row in results:
        code = row["factor_code"]
        if code in model_codes:
            row["model_recursion"] = f"FAIL — {code} 是 model_code, model 不能依赖另一 model"
        else:
            row["model_recursion"] = "OK"

    # ── 汇总 ──
    fails: list[str] = []
    for row in results:
        for key in ("source_check", "version_check", "model_recursion"):
            v = row.get(key, "")
            if isinstance(v, str) and v.startswith("FAIL"):
                fails.append(f"{row['factor_code']}.{key}: {v}")
        if row.get("registry") == "NOT_FOUND":
            fails.append(f"{row['factor_code']}.registry: NOT_FOUND")
        if row.get("cache_third_layer") == "MISSING" and args.mode == "pre-standard":
            fails.append(f"{row['factor_code']}.cache_third_layer: MISSING (.data/cache 未落)")

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"results": results, "fails": fails, "mode": args.mode},
                                 ensure_ascii=False, indent=2), encoding="utf-8")

    for row in results:
        bullets = [f"{k}={v}" for k, v in row.items() if k != "factor_code"]
        print(f"  {row['factor_code']}: {' | '.join(bullets[:4])}")
    if fails:
        print(f"\n[FAIL] {len(fails)} 项:", file=sys.stderr)
        for f in fails:
            print(f"  - {f}", file=sys.stderr)
        return 1
    print(f"\n[OK] {len(deps)} 个 dep 全过 (mode={args.mode})")
    return 0


def _is_version_locked(v: str) -> bool:
    """version 锁定 = 非空 + 形如 v\\d+ / \\d+\\.\\d+ / \\d+\\.\\d+\\.\\d+."""
    if not v:
        return False
    return bool(re.fullmatch(r"v?\d+(\.\d+){0,2}", v))


if __name__ == "__main__":
    sys.exit(main())
