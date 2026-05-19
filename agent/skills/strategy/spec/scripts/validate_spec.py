#!/usr/bin/env python3
"""validate_spec.py — 策略 SPEC.md 结构合规校验

参考 agent/skills/factor/spec/scripts/validate_spec.py 范式; 针对策略 SPEC 适配:
- header 9 字段对齐 StrategyBase (strategy_code/strategy_name/author/version/category/
  horizon/asset/turnover/description)
- tags 取值合法性 (与 strategy/standard/_tags_schema.yaml 一致)
- §7 BacktestConstraints 子项存在性
- §8 rqalpha 集成块存在性

检查项 (10 类):
  1. 必填章节 §0 来源 / §1 经济逻辑 / §2 参数 / §3 信号定义 / §4 回测 / §5 数据合约 /
     §6 前视清单 / §7 回测约束声明 / §8 rqalpha 集成细节
  2. StrategyBase header 9 字段齐 + 命名规则 (strategy_code UPPER_SNAKE / version SemVer)
  3. tags 4 必填取值合法 (category/horizon/asset/turnover)
  4. 来源类型一致性 (research_replication 必须有文献ID + 来源报告)
  5. 📖 标注完整性 (研报复现: 参数表每行需 📖 / [假设])
  6. §4.3 中间锚点 (研报复现必填, 至少 3 条)
  7. §6 前视清单 ≥ 3 条
  8. §7 BacktestConstraints 6 子项 + volume_limit_pct + slippage_bps 至少声明
  9. §8 rqalpha 集成块至少含 (handle_bar 频率 / 下单 API 选择 / run() 参数清单)
 10. matrix 引用校验 (软警告, 复用 MatrixCatalog)

用法:
    .venv/bin/python3 agent/plugins/auto-strategy/skills/spec/scripts/validate_spec.py \\
        strategy/research/{user}/{category}/{name}/SPEC.md \\
        [--strict]  # WARN 也算失败

退出码: 0=PASS / 1=路径错 / 2=FAIL / 3=PASS_WITH_WARN
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]  # 源位置 agent/skills/strategy/spec/scripts/x.py → AQH root (注: plugins 下是 symlink, resolve 跟随到源)
sys.path.insert(0, str(ROOT))


# ---- StrategyBase header 必填字段 -----------------------------------
HEADER_FIELDS = [
    "strategy_code",     # UPPER_SNAKE
    "strategy_name",     # 中文名
    "author",
    "version",           # SemVer
    "category",          # tags.category
    "horizon",           # tags.horizon
    "asset",             # tags.asset
    "turnover",          # tags.turnover
    "description",
]

# tags 4 必填取值表 (与 strategy/standard/_tags_schema.yaml 对齐)
TAG_ENUMS = {
    "category": {"rotation", "timing", "enhancement", "active", "arbitrage", "tool"},
    "horizon": {"D", "W", "M", "Q", "Y", "day", "week", "month", "quarter"},
    "asset": {"stock", "sector", "bond", "commodity", "fund", "multi_asset", "futures", "options"},
    "turnover": {"low", "mid", "high"},
}

SOURCE_TYPES = {"research_replication", "self_designed", "tool_framework"}

# 必填章节 (markdown 标题正则, 不区分 #/##/### 级别)
# 注: SPEC §6 前视清单已并入 §3 信号定义末尾的子段, §7/§8 (约束/集成) 相应前移为 §6/§7
REQUIRED_SECTIONS = [
    (r"^#{1,3}\s*(§\s*)?0\s*[\.、]?\s*来源", "§0 来源"),
    (r"^#{1,3}\s*(§\s*)?1\s*[\.、]?\s*经济逻辑", "§1 经济逻辑"),
    (r"^#{1,3}\s*(§\s*)?2\s*[\.、]?\s*参数", "§2 参数词汇表"),
    (r"^#{1,3}\s*(§\s*)?3\s*[\.、]?\s*信号定义", "§3 信号定义"),
    (r"^#{1,3}\s*(§\s*)?4\s*[\.、]?\s*回测", "§4 回测预期"),
    (r"^#{1,3}\s*(§\s*)?5\s*[\.、]?\s*数据合约", "§5 数据合约"),
    (r"^#{1,3}\s*(§\s*)?6\s*[\.、]?\s*回测约束", "§6 回测约束声明"),
    (r"^#{1,3}\s*(§\s*)?7\s*[\.、]?\s*rqalpha", "§7 rqalpha 集成细节"),
]

# §7 必含子项 (BacktestConstraints 子配置 + 两个标量); 接受 snake_case 或 CamelCase 类名
CONSTRAINT_SUBITEMS = {
    "price_limit": ["price_limit", "PriceLimitConfig"],
    "suspension": ["suspension", "SuspensionConfig"],
    "st": ["st", "STConfig"],
    "delist": ["delist", "DelistConfig"],
    "dividend": ["dividend", "DividendConfig"],
    "split": ["split", "SplitConfig"],
    "volume_limit_pct": ["volume_limit_pct"],
    "slippage_bps": ["slippage_bps"],
}

CONSTRAINT_MODE_VALUES = {
    "price_limit": {"off", "matrix", "derived"},
    "suspension": {"off", "matrix", "derived_zero_volume"},
    "st": {"off", "matrix"},
    "delist": {"off", "matrix"},
    "dividend": {"off", "matrix"},
    "split": {"off", "matrix"},
}


def _find_subitem_anchor(section_text: str, sub: str) -> int:
    """找 sub 在 §7 段内的"合法锚点"位置 (作为子项声明, 不是误匹配).

    规则: sub 前是 [行首/空格/* ( [ `], 后是 [. : 空格 ` 行尾 \\n 或 数字/字母不连接的字符]
    避免 'st' 匹配 'realistic' / 'list' 这种.
    """
    # 用 word boundary + 紧邻 boundary 字符限定
    pat = re.compile(
        rf"(?:^|[\s\*\(\[`]){re.escape(sub)}(?=[\s\.,:：`\n]|$)",
        re.MULTILINE,
    )
    m = pat.search(section_text)
    return m.start() if m else -1

# §8 必含三块
INTEGRATION_REQUIREMENTS = [
    (r"handle_bar.*频率|frequency\s*[:：]", "§8 handle_bar 频率声明"),
    (r"order_(percent|value|shares|target_percent|target_value|target_portfolio)", "§8 下单 API 选择"),
    (r"start_date.*end_date|initial_cash|RQAlphaPlusRunner", "§8 run() 参数清单"),
]


# ---- 检查函数 -------------------------------------------------------
def check_sections(spec_md: str) -> list[tuple[str, str]]:
    """必填章节是否齐."""
    issues: list[tuple[str, str]] = []
    for pattern, name in REQUIRED_SECTIONS:
        if not re.search(pattern, spec_md, re.MULTILINE):
            issues.append(("FAIL", f"缺章节: {name}"))
    return issues


def extract_header_fields(spec_md: str) -> dict[str, str]:
    """从 SPEC header (引用块) 提取字段 → 值. 兼容 `value` / value 两种写法."""
    fields: dict[str, str] = {}
    for field in HEADER_FIELDS + ["来源类型", "来源报告", "文献ID", "策略族", "研究类型"]:
        # 匹配 `> - **field**: value` 或 `> - **field**: `value``
        pattern = rf"\*\*{re.escape(field)}\*\*\s*[:：]\s*`?([^`\n]+?)`?(?:\s|$)"
        m = re.search(pattern, spec_md)
        if m:
            val = m.group(1).strip().rstrip("。.,，").strip()
            # 切割掉行尾的中文备注 (├──/← 之类的箭头开始的注释)
            for sep in ["←", "  #", "(", "（"]:
                if sep in val:
                    val = val.split(sep)[0].strip()
            fields[field] = val
    return fields


def check_header(spec_md: str) -> list[tuple[str, str]]:
    """StrategyBase 9 字段齐 + 命名规则."""
    issues: list[tuple[str, str]] = []
    fields = extract_header_fields(spec_md)
    for f in HEADER_FIELDS:
        if f not in fields or not fields[f]:
            issues.append(("FAIL", f"header 缺字段: {f}"))

    # strategy_code 必须 UPPER_SNAKE
    code = fields.get("strategy_code", "")
    if code and not re.fullmatch(r"[A-Z][A-Z0-9_]*", code):
        issues.append(("FAIL", f"strategy_code={code!r} 不符合 UPPER_SNAKE_CASE"))

    # version 必须 SemVer (x.y.z)
    ver = fields.get("version", "")
    if ver and not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][\w.]+)?", ver):
        issues.append(("FAIL", f"version={ver!r} 不符合 SemVer (x.y.z)"))

    # tags 4 必填取值合法
    for tag in ("category", "horizon", "asset", "turnover"):
        val = fields.get(tag, "")
        if val:
            # 取第一个反引号包裹的值或 `/` 列表的第一个
            first_val = val.split("/")[0].strip().strip("`")
            if first_val not in TAG_ENUMS[tag]:
                # SPEC 可能写多个候选 (e.g. "D/W/M/Q") — 检查是否全在合法集
                candidates = [v.strip().strip("`") for v in val.split("/")]
                # 过滤掉显然不是值的部分 (带空格的中文)
                candidates = [c for c in candidates if c and " " not in c and len(c) < 30]
                if candidates and not any(c in TAG_ENUMS[tag] for c in candidates):
                    issues.append(("FAIL",
                        f"tags.{tag}={val!r} 不在合法集 {sorted(TAG_ENUMS[tag])}"
                    ))
    return issues


def check_source_type_consistency(spec_md: str) -> list[tuple[str, str]]:
    """research_replication 必须有 文献ID + 来源报告; self_designed / tool_framework 不需要."""
    issues: list[tuple[str, str]] = []
    fields = extract_header_fields(spec_md)
    src_type = fields.get("来源类型", "")
    if not src_type:
        issues.append(("WARN", "未声明 '来源类型' (research_replication / self_designed / tool_framework)"))
        return issues
    if src_type not in SOURCE_TYPES:
        issues.append(("WARN", f"来源类型={src_type!r} 不在 {sorted(SOURCE_TYPES)}"))
    if src_type == "research_replication":
        if not fields.get("文献ID") or fields.get("文献ID", "").startswith("{"):
            issues.append(("FAIL", "research_replication 必须有 '文献ID' 字段 (非占位)"))
        if not fields.get("来源报告") or fields.get("来源报告", "").startswith("{"):
            issues.append(("FAIL", "research_replication 必须有 '来源报告' 字段 (非占位)"))
    return issues


def check_param_citations(spec_md: str) -> list[tuple[str, str]]:
    """§2 参数表每行需 📖 / [假设] 标注 (研报复现)."""
    issues: list[tuple[str, str]] = []
    fields = extract_header_fields(spec_md)
    if fields.get("来源类型") != "research_replication":
        return issues
    sec_re = re.compile(r"^#{1,3}\s*(§\s*)?2\s*[\.、]?\s*参数", re.MULTILINE)
    m_start = sec_re.search(spec_md)
    if not m_start:
        return issues
    sec_end_re = re.compile(r"^#{1,3}\s*(§\s*)?3", re.MULTILINE)
    m_end = sec_end_re.search(spec_md, m_start.end())
    section_text = spec_md[m_start.start():m_end.start() if m_end else len(spec_md)]
    # ★ 排除 §2.7+ 子节 (多策略声明等, 不需要 📖)
    m27 = re.search(r"^#{1,4}\s*(§\s*)?2\.7", section_text, re.MULTILINE)
    param_section = section_text[:m27.start()] if m27 else section_text
    # 找参数表行 (| `name` | ... |)
    table_rows = re.findall(r"^\|\s*`[^`]+`\s*\|[^\n]+\|[^\n]*$", param_section, re.MULTILINE)
    rows_without_cite = [r for r in table_rows if "📖" not in r and "[假设]" not in r]
    if rows_without_cite:
        issues.append(("WARN",
            f"§2 参数表 {len(rows_without_cite)} 行缺 📖/[假设] 标注 (研报复现模式应每行标)"
        ))
    return issues


def check_anchors_43(spec_md: str) -> list[tuple[str, str]]:
    """§4.3 中间锚点 ≥ 3 (研报复现)."""
    issues: list[tuple[str, str]] = []
    fields = extract_header_fields(spec_md)
    if fields.get("来源类型") != "research_replication":
        return issues
    sec_re = re.compile(r"^#{1,4}\s*(§\s*)?4\.3", re.MULTILINE)
    m_start = sec_re.search(spec_md)
    if not m_start:
        issues.append(("WARN", "缺 §4.3 中间验证锚点 (研报复现建议补)"))
        return issues
    m_end = re.search(r"^#{1,3}\s*(§\s*)?5", spec_md[m_start.end():], re.MULTILINE)
    end_pos = m_start.end() + m_end.start() if m_end else len(spec_md)
    section_text = spec_md[m_start.start():end_pos]
    anchors = re.findall(r"^\|\s*\*?\*?A\d+\*?\*?", section_text, re.MULTILINE)
    if len(anchors) < 3:
        issues.append(("WARN", f"§4.3 锚点仅 {len(anchors)} 条 (建议 ≥3)"))
    return issues


def check_forward_bias_list(spec_md: str) -> list[tuple[str, str]]:
    """§3 信号定义末尾的"前视清单"子段 ≥ 3 条.

    §6 独立前视章节已并入 §3 末尾, 在 §3 段内查找 "前视" 关键字子段 + ≥3 条 checklist.
    """
    issues: list[tuple[str, str]] = []
    sec_re = re.compile(r"^#{1,3}\s*(§\s*)?3\s*[\.、]?\s*信号定义", re.MULTILINE)
    m_start = sec_re.search(spec_md)
    if not m_start:
        return issues
    m_end = re.search(r"^#{1,3}\s*(§\s*)?4", spec_md[m_start.end():], re.MULTILINE)
    end_pos = m_start.end() + m_end.start() if m_end else len(spec_md)
    section_text = spec_md[m_start.start():end_pos]
    # 查 "前视清单" 子段标题或关键词
    fwd_re = re.compile(r"前视清?单|前视偏差|look.?ahead", re.IGNORECASE)
    if not fwd_re.search(section_text):
        issues.append(("FAIL", "§3 信号定义末尾未发现 '前视清单' 子段 (必填)"))
        return issues
    # 找 checklist 条目 (- [ ] / - [x])
    items = re.findall(r"^\s*-\s*\[", section_text, re.MULTILINE)
    if len(items) < 3:
        issues.append(("FAIL", f"§3 前视清单子段仅 {len(items)} 条 (必填 ≥3)"))
    return issues


def check_constraints_section(spec_md: str) -> list[tuple[str, str]]:
    """§6 BacktestConstraints 6 子项 + volume_limit_pct + slippage_bps 至少声明 mode."""
    issues: list[tuple[str, str]] = []
    sec_re = re.compile(r"^#{1,3}\s*(§\s*)?6\s*[\.、]?\s*回测约束", re.MULTILINE)
    m_start = sec_re.search(spec_md)
    if not m_start:
        return issues  # check_sections 已记
    m_end = re.search(r"^#{1,3}\s*(§\s*)?7", spec_md[m_start.end():], re.MULTILINE)
    end_pos = m_start.end() + m_end.start() if m_end else len(spec_md)
    section_text = spec_md[m_start.start():end_pos]

    # 6 个子配置 + 2 个标量 全部要出现 (允许是 mode: off; CamelCase 类名也算)
    missing_items: list[str] = []
    for canonical, aliases in CONSTRAINT_SUBITEMS.items():
        found = False
        for alias in aliases:
            if re.search(rf"\b{re.escape(alias)}\b", section_text):
                found = True
                break
        if not found:
            missing_items.append(canonical)
    if missing_items:
        issues.append(("FAIL",
            f"§6 缺约束子项: {missing_items} (BacktestConstraints 子项需全部声明, 即使是 mode: off)"
        ))

    # mode 取值合法性 (对 6 个子配置) — 用窗口取 sub 锚点附近 mode 值, 避免跨段误匹配
    for sub, valid_modes in CONSTRAINT_MODE_VALUES.items():
        anchor = _find_subitem_anchor(section_text, sub)
        if anchor < 0:
            continue  # 已在 missing_items 里
        window = section_text[anchor:anchor + 500]
        mode_m = re.search(r"mode[:：]\s*`?([a-z_]+)`?", window, re.IGNORECASE)
        if not mode_m:
            continue  # 未声明 mode (可能用类名声明但缺 mode 行 — 软问题暂不报)
        mode_val = mode_m.group(1).strip()
        if mode_val not in valid_modes:
            issues.append(("FAIL",
                f"§6 {sub}.mode={mode_val!r} 不在合法集 {sorted(valid_modes)}"
            ))
    return issues


def check_integration_section(spec_md: str) -> list[tuple[str, str]]:
    """§7 rqalpha 集成块必含 (handle_bar 频率 / 下单 API / run() 参数)."""
    issues: list[tuple[str, str]] = []
    sec_re = re.compile(r"^#{1,3}\s*(§\s*)?7\s*[\.、]?\s*rqalpha", re.MULTILINE)
    m_start = sec_re.search(spec_md)
    if not m_start:
        return issues
    # §7 是最后一节, 取到文件尾
    section_text = spec_md[m_start.start():]
    for pat, name in INTEGRATION_REQUIREMENTS:
        if not re.search(pat, section_text, re.IGNORECASE):
            issues.append(("FAIL", f"§7 缺 {name}"))
    return issues


def check_spec_dates(spec_md: str) -> list[tuple[str, str]]:
    """SPEC §2 存在时, 检查 start/end 日期能否被机器解析 (FAIL if both missing)."""
    issues: list[tuple[str, str]] = []
    if not re.search(r"^#{1,3}\s*(§\s*)?2\s*[\.、]?\s*参数", spec_md, re.MULTILINE):
        return issues

    def _find(keys: list[str]) -> str | None:
        for key in keys:
            pat = rf"`{re.escape(key)}`[^\n]*?(\d{{4}}-\d{{2}}-\d{{2}})"
            m = re.search(pat, spec_md)
            if m:
                return m.group(1)
            pat2 = rf"{re.escape(key)}\s*[:：]\s*(\d{{4}}-\d{{2}}-\d{{2}})"
            m = re.search(pat2, spec_md)
            if m:
                return m.group(1)
            pat3 = rf"\*\*{re.escape(key)}\*\*\s*[:：]\s*(\d{{4}}-\d{{2}}-\d{{2}})"
            m = re.search(pat3, spec_md)
            if m:
                return m.group(1)
        return None

    start = _find(["start_date", "start_date_repro", "复现起始", "复现开始", "回测起始"])
    end = _find(["end_date", "end_date_repro", "复现截止", "复现结束", "回测截止"])
    if start is None and end is None:
        issues.append(("FAIL", "SPEC 无法解析 start/end 日期 — 需 `start_date`/`回测起始` 等机器可读字段"))
    elif start is None:
        issues.append(("FAIL", f"SPEC 无法解析 start 日期 (end={end})"))
    elif end is None:
        issues.append(("FAIL", f"SPEC 无法解析 end 日期 (start={start})"))
    return issues


def check_matrix_references(spec_md: str) -> list[tuple[str, str]]:
    """§5 数据合约引用的 matrix 名能在 MatrixCatalog 找到 (软警告)."""
    issues: list[tuple[str, str]] = []
    try:
        from quant_core.data.adapter import MatrixCatalog
        cat = MatrixCatalog()
        existing: set[str] = set()
        for src in ("gild", "gogoal", "ricequant", "wind", "ifind", "mysteel", "manual"):
            try:
                existing |= set(cat.list_by_source(src))
            except Exception:
                pass
    except Exception as e:
        issues.append(("WARN", f"MatrixCatalog 不可用, 跳过 matrix 引用校验: {e}"))
        return issues

    matrix_pattern = re.compile(r"`(gild|gogoal|ricequant|wind|ifind|mysteel|manual)_[a-z0-9_]+`")
    refs = set(m.group(0).strip("`") for m in matrix_pattern.finditer(spec_md))
    missing = refs - existing
    if missing:
        issues.append(("WARN",
            f"§5 引用 {len(missing)} 个 matrix 不在 catalog (matrix-build 未跑): "
            f"{sorted(missing)[:3]}{'...' if len(missing) > 3 else ''}"
        ))
    return issues


# ---- main -----------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="策略 SPEC.md 结构合规校验")
    parser.add_argument("spec", help="SPEC.md 路径")
    parser.add_argument("--strict", action="store_true", help="WARN 也算失败")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    if not spec_path.is_absolute():
        spec_path = ROOT / spec_path
    if not spec_path.exists():
        print(f"❌ SPEC 不存在: {spec_path}", file=sys.stderr)
        sys.exit(1)

    spec_md = spec_path.read_text(encoding="utf-8")
    rel = spec_path.relative_to(ROOT) if spec_path.is_relative_to(ROOT) else spec_path
    print(f"=== validate_spec — {rel} ===")

    all_issues: list[tuple[str, str]] = []
    checks = [
        ("必填章节", check_sections),
        ("StrategyBase header 字段+命名+tags 取值", check_header),
        ("来源类型一致性", check_source_type_consistency),
        ("§2 参数表 📖 标注", check_param_citations),
        ("§4.3 锚点数量", check_anchors_43),
        ("§3 前视清单子段 ≥3", check_forward_bias_list),
        ("§6 回测约束 8 子项 + mode 合法", check_constraints_section),
        ("§7 rqalpha 集成块完整", check_integration_section),
        ("§2 日期可机器解析", check_spec_dates),
        ("§5 matrix 引用存在", check_matrix_references),
    ]
    print(f"\n=== 检查项 ({len(checks)} 类) ===")
    for name, fn in checks:
        issues = fn(spec_md)
        if not issues:
            print(f"  ✅ {name}")
        else:
            for sev, msg in issues:
                flag = "❌" if sev == "FAIL" else "⚠️"
                print(f"  {flag} {name}: {msg}")
            all_issues.extend(issues)

    fails = [i for i in all_issues if i[0] == "FAIL"]
    warns = [i for i in all_issues if i[0] == "WARN"]

    print(f"\n=== 校验结果 ===")
    print(f"  FAIL: {len(fails)}, WARN: {len(warns)}")
    if not all_issues:
        print(f"\n✅ PASS — 所有 {len(checks)} 类检查通过")
    elif not fails:
        print(f"\n⚠️  PASS_WITH_WARN — {len(warns)} 条 WARN 不阻塞")

    if fails:
        sys.exit(2)
    if warns and args.strict:
        sys.exit(2)
    if warns:
        sys.exit(3)
    sys.exit(0)


if __name__ == "__main__":
    main()
