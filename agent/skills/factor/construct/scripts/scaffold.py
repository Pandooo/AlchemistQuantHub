#!/usr/bin/env python3
"""scaffold.py — 从 SPEC.md header 渲染 factor.py 骨架

P1 落点: 走 quant_core.factor.templates.render_default_template, 不自拼字符串.
SPEC header 强制 8 字段 (factor_code/factor_name/author/version/category/market/frequency/description) 与 BaseFactor 一一对应,
本脚本从 header 提取这 8 字段, 直接 render template, 输出 factor.py.
模板会生成 artifact 手工调度注释; 复杂模型因子如需 `--artifact COMMAND:VALUE`,
必须先在 factor.py 顶部补 command 词汇表, 再实现 handle_artifacts().

用法:
    .venv/bin/python3 agent/skills/factor/construct/scripts/scaffold.py \\
        factor/{user}/{name}/SPEC.md \\
        [--output factor/{user}/{name}/exploration/factor.py]
        [--dry-run]

退出码: 0=PASS / 1=SPEC 不存在 / 2=校验失败 / 3=目标 factor.py 已存在 (拒绝覆盖)
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]  # agent/skills/factor/<skill>/scripts/x.py → AQH root
sys.path.insert(0, str(ROOT))

from quant_core.factor import (
    load_factor_classes,
    render_default_template,
    render_multi_factor_template,
    validate_factor,
)


# 8 强制字段 (与 BaseFactor 一一对应)
REQUIRED_FIELDS = (
    "factor_code", "factor_name", "author", "version",
    "category", "market", "frequency", "description",
)
VALID_ORIGINS = {"research_replication", "matrix_derived", "self_built"}


def extract_header_fields(spec_md: str) -> dict[str, str]:
    """从 SPEC.md header 提取 BaseFactor 8 字段.

    SPEC header 规范格式 (markdown bullet):
        > - **factor_code**: `ANALYST_FORECAST_BIAS`
        > - **factor_name**: `分析师预期偏差`
        ...

    Returns: dict[field_name, value]; 缺失字段不在 dict 中
    """
    fields: dict[str, str] = {}
    # 匹配 "> - **{field}**: `{value}`" 或 "> - **{field}**: {value}"
    pattern = re.compile(
        r"^\s*>?\s*-\s*\*\*(?P<field>[a-z_]+)\*\*\s*:\s*`?(?P<value>[^`\n]+?)`?\s*(?:←.*)?$",
        re.MULTILINE,
    )
    for m in pattern.finditer(spec_md):
        field = m.group("field").strip()
        value = m.group("value").strip().strip("`")
        if field in REQUIRED_FIELDS and field not in fields:
            fields[field] = value
    return fields


def extract_origin(spec_md: str) -> str:
    """从 SPEC header 提取来源类型, 用于显式渲染 BaseFactor.origin."""
    patterns = [
        r"来源类型\*\*\s*[:：]\s*`?(?P<value>research_replication|matrix_derived|self_built)`?",
        r"\*\*origin\*\*\s*[:：]\s*`?(?P<value>research_replication|matrix_derived|self_built)`?",
    ]
    for pat in patterns:
        m = re.search(pat, spec_md)
        if m:
            return m.group("value")
    return "matrix_derived"


def detect_artifact_runtime_need(spec_md: str) -> bool:
    """Detect whether SPEC likely needs manual artifact/runtime scheduling."""

    text = spec_md.lower()
    keywords = (
        "training_mode",
        "runtime_env",
        "artifact_inputs",
        "checkpoint",
        "artifact",
        "inference_only",
        "train_only",
        "train_and_infer",
        "模型",
        "训练",
        "推理",
        "权重",
    )
    return any(k in text for k in keywords)


def extract_multi_factor_table(spec_md: str) -> list[dict]:
    """从 SPEC.3.7 多因子声明表提取子因子清单 (空 list = 单因子模式).

    匹配 markdown 表格 (优先 3.7; 兼容历史 3.5 / 旧 §2.7):
        | 类名 (factor.py) | factor_code | factor_name | category | frequency | description |
        |---|---|---|---|---|---|
        | `Factor` (主) | `MOMENTUM_1M` | 1月动量 | momentum | M | 月末 21 日 收益率 |
        | `MomentumNeutralFactor` | `MOMENTUM_1M_NEUTRAL` | ... | ... | ... | ... |

    Returns: list of dict {class_name, factor_code, factor_name, category, frequency, description}
    """
    # 找 3.7 多因子声明段; 兼容旧 §2.7 / §2.5 格式
    section_no = "3.7"
    sec_re = re.compile(r"^#{2,4}\s*3\.7\s*多因子声明", re.MULTILINE)
    m_start = sec_re.search(spec_md)
    if not m_start:
        sec_re = re.compile(r"^#{2,4}\s*2\.7\s*多因子声明", re.MULTILINE)
        m_start = sec_re.search(spec_md)
        section_no = "2.7"
    if not m_start:
        sec_re = re.compile(r"^#{2,4}\s*2\.5\s*多因子声明", re.MULTILINE)
        m_start = sec_re.search(spec_md)
        section_no = "2.5"
    if not m_start:
        return []
    next_no = {"3.7": "3.8", "2.7": "2.8", "2.5": "2.6"}[section_no]
    m_end = re.search(rf"^#{{2,4}}\s*{re.escape(next_no)}", spec_md[m_start.end():], re.MULTILINE)
    section = spec_md[m_start.end():m_start.end() + m_end.start()] if m_end else spec_md[m_start.end():]

    factors: list[dict] = []
    # 匹配表格数据行 (跳过 header + separator)
    # 格式: | `class_name` (可选 主) | `factor_code` | factor_name | category | frequency | description |
    row_re = re.compile(
        r"^\|\s*`(?P<cls>[A-Za-z_][A-Za-z0-9_]*)`\s*(?:\([^)]*\))?\s*"
        r"\|\s*`?(?P<code>[A-Z][A-Z0-9_]*)`?\s*"
        r"\|\s*(?P<name>[^|]+?)\s*"
        r"\|\s*(?P<cat>[a-z_]+)\s*"
        r"\|\s*(?P<freq>[A-Za-z0-9]+)\s*"
        r"\|\s*(?P<desc>[^|]+?)\s*\|",
        re.MULTILINE,
    )
    for m in row_re.finditer(section):
        factors.append({
            "class_name": m.group("cls").strip(),
            "factor_code": m.group("code").strip(),
            "factor_name": m.group("name").strip(),
            "category": m.group("cat").strip(),
            "frequency": m.group("freq").strip(),
            "description": m.group("desc").strip(),
        })
    return factors


def validate_fields(fields: dict[str, str]) -> list[str]:
    """校验 8 字段齐全 + 取值合规, 返回错误列表 (空=PASS)."""
    errors: list[str] = []
    for f in REQUIRED_FIELDS:
        if f not in fields:
            errors.append(f"缺字段: {f}")
        elif not fields[f] or fields[f].startswith("{"):
            errors.append(f"字段空或占位符未填: {f} = {fields[f]!r}")

    if "factor_code" in fields:
        code = fields["factor_code"]
        if code != code.upper() or not re.match(r"^[A-Z][A-Z0-9_]*$", code):
            errors.append(f"factor_code 必须 UPPER_SNAKE_CASE: {code!r}")

    if "frequency" in fields:
        freq = fields["frequency"].lower()
        valid_freqs = {"d", "1d", "daily", "w", "1w", "weekly",
                       "2w", "biweekly", "10d",
                       "m", "1mo", "1m", "monthly",
                       "q", "1q", "quarterly", "y", "1y", "yearly", ""}
        if freq not in valid_freqs:
            errors.append(f"frequency 不规范: {fields['frequency']!r} (应 D/W/2W/M/Q/Y 或别名)")

    if "category" in fields:
        cat = fields["category"].lower()
        valid_cats = {"value", "profit", "momentum", "liquidity", "growth", "other"}
        if cat not in valid_cats:
            errors.append(f"category 不在枚举: {fields['category']!r} (应 {sorted(valid_cats)})")

    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description="从 SPEC.md 渲染 factor.py 骨架")
    parser.add_argument("spec", help="SPEC.md 路径 (绝对或相对 ROOT)")
    parser.add_argument("--output", default=None, help="factor.py 输出路径 (默认 {spec_dir}/exploration/factor.py)")
    parser.add_argument("--form", choices=["class", "function"], default=None,
                        help="骨架形态: class (BaseFactor 子类, 默认) | function (@factor_def 装饰器); "
                             "省略时读 SPEC header 的 form: 字段, 无则 class")
    parser.add_argument("--dry-run", action="store_true", help="只校验 + 打印, 不写文件")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    if not spec_path.is_absolute():
        spec_path = ROOT / spec_path
    if not spec_path.exists():
        print(f"❌ SPEC 不存在: {spec_path}", file=sys.stderr)
        sys.exit(1)

    spec_md = spec_path.read_text(encoding="utf-8")
    fields = extract_header_fields(spec_md)
    origin = extract_origin(spec_md)
    if origin not in VALID_ORIGINS:
        print(f"❌ 来源类型非法: {origin!r} (允许 {sorted(VALID_ORIGINS)})", file=sys.stderr)
        sys.exit(2)
    errors = validate_fields(fields)
    if errors:
        print(f"=== SPEC header 校验失败 ({len(errors)} 错误) ===", file=sys.stderr)
        for e in errors:
            print(f"  ❌ {e}", file=sys.stderr)
        print(f"\n已提取字段 ({len(fields)}/8): {sorted(fields.keys())}", file=sys.stderr)
        sys.exit(2)

    # ★ 检多因子模式: SPEC §2.7 多因子声明表
    multi_factors = extract_multi_factor_table(spec_md)
    if multi_factors:
        # 验证主类 Factor 与 header 的 factor_code 一致
        main = [f for f in multi_factors if f["class_name"] == "Factor"]
        if not main:
            print(f"❌ SPEC §2.7 多因子表必须含主类 'Factor' (与 header 8 字段对应)", file=sys.stderr)
            sys.exit(2)
        if main[0]["factor_code"] != fields["factor_code"]:
            print(f"❌ SPEC §2.7 主类 Factor.factor_code='{main[0]['factor_code']}' 与 header factor_code='{fields['factor_code']}' 不一致", file=sys.stderr)
            sys.exit(2)
        # render 多因子模板
        code = render_multi_factor_template(
            factor_specs=multi_factors,
            author=fields["author"],
            market=fields["market"],
            version=fields["version"],
            origin=origin,
        )
        mode = f"多因子 ({len(multi_factors)} 类)"
    else:
        # 单因子模板 (class / function 双形态)
        form = args.form or fields.get("form") or "class"
        if form == "function":
            from quant_core.factor.templates import render_function_factor_template

            code = render_function_factor_template(
                factor_code=fields["factor_code"],
                factor_name=fields["factor_name"],
                author=fields["author"],
                version=fields["version"],
                category=fields["category"],
                market=fields["market"],
                frequency=fields["frequency"],
                description=fields["description"],
                origin=origin,
            )
            mode = "单因子 (function 形态 @factor_def)"
        else:
            code = render_default_template(
                factor_code=fields["factor_code"],
                factor_name=fields["factor_name"],
                author=fields["author"],
                version=fields["version"],
                category=fields["category"],
                market=fields["market"],
                frequency=fields["frequency"],
                description=fields["description"],
                origin=origin,
            )
            mode = "单因子"

    if args.output:
        out_path = Path(args.output)
        if not out_path.is_absolute():
            out_path = ROOT / out_path
    else:
        out_path = spec_path.parent / "exploration" / "factor.py"

    print(f"✅ SPEC 校验通过 ({len(fields)}/8 字段) — {mode}")
    print(f"   factor_code: {fields['factor_code']}")
    print(f"   frequency:   {fields['frequency']}")
    print(f"   category:    {fields['category']}")
    print(f"   origin:      {origin}")
    artifact_hint = detect_artifact_runtime_need(spec_md)
    if artifact_hint:
        print("   artifact:    SPEC 检测到 runtime/artifact 语义; 请先补 factor.py 顶部 Artifact commands 注释并实现 handle_artifacts()")
    else:
        print("   artifact:    无手工调度需求时保持模板默认 no-op; 后续需要再补顶部注释 + handle_artifacts()")
    if multi_factors:
        print(f"   多因子清单:")
        for f in multi_factors:
            print(f"     - {f['class_name']:<30} → {f['factor_code']:<30} ({f['frequency']}, {f['category']})")

    if args.dry_run:
        print(f"\n=== dry-run 渲染结果 ===\n{code}")
        return

    if out_path.exists():
        print(f"⚠️  目标已存在, 拒绝覆盖: {out_path}", file=sys.stderr)
        print(f"   如需重新生成, 先 rm {out_path}", file=sys.stderr)
        sys.exit(3)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(code, encoding="utf-8")
    print(f"\n✅ factor.py 已落地: {out_path}")

    # ★ 立即跑 quant_core.factor.validate_factor 验代码合规 (所有 Factor 类)
    print(f"\n=== quant_core.factor.validate_factor 代码合规校验 ===")
    try:
        factor_classes = load_factor_classes(out_path)
        all_errs: list[str] = []
        for cls in factor_classes:
            errs = validate_factor(code, cls)
            if errs:
                all_errs.extend([f"[{cls.__name__}] {e}" for e in errs])
        if all_errs:
            print(f"❌ validate_factor FAIL ({len(all_errs)} 项 跨 {len(factor_classes)} 类):")
            for e in all_errs:
                print(f"  - {e}")
            sys.exit(4)
        print(f"✅ validate_factor PASS ({len(factor_classes)} 类全部代码合规)")
    except Exception as e:
        print(f"❌ load_factor_classes 失败: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(5)

    print(f"\n   下一步: 编辑各 Factor 类的 dependencies + calc 实现 SPEC §3 信号定义")
    print(f"          若有 `--artifact COMMAND:VALUE` 手工调度需求, 先补顶部 Artifact commands 注释并实现 handle_artifacts()")
    print(f"          编辑后跑 run_checkpoints.py 验证 CP0-2 + round metadata")


if __name__ == "__main__":
    main()
