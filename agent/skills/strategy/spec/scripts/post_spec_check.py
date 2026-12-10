#!/usr/bin/env python3
"""post_spec_check.py — 策略 SPEC.md §4.1 强制回检

参考 agent/skills/factor/spec/scripts/post_spec_check.py 范式; 针对策略 SPEC 适配:
- SPEC.9 预期指标改用策略口径 (sharpe / maxdd / turnover / annualized_return)
- 前视清单覆盖检查改用策略场景 (T+1 持仓 / 调仓边界 / 未来收益), 走 SPEC.10
- SPEC.6 BacktestConstraints mode 合法性深检
- SPEC.7 rqalpha 集成 API 合法性 (现场 import rqalpha.apis 验证)

★ 编号体系 (2026-05-24 严格化):
  SPEC.md 章节使用**纯整数顶级编号** (`## N` 或 `## N. <标题>`, N 从 1 起),
  **无任何前缀** (无 `§`, 无 `SPEC.` 前缀). 引用时在 SKILL.md / 其他文档中写 `SPEC.N`,
  但 SPEC.md 自身章节标题就是纯整数. 本脚本**只**认这种格式.

检查项 (10 类):
  1. SPEC.1 来源 关键章节摘录 (研报复现): 至少 3 条, 含页码
  2. SPEC.3 参数表 vs SPEC.4 信号定义: 参数名跨章节一致
  3. SPEC.9 预期指标范围 (sharpe / maxdd / turnover / annualized_return)
  4. SPEC.9 中间锚点: 每条带原文页码
  5. SPEC.5 数据合约 vs SPEC.4 信号定义: 引用的字段在 SPEC.5 全部列出
  6. SPEC.10 前视清单 ≥ 3 + 覆盖典型场景 (T+1 持仓 / 调仓时点 / 未来收益)
  7. SPEC.1 暂停/废弃状态一致
  8. SPEC.5 字段语义 Task C 验证 (含切片字段时)
  9. SPEC.6 约束子项 mode 合法 + 选 matrix 模式时字段非空
 10. SPEC.7 rqalpha API 合法性 (下单 API 现场 import 验证)

用法:
    .venv/bin/python3 agent/skills/strategy/spec/scripts/post_spec_check.py \\
        strategy/{user}/{category}/{name}/SPEC.md

退出码: 0=PASS / 1=路径错 / 2=FAIL / 3=PASS_WITH_WARN
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]  # 源位置 agent/skills/strategy/spec/scripts/x.py → AQH root (注: plugins 下是 symlink, resolve 跟随到源)
sys.path.insert(0, str(ROOT))


def section_pattern(section_num: int, title_re: str) -> str:
    """章节标题正则 — 只认 SPEC.md 实际格式: `## N` 或 `## N. <title>` (纯整数顶级)."""
    return rf"^#{{1,3}}\s*{section_num}\s*[\.、]?\s+{title_re}"


def extract_section(spec_md: str, section_num: int, title_re: str) -> str | None:
    """提取章节文本 [start, end) — 到下一个同级 / 上级 markdown 标题之前."""
    pattern = re.compile(section_pattern(section_num, title_re), re.MULTILINE)
    m_start = pattern.search(spec_md)
    if not m_start:
        return None
    rest = spec_md[m_start.end():]
    m_end = re.search(r"^#{1,2}\s+", rest, re.MULTILINE)
    return (
        spec_md[m_start.start():m_start.end() + m_end.start()]
        if m_end
        else spec_md[m_start.start():]
    )


def get_source_type(spec_md: str) -> str:
    m = re.search(r"\*\*来源类型\*\*\s*[:：]\s*`?([a-z_]+)", spec_md)
    return m.group(1).strip() if m else ""


# ---- check #1: SPEC.1 摘录 -----------------------------------------
def check_source_excerpts(spec_md: str) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    if get_source_type(spec_md) != "research_replication":
        return issues
    sec = extract_section(spec_md, 1, "来源")
    if not sec:
        return [("WARN", "SPEC.1 来源章节未提取")]
    excerpts = re.findall(r"-\s*(?:第)?p?(\d+)\s*[页]?\s*[（\(](?:§|表|图)", sec, re.MULTILINE)
    if len(excerpts) < 3:
        issues.append(("WARN", f"SPEC.1 关键章节摘录仅 {len(excerpts)} 条 (研报复现建议 ≥3)"))
    return issues


# ---- check #2: SPEC.3 ↔ SPEC.4 参数跨章节一致 ----------------------
def check_param_cross_consistency(spec_md: str) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    sec_3 = extract_section(spec_md, 3, "参数")
    sec_4 = extract_section(spec_md, 4, "信号定义")
    if not sec_3 or not sec_4:
        return issues
    params_3 = set(re.findall(r"\|\s*`([a-zA-Z_][a-zA-Z0-9_]*)`\s*\|", sec_3))
    params_4 = set(re.findall(r"`([a-zA-Z_][a-zA-Z0-9_]+)`", sec_4))
    # 过滤代码常见词 + rqalpha API + context 字段
    common_excludes = {
        "data", "self", "pd", "np", "context", "bar_dict",
        "order_percent", "order_value", "order_shares",
        "order_target_percent", "order_target_value", "order_target_portfolio",
        "history_bars", "get_position", "get_positions",
        "before_trading", "after_trading", "handle_bar", "handle_tick", "open_auction",
        "scheduler", "logger", "init",
    }
    undefined = params_4 - params_3 - common_excludes
    likely_params = {
        p for p in undefined
        if "_" in p and len(p) > 5
        and not p.startswith(("con_", "eps_", "order_"))
    }
    if likely_params and len(params_3) >= 3:
        issues.append(("WARN", f"SPEC.4 疑似引用 SPEC.3 未定义参数: {sorted(likely_params)[:5]}"))
    return issues


# ---- check #3: SPEC.9 预期指标范围 ---------------------------------
def check_expected_metrics(spec_md: str) -> list[tuple[str, str]]:
    """策略口径: sharpe [0,5] / maxdd [0,1] / turnover [0,20] / annualized_return [-0.5,1.0]."""
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, 9, "回测(?:区间|预期)")
    if not sec:
        return issues

    # sharpe / 夏普
    for m in re.finditer(r"(?:Sharpe|夏普)[^\n]*?(\d+\.?\d*)\s*[~～\-到]\s*(\d+\.?\d*)", sec):
        low, high = float(m.group(1)), float(m.group(2))
        if low > 5 or high > 5:
            issues.append(("WARN", f"SPEC.9 Sharpe 区间 [{low}, {high}] 上界 >5 异常高"))
        if low < 0:
            issues.append(("WARN", f"SPEC.9 Sharpe 下界 {low} <0 (策略一般不为负)"))

    # max drawdown / 最大回撤
    for m in re.finditer(
        r"(?:max\s*drawdown|最大回撤|maxdd)[^\n]*?(\d+\.?\d*)\s*%?\s*[~～\-到]\s*(\d+\.?\d*)\s*%?",
        sec, re.IGNORECASE,
    ):
        low, high = float(m.group(1)), float(m.group(2))
        # 百分数判断
        if max(low, high) > 1.5:
            # 当作百分数 (>1.5 不可能是小数)
            if high > 80:
                issues.append(("WARN", f"SPEC.9 最大回撤 [{low}, {high}]% 上界 >80% 极端"))
        else:
            # 当作小数
            if high > 0.8:
                issues.append(("WARN", f"SPEC.9 最大回撤 [{low}, {high}] 上界 >0.8 极端"))

    # turnover / 换手率 (年化倍数; >20 极高)
    for m in re.finditer(r"(?:turnover|换手率?)[^\n]*?(\d+\.?\d*)\s*[~～\-到]\s*(\d+\.?\d*)", sec):
        low, high = float(m.group(1)), float(m.group(2))
        if high > 50:
            issues.append(("WARN", f"SPEC.9 换手率 [{low}, {high}] 上界 >50 高于现实"))

    # 年化收益
    for m in re.finditer(
        r"(?:annualized|年化收益|年化回报)[^\n]*?([\-]?\d+\.?\d*)\s*%?\s*[~～\-到]\s*([\-]?\d+\.?\d*)\s*%?",
        sec, re.IGNORECASE,
    ):
        low, high = float(m.group(1)), float(m.group(2))
        # 百分数判断
        if max(abs(low), abs(high)) > 2.0:
            if high > 100:
                issues.append(("WARN", f"SPEC.9 年化收益 [{low}, {high}]% 上界 >100% 不现实"))
        else:
            if high > 1.0:
                issues.append(("WARN", f"SPEC.9 年化收益 [{low}, {high}] 上界 >1.0 不现实"))
    return issues


# ---- check #4: SPEC.9 锚点带页码 -----------------------------------
def check_anchors_have_page_ref(spec_md: str) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, 9, "回测(?:区间|预期)")
    if not sec:
        return issues
    anchor_rows = re.findall(r"^\|\s*\*?\*?A\d+\*?\*?\s*\|([^\n]+)", sec, re.MULTILINE)
    missing_page = [r for r in anchor_rows if not re.search(r"p\s*\d+|📖|表\s*\d+", r)]
    if missing_page:
        issues.append(("WARN", f"SPEC.9 锚点 {len(missing_page)} 条缺原文页码/表号引用"))
    return issues


# ---- check #5: SPEC.5 ↔ SPEC.4 数据合约一致 ------------------------
def check_data_contract_vs_signal(spec_md: str) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    sec_5 = extract_section(spec_md, 5, "数据合约")
    sec_4 = extract_section(spec_md, 4, "信号定义")
    if not sec_5 or not sec_4:
        return issues
    matrix_5 = set(
        m.group(0).strip("`")
        for m in re.finditer(r"`(gild|gogoal|ricequant|wind|ifind|mysteel)_[a-z0-9_]+`", sec_5)
    )
    matrix_4 = set(
        m.group(0).strip("`")
        for m in re.finditer(r"`(gild|gogoal|ricequant|wind|ifind|mysteel)_[a-z0-9_]+`", sec_4)
    )
    declared_unused = matrix_5 - matrix_4
    if declared_unused:
        issues.append(("WARN",
            f"SPEC.5 声明的 {len(declared_unused)} 个 matrix 在 SPEC.4 信号定义未引用 (可能冗余): "
            f"{sorted(declared_unused)[:3]}"
        ))
    return issues


# ---- check #6: SPEC.10 前视清单覆盖 (策略口径) ---------------------
def check_forward_bias_coverage(spec_md: str) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, 10, "前视")
    if not sec:
        issues.append(("FAIL", "未发现 SPEC.10 前视偏差清单章节"))
        return issues
    items_count = len(re.findall(r"^\s*-\s*\[", sec, re.MULTILINE))
    if not items_count:
        # 兜底: markdown 表格列出前视点
        items_count = len(re.findall(r"^\|\s*\d+\s*\|", sec, re.MULTILINE))
    if items_count < 3:
        issues.append(("FAIL", f"SPEC.10 前视清单仅 {items_count} 条 (典型场景应 ≥3)"))

    expected_topics = {
        r"t\s*\+\s*1|T\+1|次日|持仓时序": "T+1 持仓时序",
        r"调仓|rebal|信号日|signal.day": "调仓时点 / 信号日定义",
        r"未来|future|next|t\+1\s*收益|前视|look.ahead": "未来收益对齐 / 前视防御",
    }
    missing_topics = []
    for pat, topic in expected_topics.items():
        if not re.search(pat, sec, re.IGNORECASE):
            missing_topics.append(topic)
    if missing_topics:
        issues.append(("WARN", f"SPEC.10 前视清单未覆盖典型场景: {missing_topics}"))
    return issues


# ---- check #7: SPEC.1 暂停/废弃一致 -------------------------------
def check_paused_abandoned_consistency(spec_md: str) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    paused = re.search(r"\*\*暂停推进\*\*[:：]\s*`?(是|否|yes|no)`?", spec_md, re.IGNORECASE)
    abandoned = re.search(r"\*\*是否废弃\*\*[:：]\s*`?(是|否|yes|no)`?", spec_md, re.IGNORECASE)
    if paused and abandoned:
        p_val = paused.group(1).lower() in ("是", "yes")
        a_val = abandoned.group(1).lower() in ("是", "yes")
        if p_val and a_val:
            issues.append(("FAIL",
                "暂停推进 = 是 且 是否废弃 = 是 同时存在 (abandoned 优先, 应清空 paused)"
            ))
    return issues


# ---- check #8: SPEC.5 切片字段 Task C 语义验证 ---------------------
def check_semantic_sample_verification(spec_md: str) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    sec_5 = extract_section(spec_md, 5, "数据合约")
    if not sec_5:
        return issues
    slice_patterns = [
        r"con_year\s*[=∈]\s*[\w.]+",
        r"standard\s*=\s*\d+",
        r"enddate\.\s*month",
        r"\.dt\.month\s*=",
        r"ifperformed\s*[=∈]",
        r"s_est_yeartype\s*=",
    ]
    has_slice = any(re.search(p, sec_5, re.IGNORECASE) for p in slice_patterns)
    if not has_slice:
        return issues
    verification_keywords = ["Task C", "语义验证", "sample 验证", "字段语义验证", "切片逻辑推断"]
    has_verification = any(kw in spec_md for kw in verification_keywords)
    if not has_verification:
        issues.append(("WARN",
            "SPEC.5 数据合约含切片表达式但 SPEC 内未找到 Task C 语义验证记录. "
            "建议经 /auto-aliyun:aliyun-data-ops 与 /auto-aliyun:aliyun-db-readonly 做抽样语义验证 (详见 spec SKILL §1.6)"
        ))
    return issues


# ---- check #9: SPEC.6 BacktestConstraints mode 深检 ----------------
CONSTRAINT_MODE_VALUES = {
    "price_limit": {"off", "matrix", "derived"},
    "suspension": {"off", "matrix", "derived_zero_volume"},
    "st": {"off", "matrix"},
    "delist": {"off", "matrix"},
    "dividend": {"off", "matrix"},
    "split": {"off", "matrix"},
}

# 选 matrix 模式时必须提供的字段名 (在子项段落里出现 limit_up_field / field / matrix_name)
MATRIX_FIELDS_REQUIRED = {
    "price_limit": ["limit_up_field", "limit_down_field"],
    "suspension": ["field"],
    "st": ["field"],
    "delist": ["field"],
    "dividend": ["matrix_name"],
    "split": ["matrix_name"],
}


def _find_subitem_anchor(section_text: str, sub: str) -> int:
    """与 validate_spec 同款锚点定位: sub 前后必须是 boundary 字符, 避免 'st' 误匹配 'realistic'."""
    pat = re.compile(
        rf"(?:^|[\s\*\(\[`]){re.escape(sub)}(?=[\s\.,:：`\n]|$)",
        re.MULTILINE,
    )
    m = pat.search(section_text)
    return m.start() if m else -1


def check_constraints_deep(spec_md: str) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, 6, "回测约束")
    if not sec:
        return issues
    for sub, valid_modes in CONSTRAINT_MODE_VALUES.items():
        anchor = _find_subitem_anchor(sec, sub)
        if anchor < 0:
            continue  # 未声明 (validate_spec 已捕获)
        window = sec[anchor:anchor + 500]
        mode_m = re.search(r"mode[:：]\s*`?([a-z_]+)`?", window, re.IGNORECASE)
        if not mode_m:
            continue
        mode_val = mode_m.group(1).strip()
        if mode_val not in valid_modes:
            issues.append(("FAIL",
                f"SPEC.6 {sub}.mode={mode_val!r} 不在合法集 {sorted(valid_modes)}"
            ))
            continue
        if mode_val == "matrix":
            required_fields = MATRIX_FIELDS_REQUIRED.get(sub, [])
            for fld in required_fields:
                # 在 mode 行之后 600 字内找字段名 (含 `field` 之类的占位)
                after_mode = window[mode_m.end():mode_m.end() + 600]
                if not re.search(rf"\b{re.escape(fld)}\b", after_mode):
                    issues.append(("WARN",
                        f"SPEC.6 {sub}.mode=matrix 但未提供 {fld} 字段名"
                    ))
    return issues


# ---- check #10: SPEC.7 rqalpha API 合法性 --------------------------
def check_rqalpha_apis(spec_md: str) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    sec = extract_section(spec_md, 7, "rqalpha")
    if not sec:
        return issues
    # 抓 SPEC 中提到的 rqalpha.apis 候选名 (下单 / 数据 / scheduler 子项 等)
    api_pattern = re.compile(r"`?(order_[a-z_]+|history_bars|get_position(?:s)?|update_universe|subscribe|current_snapshot)`?")
    apis = set(m.group(1) for m in api_pattern.finditer(sec))
    if not apis:
        return issues
    try:
        import rqalpha.apis as _apis
    except ImportError:
        issues.append(("WARN", "rqalpha.apis 未安装, 跳过 API 合法性校验"))
        return issues
    invalid = [a for a in apis if not hasattr(_apis, a)]
    if invalid:
        issues.append(("FAIL", f"SPEC.7 引用了不存在的 rqalpha.apis 名: {sorted(invalid)}"))
    return issues


# ---- main -----------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="策略 SPEC.md §4.1 强制回检")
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
    print(f"=== post_spec_check — {rel} ===")

    all_issues: list[tuple[str, str]] = []
    checks = [
        ("SPEC.1 摘录数量+页码", check_source_excerpts),
        ("SPEC.3↔SPEC.4 参数跨章节一致", check_param_cross_consistency),
        ("SPEC.9 预期指标范围", check_expected_metrics),
        ("SPEC.9 锚点页码", check_anchors_have_page_ref),
        ("SPEC.5↔SPEC.4 数据合约一致", check_data_contract_vs_signal),
        ("SPEC.10 前视清单覆盖 (策略场景)", check_forward_bias_coverage),
        ("SPEC.1 暂停/废弃一致", check_paused_abandoned_consistency),
        ("SPEC.5 字段语义 Task C 验证", check_semantic_sample_verification),
        ("SPEC.6 BacktestConstraints mode 深检", check_constraints_deep),
        ("SPEC.7 rqalpha API 合法性", check_rqalpha_apis),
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

    print(f"\n=== 回检报告 ===")
    print(f"  FAIL: {len(fails)}, WARN: {len(warns)}")
    if not all_issues:
        print(f"\n✅ SPEC 回检 PASS — 所有 {len(checks)} 类检查通过")
    elif not fails:
        print(f"\n⚠️  SPEC 回检 PASS_WITH_WARN — {len(warns)} 条 WARN 不阻塞")

    if fails:
        sys.exit(2)
    if warns and args.strict:
        sys.exit(2)
    if warns:
        sys.exit(3)
    sys.exit(0)


if __name__ == "__main__":
    main()
