#!/usr/bin/env python3
"""run_physics_checkpoints.py — 物理因子 construct CP0-2 + FDP 预检

在基线 CP0-2 流程上增加物理因子特有的预检:
  FDP: 读取 SPEC header 中的频率退化预检结论, 非 PASS 时报告/询问
  CP0: validate_factor AST 静态扫描 (quant_core)
  CP1: 数据 dry-load (quant_core MatrixAdapter)
  CP2: 5-bar smoke execute_factor (quant_core)

与基线 run_checkpoints.py 的区别:
  - FDP 预检 (读 SPEC header, 不重新跑仿真)
  - THEORY.md 存在性检查
  - smoke 窗口严格来自 SPEC.7.1 score.start/end
  - 输出 _checkpoints.json 含 fdp_verdict 字段

用法:
    .venv/bin/python3 agent/skills/factor/physics-construct/scripts/run_physics_checkpoints.py \\
        factor/research/{user}/{name} \\
        [--smoke-bars 5] [--allow-fdp-fail]

退出码: 0=全部 PASS / 1=因子目录不存在 / 2=load 失败 / 3=有 FAIL
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))
BACKTEST_SCRIPTS_DIR = ROOT / "agent" / "skills" / "factor" / "backtest" / "scripts"
sys.path.insert(0, str(BACKTEST_SCRIPTS_DIR))

from quant_core.factor import (
    BaseFactor,
    FactorClassRegistry,
    execute_factor,
    load_factor_classes,
    validate_factor,
)
from quant_core.factor.runner import make_loader, topological_layers
from quant_core.utils.round_manager import (
    get_current_round_dir,
    next_round_dir,
    save_round_metadata,
)
from run_params_from_spec import build_factor_run_params_from_spec


# ── FDP 预检 ──────────────────────────────────────────────

def read_fdp_from_spec(spec_path: Path) -> dict:
    """读取 SPEC header 中的频率退化预检结论."""
    spec_md = spec_path.read_text(encoding="utf-8")
    pat = re.compile(
        r"^\s*>?\s*-\s*\*\*频率退化预检\*\*\s*:\s*`?(?P<value>[^`\n]+?)`?\s*$",
        re.MULTILINE,
    )
    m = pat.search(spec_md)
    if not m:
        return {"verdict": "MISSING", "reason": "SPEC header 中未声明频率退化预检"}
    raw = m.group("value").strip()
    verdict = raw.split()[0].upper()
    reason = raw[len(raw.split()[0]):].strip(" —-:：")
    if verdict not in {"PASS", "WARN", "FAIL"}:
        return {"verdict": "INVALID", "reason": f"FDP 结论格式不合法: {raw}"}
    return {"verdict": verdict, "reason": reason or "(无附加说明)"}


def check_theory_md(factor_dir: Path) -> dict:
    """检查 THEORY.md 存在且非空."""
    theory = factor_dir / "THEORY.md"
    if not theory.exists():
        return {"exists": False, "error": "THEORY.md 不存在"}
    content = theory.read_text(encoding="utf-8")
    if len(content.strip()) < 50:
        return {"exists": True, "error": "THEORY.md 过短 (可能占位符)"}
    return {"exists": True, "error": None}


# ── CP0: AST 静态校验 ─────────────────────────────────────

def cp0_validate(source_code: str, cls: type[BaseFactor]) -> list[str]:
    """CP0: 调 quant_core.factor.validate_factor."""
    return validate_factor(source_code, cls)


# ── CP1: 数据 dry-load ────────────────────────────────────

def cp1_dry_load(
    cls: type[BaseFactor],
    smoke_start: str,
    smoke_end: str,
    loader,
) -> dict:
    """CP1: 对每个 dependency/mask 检查 loader 能返回非空 DataFrame."""
    results = {}
    defn = cls.definition()
    fields: list[tuple[str, str]] = []
    for dep in defn.dependencies:
        fields.append(("dependency", dep.field))
    for mask in getattr(defn, "masks", ()) or ():
        fields.append(("mask", mask.field))

    seen: set[str] = set()
    for kind, field in fields:
        if field in seen:
            continue
        seen.add(field)
        try:
            df = loader(field)
            if df is None or df.empty:
                results[field] = {"status": "FAIL", "kind": kind, "reason": "返回空 DataFrame"}
            else:
                results[field] = {
                    "status": "PASS",
                    "kind": kind,
                    "shape": list(df.shape),
                    "date_range": [str(df.index.min()), str(df.index.max())],
                }
        except Exception as e:
            results[field] = {"status": "FAIL", "kind": kind, "reason": str(e)[:200]}
    return results


# ── CP2: 5-bar smoke ──────────────────────────────────────

def cp2_smoke(
    cls: type[BaseFactor],
    smoke_start: str,
    smoke_end: str,
    loader=None,
) -> dict:
    """CP2: execute_factor 短区间, 检查 factor_values 非空 + 截面 std ≠ 0."""
    try:
        fv = execute_factor(cls, start=smoke_start, end=smoke_end, data_loader=loader)
        if fv is None or fv.empty:
            return {"status": "FAIL", "reason": "factor_values 为空"}
        cs_std = fv.std(axis=1)
        zero_std_pct = (cs_std == 0).mean()
        null_pct = fv.isnull().values.mean()
        return {
            "status": "PASS" if zero_std_pct < 1.0 and null_pct < 1.0 else "FAIL",
            "shape": list(fv.shape),
            "null_pct": round(float(null_pct), 4),
            "zero_std_pct": round(float(zero_std_pct), 4),
            "reason": "" if zero_std_pct < 1.0 else "所有截面 std=0",
        }
    except Exception as e:
        return {"status": "FAIL", "reason": str(e)[:300]}


# ── 主流程 ────────────────────────────────────────────────

def _infer_smoke_dates(spec_path: Path, bars: int) -> tuple[str, str]:
    """从 SPEC.7.1 score.start/end 推断 smoke 窗口."""
    try:
        params = build_factor_run_params_from_spec(spec_path)
        params.score.require_valid()
    except Exception as exc:
        raise ValueError(f"SPEC.7 score 参数无法解析, 请先补齐 Backtest参数表: {exc}") from exc

    start = params.score.start
    end = params.score.end
    start_dt = pd.Timestamp(start)
    end_dt = pd.Timestamp(end)
    smoke_end = start_dt + pd.Timedelta(days=bars * 3)
    if smoke_end > end_dt:
        smoke_end = end_dt
    return start, smoke_end.strftime("%Y-%m-%d")


def main() -> int:
    parser = argparse.ArgumentParser(description="物理因子 construct CP0-2 + FDP")
    parser.add_argument("factor_dir", type=Path)
    parser.add_argument("--smoke-bars", type=int, default=5)
    parser.add_argument("--allow-fdp-fail", action="store_true", help="用户已确认强制推进 FDP=FAIL 的物理信号")
    args = parser.parse_args()

    factor_dir = (ROOT / args.factor_dir) if not args.factor_dir.is_absolute() else args.factor_dir
    if not factor_dir.exists():
        print(f"❌ 因子目录不存在: {factor_dir}", file=sys.stderr)
        return 1

    spec_path = factor_dir / "SPEC.md"
    factor_py = factor_dir / "exploration" / "factor.py"

    if not spec_path.exists():
        print(f"❌ SPEC.md 不存在: {spec_path}", file=sys.stderr)
        return 1
    if not factor_py.exists():
        print(f"❌ factor.py 不存在: {factor_py}", file=sys.stderr)
        return 1

    results: dict = {"factor_dir": str(factor_dir.relative_to(ROOT)), "checks": {}}

    # ── FDP 预检 ──
    fdp = read_fdp_from_spec(spec_path)
    results["checks"]["fdp"] = fdp
    if fdp["verdict"] == "FAIL":
        print(f"⚠️  FDP = FAIL: {fdp['reason']}")
        print("    频率退化预检失败; 默认阻断 construct, 用户确认后可传 --allow-fdp-fail")
    elif fdp["verdict"] == "WARN":
        print(f"⚠️  FDP = WARN: {fdp['reason']}")
    elif fdp["verdict"] == "PASS":
        print(f"✅ FDP = PASS: {fdp['reason']}")
    else:
        print(f"❌ FDP 状态异常: {fdp}")
    fdp_block = fdp["verdict"] in {"FAIL", "MISSING", "INVALID"} and not args.allow_fdp_fail

    # ── THEORY.md 检查 ──
    theory = check_theory_md(factor_dir)
    results["checks"]["theory_md"] = theory
    if theory.get("error"):
        print(f"⚠️  THEORY.md: {theory['error']}")
    theory_block = bool(theory.get("error"))

    # ── 加载 Factor 类 ──
    try:
        source_code = factor_py.read_text(encoding="utf-8")
        factor_classes = load_factor_classes(factor_py)
    except Exception as e:
        print(f"❌ 加载 factor.py 失败: {e}", file=sys.stderr)
        return 2

    if not factor_classes:
        print("❌ factor.py 中未找到 BaseFactor 子类", file=sys.stderr)
        return 2

    print(f"\n找到 {len(factor_classes)} 个 Factor 类: {[c.factor_code for c in factor_classes]}")

    # ── 拓扑排序 ──
    registry = FactorClassRegistry().discover()
    local_codes = {cls.factor_code for cls in factor_classes}
    layers = topological_layers(factor_classes, registry=registry)

    # ── smoke 窗口 ──
    try:
        smoke_start, smoke_end = _infer_smoke_dates(spec_path, args.smoke_bars)
    except ValueError as e:
        print(f"❌ {e}", file=sys.stderr)
        return 3
    print(f"Smoke 窗口: {smoke_start} → {smoke_end}")

    loader = make_loader(
        stage="research",
        score_dir=None,
        registry=registry,
        local_factor_codes=local_codes,
    )

    has_fail = fdp_block or theory_block
    per_factor: dict = {}

    for layer in layers:
        for cls in layer:
            code = cls.factor_code
            print(f"\n── {code} ──")
            pf: dict = {}

            # CP0
            errors = cp0_validate(source_code, cls)
            pf["cp0"] = {"status": "PASS" if not errors else "FAIL", "errors": errors}
            print(f"  CP0 (AST): {'✅ PASS' if not errors else '❌ FAIL'}")
            for e in errors:
                print(f"    - {e}")

            # CP1
            cp1 = cp1_dry_load(cls, smoke_start, smoke_end, loader)
            cp1_ok = all(v["status"] == "PASS" for v in cp1.values())
            pf["cp1"] = {"status": "PASS" if cp1_ok else "FAIL", "fields": cp1}
            print(f"  CP1 (dry-load): {'✅ PASS' if cp1_ok else '❌ FAIL'}")
            for field, info in cp1.items():
                if info["status"] != "PASS":
                    print(f"    - {field}: {info.get('reason', '')}")

            # CP2
            cp2 = cp2_smoke(cls, smoke_start, smoke_end, loader)
            pf["cp2"] = cp2
            print(f"  CP2 (smoke): {'✅ PASS' if cp2['status'] == 'PASS' else '❌ FAIL'}")
            if cp2["status"] != "PASS":
                print(f"    - {cp2.get('reason', '')}")

            per_factor[code] = pf
            if any(pf[cp]["status"] == "FAIL" for cp in ("cp0", "cp1", "cp2")):
                has_fail = True

    results["checks"]["per_factor"] = per_factor

    # ── 保存结果 ──
    out_path = factor_dir / "exploration" / "_physics_checkpoints.json"
    out_path.write_text(
        json.dumps(results, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(f"\n结果写入: {out_path.relative_to(ROOT)}")

    # ── round 元数据 ──
    try:
        round_dir = get_current_round_dir(factor_dir) or next_round_dir(factor_dir)
        save_round_metadata(
            round_dir,
            phases={
                "construct": "done" if not has_fail else "fail",
                "construct_physics_checkpoints": "done" if not has_fail else "fail",
            },
            factor_codes=sorted(local_codes),
            fdp_verdict=fdp["verdict"],
        )
    except Exception:
        pass

    if has_fail:
        print("\n❌ 有 FAIL 项, 请检查后重试")
        return 3
    print("\n✅ FDP + CP0-2 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
