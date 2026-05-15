#!/usr/bin/env python3
"""scaffold_model.py — 从 model SPEC.md 渲染 model.py 骨架.

P1 落点: 走 quant_core.model.templates.render_default_template, 不自拼字符串.

提取字段 (与 BaseModel 强对齐):
- §2.1 header 8 字段: model_code / model_name / author / version / category / market / frequency / description
- §2.2 业务语义 4 字段: theme / sub_logic / variable_classes / factor_structure
- §3 因子集表: factor_dependencies (code / version / normalize / weight)
- scorer_hint (header or §3 内): linear / tree / nn / combine

用法:
    .venv/bin/python3 agent/skills/model/construct/scripts/scaffold_model.py \\
        model/research/<user>/<name>/SPEC.md \\
        [--output model/research/<user>/<name>/exploration/model.py] \\
        [--dry-run]

退出码: 0=PASS / 1=SPEC 不存在 / 2=校验失败 / 3=目标 model.py 已存在 (拒绝覆盖)
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from quant_core.model import render_default_template, validate_model, load_model_class  # noqa: E402


HEADER_FIELDS = (
    "model_code", "model_name", "author", "version",
    "category", "market", "frequency", "description",
)
SEMANTICS_FIELDS = ("theme", "sub_logic", "variable_classes", "factor_structure")


def extract_header_fields(spec_md: str) -> dict[str, str]:
    """匹配 SPEC.md 内 `- **field**: \`value\`` 形态 (与 factor scaffold 同款)."""
    fields: dict[str, str] = {}
    # 容忍 bold (`- **field**:`) 与非 bold (`- field:`) 两种形态
    pattern = re.compile(
        r"^\s*>?\s*-\s*\*{0,2}(?P<field>[a-z_]+)\*{0,2}\s*:\s*`?(?P<value>[^`\n]+?)`?\s*(?:←.*)?$",
        re.MULTILINE,
    )
    target = set(HEADER_FIELDS) | set(SEMANTICS_FIELDS) | {"scorer_hint", "origin"}
    for m in pattern.finditer(spec_md):
        field = m.group("field").strip()
        value = m.group("value").strip().strip("`")
        if field in target and field not in fields:
            fields[field] = value
    return fields


def extract_factor_dependencies(spec_md: str) -> list[dict[str, str]]:
    """从 §3 因子集表提取 factor_dependencies.

    匹配 (在 §3 段内):
        | factor_code | version | normalize | weight (init) | rationale |
        |---|---|---|---|---|
        | MOM_20 | "" | rank | +0.5 | 短期动量 |
        | VOL_60 | "" | zscore | -0.5 | 反向波动率 |
    """
    sec = re.search(r"^#{2,4}\s*(§\s*)?3\b", spec_md, re.MULTILINE)
    if not sec:
        return []
    end = re.search(r"^#{2,4}\s*(§\s*)?4\b", spec_md[sec.end():], re.MULTILINE)
    section = spec_md[sec.end():sec.end() + end.start()] if end else spec_md[sec.end():]
    deps: list[dict[str, str]] = []
    row = re.compile(
        r"^\|\s*`?(?P<code>[A-Z][A-Z0-9_]*)`?\s*"
        r"\|\s*(?P<ver>[^|]*)\s*"
        r"\|\s*(?P<norm>rank|zscore|raw)\s*"
        r"\|\s*(?P<w>[+-]?\d*\.?\d+)\s*"
        r"\|\s*(?P<rat>[^|]*)\|",
        re.MULTILINE,
    )
    for m in row.finditer(section):
        deps.append({
            "factor_code": m.group("code").strip(),
            "factor_version": m.group("ver").strip().strip('"').strip("'"),
            "normalize": m.group("norm").strip(),
            "weight": m.group("w").strip(),
            "rationale": m.group("rat").strip(),
        })
    return deps


def render_model_py(fields: dict[str, str], deps: list[dict[str, str]]) -> str:
    """组装 render_default_template kwargs + 注入 factor_dependencies."""
    missing = [f for f in HEADER_FIELDS if f not in fields]
    if missing:
        raise ValueError(f"SPEC §2.1 缺字段: {missing}")
    sem_missing = [f for f in SEMANTICS_FIELDS if f not in fields]
    if sem_missing:
        raise ValueError(f"SPEC §2.2 业务语义缺字段: {sem_missing} (model 域强制)")
    if not deps:
        raise ValueError("SPEC §3 因子集表为空 — model 至少需 1 个 source factor")

    variable_classes_raw = fields.get("variable_classes", "")
    # 容忍多种 SPEC 写法: `("price",)` / `("price", "volume")` / `price, volume` / `price`
    cleaned = variable_classes_raw.strip().strip("()").strip()
    var_classes = tuple(
        v.strip().strip('"').strip("'").rstrip(",")
        for v in re.split(r"[,，]", cleaned)
        if v.strip().strip('"').strip("'").rstrip(",")
    )

    # 类名: PascalCase 自动派生 (e.g. EXAMPLE_LINEAR_COMBO → ExampleLinearComboModel)
    class_name = "".join(p.capitalize() for p in fields["model_code"].split("_")) + "Model"

    # render 主模板
    kwargs = {
        "class_name": class_name,
        "model_code": fields["model_code"],
        "model_name": fields["model_name"],
        "author": fields["author"],
        "version": fields["version"],
        "category": fields["category"],
        "market": fields["market"],
        "frequency": fields["frequency"],
        "description": fields["description"],
        "theme": fields["theme"],
        "sub_logic": fields["sub_logic"],
        "variable_classes": var_classes,
        "factor_structure": fields["factor_structure"],
        "scorer_hint": fields.get("scorer_hint", "linear"),
        "origin": fields.get("origin", "factor_combo"),
    }
    base = render_default_template(**kwargs)

    # 注入 factor_dependencies — render_default_template 默认占位 (MOM_20+VOL_60), 用 SPEC 真实 deps 替换
    deps_lines = []
    for d in deps:
        ver = d["factor_version"]
        # 清理 version: 只接受 SemVer 形态或空; 含解释性文字 (如 SPEC 表格的注释) 视为空
        if not re.fullmatch(r"v?\d+\.\d+(\.\d+)?", ver):
            ver = ""
        deps_lines.append(
            f'ModelFactorDep("{d["factor_code"]}", '
            f'factor_version={ver!r}, normalize="{d["normalize"]}")'
        )
    new_block = "factor_dependencies = (\n        " + ",\n        ".join(deps_lines) + ",\n    )"
    base = re.sub(
        r"factor_dependencies\s*=\s*\(.*?\n\s*\)",
        new_block,
        base,
        count=1,
        flags=re.DOTALL,
    )

    # 注入 variable_classes (模板写死 ()), SPEC §2.2 提取的 tuple
    if var_classes:
        base = base.replace(
            "variable_classes = ()",
            f"variable_classes = {var_classes!r}",
            1,
        )

    # 注入 hyperparameters['weights'] 初值 — SPEC §3 weight 列作为参考权重 (train 会覆写)
    init_weights = {d["factor_code"]: _safe_float(d["weight"]) for d in deps}
    if all(v is not None for v in init_weights.values()):
        init_repr = ", ".join(f'"{k}": {v}' for k, v in init_weights.items() if v is not None)
        base = re.sub(
            r'"weights":\s*\{\s*\}',
            f'"weights": {{{init_repr}}}',
            base,
            count=1,
        )

    return base


def _safe_float(s: str) -> float | None:
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("spec_path")
    p.add_argument("--output", default=None)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true", help="覆盖已存在的 model.py")
    args = p.parse_args()

    spec_path = Path(args.spec_path)
    if not spec_path.exists():
        print(f"[FAIL] SPEC 不存在: {spec_path}", file=sys.stderr)
        return 1

    spec_md = spec_path.read_text(encoding="utf-8")
    fields = extract_header_fields(spec_md)
    deps = extract_factor_dependencies(spec_md)

    try:
        model_py = render_model_py(fields, deps)
    except ValueError as e:
        print(f"[FAIL] {e}", file=sys.stderr)
        return 2

    output_path = Path(args.output) if args.output else (spec_path.parent / "exploration" / "model.py")

    if args.dry_run:
        print(f"[DRY-RUN] 将写入 {output_path}, {len(model_py)} 字符")
        print(model_py[:600] + "..." if len(model_py) > 600 else model_py)
        return 0

    if output_path.exists() and not args.force:
        print(f"[FAIL] {output_path} 已存在, 用 --force 覆盖", file=sys.stderr)
        return 3

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(model_py, encoding="utf-8")

    # 校验渲染出的 model.py 通过 validate_model
    try:
        cls = load_model_class(output_path)
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] 渲染后 model.py 加载失败: {e}", file=sys.stderr)
        return 2

    ok, errs = validate_model(cls)
    if not ok:
        print(f"[FAIL] 渲染后 validate_model 不通过:", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 2

    print(f"[OK] model.py → {output_path}")
    print(f"     model_code={fields['model_code']}, deps={[d['factor_code'] for d in deps]}, scorer_hint={fields.get('scorer_hint', 'linear')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
