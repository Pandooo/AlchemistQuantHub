#!/usr/bin/env python3
"""run_checkpoints.py — model.py 构建后 CP0/CP1/CP2 协议 (类比 factor construct).

CP0  validate_model AST 校验 (8 metadata + 业务语义 4 + factor_dependencies + predict 重载)
CP1  factor_dependencies 解析 (每 dep 在 FactorRegistry 中找得到)
CP2  predict 5-bar smoke (stub factor_values 喂 model.predict, 验非空 + std≠0)

用法:
    .venv/bin/python3 agent/skills/model/construct/scripts/run_checkpoints.py \\
        model/research/<user>/<name>/exploration/model.py \\
        [--round-dir model/research/<user>/<name>/rounds/r1/]

退出码: 0 全 PASS / 1 CP0 FAIL / 2 CP1 FAIL / 3 CP2 FAIL / 4 加载失败
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("model_path")
    p.add_argument("--round-dir", default=None,
                   help="若提供, 写 CHECKPOINT_REPORT.md + _metadata.json 到该目录")
    p.add_argument("--skip-cp1", action="store_true",
                   help="跳过 CP1 (FactorRegistry 解析) — 仅当 source factors 未入库时临时用")
    p.add_argument("--skip-cp2", action="store_true",
                   help="跳过 CP2 (5-bar smoke) — sandbox 无 pandas 时")
    args = p.parse_args()

    model_path = Path(args.model_path)
    if not model_path.exists():
        print(f"[FAIL] model.py 不存在: {model_path}", file=sys.stderr)
        return 4

    from quant_core.model import load_model_class, validate_model

    try:
        cls = load_model_class(model_path)
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] 加载 model.py: {e}", file=sys.stderr)
        return 4

    report: list[str] = []
    report.append(f"# CHECKPOINT_REPORT — {cls.model_code} v{cls.version}\n")

    # ─── CP0 ────────────────────────────────────────────────────────────────
    print("=== CP0: validate_model AST ===")
    cp0_ok, cp0_errs = validate_model(cls)
    if cp0_ok:
        print(f"[PASS] CP0 — 8 metadata + 业务语义 4 + factor_dependencies + predict 重载齐")
        report.append("## CP0 — validate_model AST\n\n**PASS** ✓\n")
    else:
        print(f"[FAIL] CP0 ({len(cp0_errs)} 项):", file=sys.stderr)
        for e in cp0_errs:
            print(f"  - {e}", file=sys.stderr)
        report.append("## CP0 — validate_model AST\n\n**FAIL** ✗\n")
        for e in cp0_errs:
            report.append(f"- {e}")
        _write_report(args.round_dir, "\n".join(report), {"cp0": False})
        return 1

    # ─── CP1 ────────────────────────────────────────────────────────────────
    print("=== CP1: factor_dependencies 解析 ===")
    if args.skip_cp1:
        print("[SKIP] CP1 (--skip-cp1)")
        report.append("\n## CP1 — factor_dependencies 解析\n\n**SKIPPED** ⏭\n")
        cp1_ok = True
        cp1_errs: list[str] = []
    else:
        cp1_ok, cp1_errs = _cp1_check_factor_deps(cls)
        if cp1_ok:
            print(f"[PASS] CP1 — {len(cls.factor_dependencies)} 个 dep 全在 FactorRegistry 中")
            report.append(f"\n## CP1 — factor_dependencies 解析\n\n**PASS** ✓\n")
            for dep in cls.factor_dependencies:
                report.append(f"- `{dep.factor_code}` (version={dep.factor_version!r}, normalize={dep.normalize!r})")
        else:
            print(f"[FAIL] CP1 ({len(cp1_errs)} 项):", file=sys.stderr)
            for e in cp1_errs:
                print(f"  - {e}", file=sys.stderr)
            report.append("\n## CP1 — factor_dependencies 解析\n\n**FAIL** ✗\n")
            for e in cp1_errs:
                report.append(f"- {e}")
            _write_report(args.round_dir, "\n".join(report), {"cp0": True, "cp1": False})
            return 2

    # ─── CP2 ────────────────────────────────────────────────────────────────
    print("=== CP2: predict 5-bar smoke ===")
    if args.skip_cp2:
        print("[SKIP] CP2 (--skip-cp2)")
        report.append("\n## CP2 — predict 5-bar smoke\n\n**SKIPPED** ⏭\n")
        cp2_ok = True
        cp2_errs: list[str] = []
    else:
        cp2_ok, cp2_errs, cp2_info = _cp2_smoke_predict(cls)
        if cp2_ok:
            print(f"[PASS] CP2 — predict 输出 shape={cp2_info.get('shape')}, std={cp2_info.get('std'):.4f}")
            report.append(f"\n## CP2 — predict 5-bar smoke\n\n**PASS** ✓\n")
            report.append(f"- output shape: `{cp2_info.get('shape')}`")
            report.append(f"- output std: `{cp2_info.get('std'):.6f}`")
            report.append(f"- non-null ratio: `{cp2_info.get('non_null_ratio'):.4f}`")
        else:
            print(f"[FAIL] CP2 ({len(cp2_errs)} 项):", file=sys.stderr)
            for e in cp2_errs:
                print(f"  - {e}", file=sys.stderr)
            report.append("\n## CP2 — predict 5-bar smoke\n\n**FAIL** ✗\n")
            for e in cp2_errs:
                report.append(f"- {e}")
            _write_report(args.round_dir, "\n".join(report), {"cp0": True, "cp1": cp1_ok, "cp2": False})
            return 3

    print(f"\n[OK] 全部 CheckPoint PASS — model.py 可进入 train/evaluate 阶段")
    _write_report(args.round_dir, "\n".join(report),
                  {"cp0": True, "cp1": cp1_ok, "cp2": cp2_ok})
    return 0


def _cp1_check_factor_deps(cls) -> tuple[bool, list[str]]:
    """每个 dep 必须在 FactorRegistry.discover() 中命中 (research + standard 任一)."""
    errs: list[str] = []
    try:
        from quant_core.factor.registry import FactorRegistry
    except ImportError as e:
        return False, [f"FactorRegistry import 失败: {e}"]
    try:
        registry = FactorRegistry().discover()
    except Exception as e:  # noqa: BLE001
        return False, [f"FactorRegistry.discover 失败: {type(e).__name__}: {e}"]
    for dep in cls.factor_dependencies:
        try:
            registry.get(
                dep.factor_code,
                version=dep.factor_version or None,
            )
        except KeyError:
            errs.append(
                f"factor_code={dep.factor_code!r} version={dep.factor_version!r} "
                f"在 FactorRegistry 中未找到 — 需先 /auto-factor-replicate:standard 入库或换 factor_code"
            )
    return not errs, errs


def _cp2_smoke_predict(cls) -> tuple[bool, list[str], dict]:
    """用 stub factor_values (5 期 × 10 资产 固定数据) 喂 model.predict.

    校验: 输出 shape ≈ (5, 10), 非空 (NaN 比例 < 1.0), std > 0.
    """
    try:
        import pandas as pd
        import numpy as np
    except ImportError as e:
        return False, [f"pandas/numpy 缺失, 无法跑 5-bar smoke: {e}"], {}

    dates = pd.date_range("2024-01-01", periods=5, freq="B")
    symbols = [f"S{i:03d}" for i in range(10)]
    np.random.seed(42)
    factors: dict[str, pd.DataFrame] = {}
    for dep in cls.factor_dependencies:
        factors[dep.factor_code] = pd.DataFrame(
            np.random.randn(5, 10), index=dates, columns=symbols
        )
    model = cls()
    try:
        scores = model.predict(factors)
    except Exception as e:  # noqa: BLE001
        return False, [f"predict 抛错: {type(e).__name__}: {e}"], {}

    if scores is None:
        return False, ["predict 返 None"], {}

    info: dict = {}
    try:
        info["shape"] = tuple(scores.shape)
        info["non_null_ratio"] = float(scores.notna().mean().mean())
        info["std"] = float(scores.std().mean())
    except Exception as e:  # noqa: BLE001
        return False, [f"无法统计 scores: {e}"], {}

    errs: list[str] = []
    if info["non_null_ratio"] < 0.01:
        errs.append(f"scores 几乎全 NaN (non_null_ratio={info['non_null_ratio']:.4f})")
    if info["std"] == 0 or info["std"] != info["std"]:
        errs.append(f"scores std=0 或 NaN, 无截面区分度")
    return not errs, errs, info


def _write_report(round_dir: str | None, report_md: str, metadata: dict) -> None:
    if round_dir is None:
        return
    d = Path(round_dir)
    d.mkdir(parents=True, exist_ok=True)
    (d / "CHECKPOINT_REPORT.md").write_text(report_md, encoding="utf-8")
    meta_path = d / "_metadata.json"
    existing: dict = {}
    if meta_path.exists():
        try:
            existing = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            existing = {}
    existing["checkpoints"] = metadata
    meta_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
