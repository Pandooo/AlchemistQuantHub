#!/usr/bin/env python3
"""validate_model_spec.py — model SPEC.md 结构合规校验.

不验数值, 只验结构 + BaseModel 8 字段齐 + 业务语义 4 字段齐 + 因子集表非空 + 锚点期望存在.

用法:
    .venv/bin/python3 agent/skills/model/spec/scripts/validate_model_spec.py \\
        model/research/<user>/<name>/SPEC.md

退出码: 0 PASS / 1 FAIL (结构错) / 2 WARN (业务语义词表外, 不阻塞)
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


REQUIRED_SECTIONS = (
    ("§2.1", r"^#{2,4}\s*(§\s*)?2\.1\b"),
    ("§2.2", r"^#{2,4}\s*(§\s*)?2\.2\b"),
    ("§3",   r"^#{2,4}\s*(§\s*)?3\b"),
    ("§4",   r"^#{2,4}\s*(§\s*)?4\b"),
)
HEADER_FIELDS = (
    "model_code", "model_name", "author", "version",
    "category", "market", "frequency", "description",
)
SEMANTICS_FIELDS = ("theme", "sub_logic", "variable_classes", "factor_structure")

# 词表 (与 references/semantics_vocab.md 同步, 此处硬编码避免运行时 Read .md)
VOCAB_THEME = {"momentum", "momentum_x_volatility", "value", "quality", "volatility",
               "liquidity", "sentiment", "growth", "risk_factor"}
VOCAB_SUB_LOGIC = {"trend", "reversal", "mean_reversion", "cross_factor_combo",
                   "factor_persistence", "event_driven", "regime_dependent",
                   "factor_premium", "hedge_residual", "interaction_effect", "ensemble_blend"}
VOCAB_VAR_CLASSES = {"price", "volume", "fundamental", "analyst", "news",
                     "flow", "macro", "derivative", "industry"}
VOCAB_STRUCTURE = {"linear", "nonlinear_tree", "nonlinear_nn",
                   "interaction", "ensemble", "regime_switch"}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("spec_path")
    p.add_argument("--strict-vocab", action="store_true",
                   help="业务语义 4 字段词表外即 FAIL (默认仅 WARN)")
    args = p.parse_args()

    spec_path = Path(args.spec_path)
    if not spec_path.exists():
        print(f"[FAIL] SPEC 不存在: {spec_path}", file=sys.stderr)
        return 1

    spec_md = spec_path.read_text(encoding="utf-8")

    errors: list[str] = []
    warnings: list[str] = []

    # ─── 1. 必填章节齐全 ────────────────────────────────────────────────────
    for sec_name, sec_re in REQUIRED_SECTIONS:
        if not re.search(sec_re, spec_md, re.MULTILINE):
            errors.append(f"缺章节 {sec_name}")

    # ─── 2. §2.1 header 8 字段齐全 ──────────────────────────────────────────
    fields = _extract_kv(spec_md)
    for f in HEADER_FIELDS:
        if f not in fields or not fields[f]:
            errors.append(f"§2.1 缺 header 字段: {f}")

    # ─── 3. §2.2 业务语义 4 字段齐全 + 词表校验 ──────────────────────────────
    for f in SEMANTICS_FIELDS:
        if f not in fields or not fields[f]:
            errors.append(f"§2.2 缺业务语义字段: {f}")

    if "theme" in fields and fields["theme"] not in VOCAB_THEME:
        msg = f"§2.2 theme={fields['theme']!r} 不在词表 (vocab: {sorted(VOCAB_THEME)})"
        (errors if args.strict_vocab else warnings).append(msg)
    if "sub_logic" in fields and fields["sub_logic"] not in VOCAB_SUB_LOGIC:
        msg = f"§2.2 sub_logic={fields['sub_logic']!r} 不在词表 (vocab: {sorted(VOCAB_SUB_LOGIC)})"
        (errors if args.strict_vocab else warnings).append(msg)
    if "factor_structure" in fields and fields["factor_structure"] not in VOCAB_STRUCTURE:
        msg = f"§2.2 factor_structure={fields['factor_structure']!r} 不在词表 (vocab: {sorted(VOCAB_STRUCTURE)})"
        (errors if args.strict_vocab else warnings).append(msg)
    if "variable_classes" in fields:
        var_set = _parse_var_classes(fields["variable_classes"])
        outside = var_set - VOCAB_VAR_CLASSES
        if outside:
            msg = f"§2.2 variable_classes 含词表外: {sorted(outside)} (vocab: {sorted(VOCAB_VAR_CLASSES)})"
            (errors if args.strict_vocab else warnings).append(msg)

    # ─── 4. §3 因子集表非空 ─────────────────────────────────────────────────
    deps = _extract_factor_dependencies(spec_md)
    if not deps:
        errors.append("§3 因子集表为空 (至少 1 个 source factor) — model 必须依赖 factor")

    # ─── 5. §4.3 锚点期望 peer_delta_ic_top3 存在 (research_replication / 严格 model 推荐) ──
    if not re.search(r"peer_delta_ic_top3", spec_md):
        warnings.append("§4.3 未声明 peer_delta_ic_top3 锚点期望 — align skill 将无法对账")
    horizons_in_anchor = re.findall(r"\|\s*(\d+)\s*\|\s*[≥≤<>]?\s*[\d.]+", spec_md)
    if "peer_delta_ic_top3" in spec_md and not horizons_in_anchor:
        warnings.append("§4.3 锚点表未识别到 horizon 行 (期望: '| 1 | ≥ 0.005 | ...')")

    # ─── 6. 报告 ───────────────────────────────────────────────────────────
    if errors:
        print(f"[FAIL] {len(errors)} 项 FAIL + {len(warnings)} 项 WARN", file=sys.stderr)
        for e in errors:
            print(f"  ERR: {e}", file=sys.stderr)
        for w in warnings:
            print(f"  WARN: {w}", file=sys.stderr)
        return 1
    if warnings:
        print(f"[WARN] {len(warnings)} 项 WARN (不阻塞)")
        for w in warnings:
            print(f"  WARN: {w}")
        print(f"[OK] 结构 PASS — header 8 + 业务语义 4 + 因子集 {len(deps)} + 锚点 (有 peer_delta_ic_top3)")
        return 2
    print(f"[OK] 全 PASS — header 8 + 业务语义 4 (词表内) + 因子集 {len(deps)} + 锚点")
    return 0


def _extract_kv(spec_md: str) -> dict[str, str]:
    """匹配 \`- field: \`value\`\` 或 \`- **field**: \`value\`\` 形态."""
    pattern = re.compile(
        r"^\s*>?\s*-\s*\*{0,2}(?P<field>[a-z_]+)\*{0,2}\s*:\s*`?(?P<value>[^`\n]+?)`?\s*(?:←.*)?$",
        re.MULTILINE,
    )
    out: dict[str, str] = {}
    for m in pattern.finditer(spec_md):
        f = m.group("field").strip()
        v = m.group("value").strip().strip("`")
        if f not in out:
            out[f] = v
    return out


def _parse_var_classes(raw: str) -> set[str]:
    cleaned = raw.strip().strip("()").strip()
    items = re.split(r"[,，]", cleaned)
    return {it.strip().strip('"').strip("'").rstrip(",") for it in items if it.strip()}


def _extract_factor_dependencies(spec_md: str) -> list[dict]:
    sec = re.search(r"^#{2,4}\s*(§\s*)?3\b", spec_md, re.MULTILINE)
    if not sec:
        return []
    end = re.search(r"^#{2,4}\s*(§\s*)?4\b", spec_md[sec.end():], re.MULTILINE)
    section = spec_md[sec.end():sec.end() + end.start()] if end else spec_md[sec.end():]
    row = re.compile(
        r"^\|\s*`?(?P<code>[A-Z][A-Z0-9_]*)`?\s*"
        r"\|\s*(?P<ver>[^|]*)\s*"
        r"\|\s*(?P<norm>rank|zscore|raw)\s*"
        r"\|\s*(?P<w>[+-]?\d*\.?\d+)\s*"
        r"\|\s*(?P<rat>[^|]*)\|",
        re.MULTILINE,
    )
    return [{"factor_code": m.group("code").strip()} for m in row.finditer(section)]


if __name__ == "__main__":
    sys.exit(main())
