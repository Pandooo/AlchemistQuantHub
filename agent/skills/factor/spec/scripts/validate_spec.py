#!/usr/bin/env python3
"""validate_spec.py — SPEC.md 合规校验

参考 AAQ/skills/product-strategy/scripts/spec_validator.py 范式; 迁移到 AQH spec skill.

★ 编号体系 (2026-05-24 严格化):
  SPEC.md 章节使用**纯整数顶级编号** (`## N` 或 `## N. <标题>`, N 从 1 起),
  **无任何前缀** (无 `§`, 无 `SPEC.` 前缀). 引用时在 SKILL.md / 其他文档中写 `SPEC.N`,
  但 SPEC.md 自身章节标题就是纯整数. 本脚本**只**认这种格式.

  factor SPEC 9 章节 (规范见 factor/spec/SKILL.md §2.2):
    1 来源 / 2 经济逻辑 / 3 参数词汇表 / 4 因子定义 / 5 数据合约 /
    6 因子集声明 / 7 Backtest参数表 / 8 Backtest预期 / 9 前视偏差清单

校验项 (11 项):
  1. 必填章节存在 (SPEC.1 来源 / SPEC.2 经济逻辑 / SPEC.3 参数 / SPEC.4 因子定义 /
     SPEC.5 数据合约 / SPEC.7 Backtest参数表 / SPEC.8 Backtest预期 / SPEC.9 前视清单)
  2. BaseFactor 8 字段 header 完整 (factor_code/factor_name/author/version/category/market/frequency/description)
  3. 📖 标注完整性 (研报复现模式: 参数表每行需 📖 页码 或 [假设])
  4. SPEC.8 中间锚点 (研报复现必填, 至少 3 条 锚点 with 原文页码)
  5. SPEC.5 数据合约引用的 matrix 名能在 MatrixCatalog 找到 — 软警告
  6. SPEC.9 前视清单非空, 至少 3 条
  7. 来源类型 / 文献ID 一致性 (research_replication 必须有文献ID)
  8. 架构路径决策 (header 必含 architecture_path; multi_stage 触发 SPEC.6 因子集声明)
  9. SPEC.6 因子集声明 (factor.py 多 Factor 类 OR origin=matrix_derived → SPEC.6 必填)
  10. 历史依赖报告闭包 (主报告出现沿用/详见/参考等线索时, SPEC.1 必须有依赖报告表)
  11. SPEC.7 Backtest参数表包含 rebalance_period、显式复权/预处理/runtime 口径, 且不再把 horizons 当主参数

用法:
    .venv/bin/python3 agent/skills/factor/spec/scripts/validate_spec.py \\
        factor/research/{user}/{name}/SPEC.md \\
        [--strict]  # strict 模式: WARN 也算失败

退出码: 0=PASS / 1=SPEC 路径错 / 2=FAIL / 3=PASS_WITH_WARN
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]  # agent/skills/factor/<skill>/scripts/x.py → AQH root
sys.path.insert(0, str(ROOT))

# 复用 scaffold 的 header 提取与校验逻辑
sys.path.insert(0, str(ROOT / "agent/skills/factor/construct/scripts"))
from scaffold import REQUIRED_FIELDS, extract_header_fields, validate_fields  # noqa: E402

sys.path.insert(0, str(ROOT / "agent/skills/factor/backtest/scripts"))
from run_params_from_spec import parse_spec7_backtest_params  # noqa: E402
from quant_core.factor.backtest import (  # noqa: E402
    FactorScoreBacktestParams,
    INDUSTRY_SCHEME_FIELD_ALIASES,
)


def section_pattern(num: int, title_re: str) -> str:
    """构造章节标题正则 — 只认 SPEC.md 实际格式: `## N` 或 `## N. <title>` (纯整数顶级)."""
    return rf"^#{{1,3}}\s*{num}\s*[\.、]?\s+{title_re}"


FACTOR_DEFINITION_TITLE_RE = r"(?:因子定义|信号定义)"
BACKTEST_PARAM_TITLE_RE = r"(?:Backtest\s*参数|Backtest参数|回测参数)"
BACKTEST_EXPECT_TITLE_RE = r"(?:Backtest\s*预期|Backtest预期|回测预期|回测区间与预期|回测)"


# 必填章节
REQUIRED_SECTIONS = [
    (section_pattern(1, "来源"), "SPEC.1 来源"),
    (section_pattern(2, "经济逻辑"), "SPEC.2 经济逻辑"),
    (section_pattern(3, "参数"), "SPEC.3 参数词汇表"),
    (section_pattern(4, FACTOR_DEFINITION_TITLE_RE), "SPEC.4 因子定义"),
    (section_pattern(5, "数据合约"), "SPEC.5 数据合约"),
    (section_pattern(7, BACKTEST_PARAM_TITLE_RE), "SPEC.7 Backtest参数表"),
    (section_pattern(8, BACKTEST_EXPECT_TITLE_RE), "SPEC.8 Backtest预期"),
    (section_pattern(9, "前视"), "SPEC.9 前视偏差清单"),
]


def _spec7_values(spec_md: str, group: str = "backtest") -> dict[str, object]:
    parsed = parse_spec7_backtest_params(spec_md).get(group, {})
    return {name: item.get("value") for name, item in parsed.items()}


def _spec7_has_explicit_value(spec_md: str, name: str, group: str = "backtest") -> bool:
    parsed = parse_spec7_backtest_params(spec_md).get(group, {})
    if name not in parsed:
        return False
    raw = str(parsed[name].get("raw_value", parsed[name].get("value", ""))).strip().strip("`").lower()
    if " / " in raw or "..." in raw or "yyyy" in raw:
        return False
    return raw not in {"", "-", "—", "null", "nan", "未设置", "n/a"}


def find_section_text(spec_md: str, section_num: int, title_re: str) -> tuple[int, int] | None:
    """定位章节起止位置 [start, end). 返回 None 表示章节不存在."""
    pat = re.compile(section_pattern(section_num, title_re), re.MULTILINE)
    m_start = pat.search(spec_md)
    if not m_start:
        return None
    # 找下一个同级或上级 markdown 标题 (## 或 #)
    rest_start = m_start.end()
    m_end = re.search(r"^#{1,2}\s+", spec_md[rest_start:], re.MULTILINE)
    end = rest_start + m_end.start() if m_end else len(spec_md)
    return (m_start.start(), end)


def check_sections(spec_md: str) -> list[tuple[str, str]]:
    """返回缺失 section 列表 [(severity, msg)]."""
    issues: list[tuple[str, str]] = []
    for pattern, name in REQUIRED_SECTIONS:
        if not re.search(pattern, spec_md, re.MULTILINE):
            issues.append(("FAIL", f"缺章节: {name}"))
    return issues


def check_legacy_factor_definition_title(spec_md: str) -> list[tuple[str, str]]:
    """Temporarily accept legacy `信号定义`, but warn new SPECs to use `因子定义`."""
    match = re.search(section_pattern(4, "信号定义"), spec_md, re.MULTILINE)
    if match:
        return [("WARN", "SPEC.4 标题仍使用旧名 `信号定义`; 新模板应改为 `因子定义`")]
    return []


def check_header(spec_md: str) -> list[tuple[str, str]]:
    """复用 scaffold 校验逻辑."""
    fields = extract_header_fields(spec_md)
    errs = validate_fields(fields)
    return [("FAIL", e) for e in errs]


def check_source_type_consistency(spec_md: str) -> list[tuple[str, str]]:
    """research_replication 必须有 文献ID 和 来源报告; matrix_derived 不需要."""
    issues: list[tuple[str, str]] = []
    m = re.search(r"\*\*来源类型\*\*\s*[:：]\s*`?([a-z_]+)", spec_md)
    if not m:
        issues.append(("WARN", "未声明 '来源类型' (research_replication / matrix_derived)"))
        return issues
    src_type = m.group(1).strip()
    if src_type == "research_replication":
        if not re.search(r"\*\*文献ID\*\*\s*[:：]\s*`?(?!`)([^\s`{]+)", spec_md):
            issues.append(("FAIL", "research_replication 必须有 '文献ID' 字段"))
        if not re.search(r"\*\*来源报告\*\*\s*[:：]\s*`?(?!`)([^\s`{][^\n]+)", spec_md):
            issues.append(("FAIL", "research_replication 必须有 '来源报告' 字段"))
    return issues


def check_dependency_report_closure(spec_md: str) -> list[tuple[str, str]]:
    """Research reports that cite prior work must record dependency closure."""

    issues: list[tuple[str, str]] = []
    m = re.search(r"\*\*来源类型\*\*\s*[:：]\s*`?([a-z_]+)", spec_md)
    if not m or m.group(1).strip() != "research_replication":
        return issues
    dependency_hint = re.search(
        r"(沿用|详见|参考|参见|系列之|参数取自|方法来自|模型沿用|依赖报告)",
        spec_md,
    )
    if not dependency_hint:
        return issues
    span = find_section_text(spec_md, 1, "来源")
    section_text = spec_md[span[0]:span[1]] if span else spec_md
    if "blocked_by_dependency_report" in section_text:
        issues.append(("FAIL", "SPEC 标记 blocked_by_dependency_report, 不可进入 construct"))
        return issues
    if "依赖报告" not in section_text:
        issues.append(("FAIL", "检测到跨报告依赖线索, 但 SPEC.1 缺 '依赖报告' 表"))
        return issues
    if "doc_id" not in section_text and "文献ID" not in section_text:
        issues.append(("WARN", "SPEC.1 依赖报告表缺 doc_id/文献ID 列, 建议补齐文献池关联"))
    if "已读" not in section_text and "已读状态" not in section_text:
        issues.append(("WARN", "SPEC.1 依赖报告表缺已读状态, 建议标明依赖报告是否完成学习"))
    return issues


def check_anchor_citations(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.3 参数表每行必须有 📖 页码 或 [假设] 标注 (研报复现模式)."""
    issues: list[tuple[str, str]] = []
    span = find_section_text(spec_md, 3, "参数")
    if span is None:
        return issues
    section_text = spec_md[span[0]:span[1]]
    # 找参数表 (| `param` | ... | ... |) 行
    table_rows = re.findall(r"^\|\s*`[^`]+`\s*\|[^\n]+\|[^\n]*$", section_text, re.MULTILINE)
    rows_without_cite = [r for r in table_rows if "📖" not in r and "[假设]" not in r]
    if rows_without_cite:
        issues.append((
            "WARN",
            f"SPEC.3 参数表 {len(rows_without_cite)} 行缺 📖/[假设] 标注 (研报复现模式应每行标)",
        ))
    return issues


def check_anchors_in_spec_8(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.8 中间锚点至少 3 条 with 原文页码."""
    issues: list[tuple[str, str]] = []
    span = find_section_text(spec_md, 8, BACKTEST_EXPECT_TITLE_RE)
    if span is None:
        return issues  # 章节不存在, check_sections 已记
    section_text = spec_md[span[0]:span[1]]
    anchors = re.findall(r"^\|\s*\*?\*?A\d+\*?\*?", section_text, re.MULTILINE)
    if len(anchors) == 0:
        issues.append(("WARN", "SPEC.8 缺中间验证锚点表 (研报复现建议补)"))
    elif len(anchors) < 3:
        issues.append(("WARN", f"SPEC.8 中间锚点仅 {len(anchors)} 条 (建议 ≥3)"))
    return issues


def check_forward_bias_list(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.9 前视清单至少 3 条."""
    issues: list[tuple[str, str]] = []
    span = find_section_text(spec_md, 9, "前视")
    if span is None:
        return issues  # check_sections 已记
    section_text = spec_md[span[0]:span[1]]
    items = re.findall(r"^\s*-\s*\[", section_text, re.MULTILINE)
    if len(items) < 3:
        issues.append(("FAIL", f"SPEC.9 前视清单仅 {len(items)} 条 (必填 ≥3)"))
    return issues


def check_backtest_param_table(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.7 Backtest 参数表: rebalance_period 必须显式, legacy horizons 只能作为换算来源."""
    issues: list[tuple[str, str]] = []
    span = find_section_text(spec_md, 7, BACKTEST_PARAM_TITLE_RE)
    if span is None:
        return issues
    section_text = spec_md[span[0]:span[1]]
    has_table = bool(re.search(r"^\|.+\|$", section_text, re.MULTILINE))
    if not has_table:
        issues.append(("FAIL", "SPEC.7 Backtest参数表必须用 markdown 表格结构化声明参数"))
    if not re.search(r"`?rebalance_period`?", section_text):
        issues.append(("FAIL", "SPEC.7 Backtest参数表缺 `rebalance_period` (run_score_backtest 必填, 替代 legacy horizons)"))
    for group, name in (("score", "adj_factor_field"), ("backtest", "adj_factor_field")):
        if not _spec7_has_explicit_value(spec_md, name, group=group):
            issues.append((
                "FAIL",
                f"SPEC.7 `{group}.{name}` 必须显式写当前值; "
                "按原文写 matrix 名, 原文明确不复权则写 None, 禁止依赖默认复权字段",
            ))
    for name in ("winsorize_sigma", "standardize"):
        if not _spec7_has_explicit_value(spec_md, name):
            issues.append((
                "FAIL",
                f"SPEC.7 Backtest参数表缺 `{name}` 显式当前值; "
                "若 factor post_process 已处理, backtest 端也要写 None/none 作为显式 no-op",
            ))
    if re.search(r"`?horizons`?", section_text, re.IGNORECASE):
        if not re.search(r"legacy|兼容|换算|替代|来源", section_text, re.IGNORECASE):
            issues.append(("WARN", "SPEC.7 出现 legacy `horizons`; 应换算为 `rebalance_period`, horizons 只可作为来源说明"))
    useful_params = {
        "n_groups", "entry_lag", "direction", "benchmark", "benchmark_field", "universe",
        "winsorize_sigma", "standardize", "neutralize_industry", "industry_scheme",
        "industry_field", "min_listing_days", "exclude_st", "exclude_suspended",
        "exclude_untradeable", "close_field", "adj_factor_field",
    }
    present = {p for p in useful_params if re.search(rf"`?{re.escape(p)}`?", section_text)}
    if len(present) < 2:
        issues.append((
            "WARN",
            "SPEC.7 Backtest参数表除 rebalance_period 外声明过少; 建议显式写 n_groups / entry_lag / direction 等口径来源",
        ))
    runtime = parse_spec7_backtest_params(spec_md).get("runtime", {})
    mode = str(runtime.get("training_mode", {}).get("value") or "").lower()
    if mode:
        if mode not in {"none", "inference_only", "train_and_infer", "train_only"}:
            issues.append(("FAIL", f"SPEC.7 runtime.training_mode 非法: {mode}"))
        if mode == "inference_only" and not _spec7_has_explicit_value(spec_md, "artifact_inputs", group="runtime"):
            issues.append(("FAIL", "SPEC.7 runtime.training_mode=inference_only 时必须声明 artifact_inputs"))
    params = _spec7_values(spec_md)
    bt_param_names = set(FactorScoreBacktestParams.__dataclass_fields__)
    bt_params = {k: v for k, v in params.items() if k in bt_param_names}
    if "rebalance_period" in bt_params:
        try:
            FactorScoreBacktestParams(**bt_params).validate()
        except Exception as exc:  # noqa: BLE001
            issues.append(("FAIL", f"SPEC.7 FactorScoreBacktestParams 校验失败: {exc}"))
    return issues


def check_backtest_data_contract_links(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.7 启用的 backtest 数据字段应在 SPEC.5 数据合约或缺口表中出现."""
    issues: list[tuple[str, str]] = []
    sec_5_span = find_section_text(spec_md, 5, "数据合约")
    sec_7_span = find_section_text(spec_md, 7, BACKTEST_PARAM_TITLE_RE)
    if sec_5_span is None or sec_7_span is None:
        return issues
    sec_5 = spec_md[sec_5_span[0]:sec_5_span[1]]
    sec_7 = spec_md[sec_7_span[0]:sec_7_span[1]]
    params = _spec7_values(spec_md)
    if not params.get("rebalance_period"):
        return issues

    bt_param_names = set(FactorScoreBacktestParams.__dataclass_fields__)
    bt_params = {k: v for k, v in params.items() if k in bt_param_names}
    try:
        bt = FactorScoreBacktestParams(**bt_params)
    except Exception:
        return issues

    required_fields: dict[str, str] = {}
    if params.get("close_field") and bt.close_field:
        required_fields[bt.close_field] = "close_field"
    if "adj_factor_field" in params and bt.adj_factor_field:
        required_fields[bt.adj_factor_field] = "adj_factor_field"
    if bt.benchmark_field:
        required_fields[bt.benchmark_field] = "benchmark_field"
    if bt.exclude_untradeable and bt.tradeable_field:
        required_fields[bt.tradeable_field] = "exclude_untradeable/tradeable_field"
    if bt.exclude_st and bt.st_field:
        required_fields[bt.st_field] = "exclude_st/st_field"
    if bt.exclude_suspended and bt.suspended_field:
        required_fields[bt.suspended_field] = "exclude_suspended/suspended_field"
    if bt.min_listing_days is not None and bt.listed_date_field:
        required_fields[bt.listed_date_field] = "min_listing_days/listed_date_field"
    if bt.neutralize_industry:
        industry_field = bt.industry_field
        if not industry_field and bt.industry_scheme:
            industry_field = INDUSTRY_SCHEME_FIELD_ALIASES.get(str(bt.industry_scheme).lower(), str(bt.industry_scheme))
        if industry_field:
            required_fields[industry_field] = "neutralize_industry/industry_field"

    missing = [
        f"{field_name} ({reason})"
        for field_name, reason in required_fields.items()
        if field_name not in sec_5
    ]
    if missing:
        issues.append((
            "WARN",
            "SPEC.7 启用的 backtest 数据字段未在 SPEC.5 数据合约/缺口表中出现: "
            + ", ".join(missing[:6]),
        ))
    return issues


def check_architecture_decision(spec_md: str) -> list[tuple[str, str]]:
    """SKILL §1.3 框架选择: 验证 SPEC header 包含架构路径决策.

    multi_stage 触发 SPEC.6 因子集声明 (含 matrix_derived 子段).
    """
    issues: list[tuple[str, str]] = []
    m = re.search(
        r"\*\*架构路径\*\*\s*[:：]\s*`?(multi_stage|single_stage)`?",
        spec_md,
    )
    if not m:
        issues.append((
            "WARN",
            "SPEC header 缺 '架构路径' 字段 (应由 SKILL §1.3 框架选择填写: single_stage / multi_stage)",
        ))
        return issues

    arch = m.group(1)
    if arch == "multi_stage":
        if find_section_text(spec_md, 6, "因子集") is None:
            issues.append(("FAIL", "架构路径 = multi_stage 但缺 SPEC.6 因子集声明 (含 matrix_derived 子段)"))
    return issues


def check_factor_set_declaration(spec_md: str, spec_path: Path) -> list[tuple[str, str]]:
    """SPEC.6 因子集声明条件触发校验.

    触发: factor.py 内 ≥ 2 个 Factor 类 OR 存在 origin='matrix_derived' 类
    要求: SPEC.6 必填 + 每个 Factor 类在 SPEC.6 列出 + matrix_derived 类必须声明
    """
    issues: list[tuple[str, str]] = []
    # 找 factor.py (same dir / exploration/)
    factor_py_candidates = [
        spec_path.parent / "factor.py",
        spec_path.parent / "exploration" / "factor.py",
    ]
    factor_py = next((p for p in factor_py_candidates if p.exists()), None)
    if factor_py is None:
        return []  # 无 factor.py, 不触发

    factor_src = factor_py.read_text(encoding="utf-8")
    try:
        import ast
        tree = ast.parse(factor_src)
    except SyntaxError:
        issues.append(("WARN", "factor.py 解析失败, 跳过 SPEC.6 校验"))
        return issues

    factor_classes: list[tuple[str, str]] = []  # [(factor_code, origin)]
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        origin_val: str | None = None
        factor_code_val: str | None = None
        for stmt in node.body:
            if (isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)
                    and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, str)):
                if stmt.targets[0].id == "origin":
                    origin_val = stmt.value.value
                elif stmt.targets[0].id == "factor_code":
                    factor_code_val = stmt.value.value
        if factor_code_val:
            factor_classes.append((factor_code_val, origin_val or ""))

    multi_factor = len(factor_classes) >= 2
    matrix_derived_codes = [fc for fc, ori in factor_classes if ori == "matrix_derived"]

    if not (multi_factor or matrix_derived_codes):
        return []  # 单 Factor 类且非 matrix_derived, 不触发

    # 触发: 检查 SPEC.6 存在
    has_spec_6 = find_section_text(spec_md, 6, "因子集") is not None
    if not has_spec_6:
        trigger_reason = []
        if multi_factor:
            trigger_reason.append(f"{len(factor_classes)} 个 Factor 类")
        if matrix_derived_codes:
            trigger_reason.append(f"{len(matrix_derived_codes)} 个 matrix_derived")
        issues.append((
            "FAIL",
            f"factor.py 触发 SPEC.6 因子集声明 ({', '.join(trigger_reason)}), 但 SPEC 未声明 SPEC.6. "
            f"参 templates/multi_factor_declaration.md + templates/matrix_derived_declaration.md",
        ))
        return issues

    # 检查每个 factor_code 是否在 SPEC.6 中列出
    missing = [fc for fc, _ in factor_classes if fc not in spec_md]
    if missing:
        issues.append((
            "FAIL",
            f"SPEC.6 中缺以下 factor_code 声明: {missing[:5]}{'...' if len(missing) > 5 else ''}",
        ))
    return issues


def check_spec_dates(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.3 / SPEC.7 / SPEC.8 存在时, 检查 start/end 日期能否被机器解析 (FAIL if both missing)."""
    issues: list[tuple[str, str]] = []
    if find_section_text(spec_md, 3, "参数") is None and \
       find_section_text(spec_md, 7, BACKTEST_PARAM_TITLE_RE) is None and \
       find_section_text(spec_md, 8, BACKTEST_EXPECT_TITLE_RE) is None:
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

    start = _find(["start_date_repro", "start", "复现起始", "复现开始", "回测起始", "score_start"])
    end = _find(["end_date_repro", "end", "复现截止", "复现结束", "回测截止", "score_end"])
    if start is None and end is None:
        issues.append(("FAIL", "SPEC 无法解析 start/end 日期 — 需 `start_date_repro`/`回测起始` 等机器可读字段"))
    elif start is None:
        issues.append(("FAIL", f"SPEC 无法解析 start 日期 (end={end})"))
    elif end is None:
        issues.append(("FAIL", f"SPEC 无法解析 end 日期 (start={start})"))
    return issues


def check_matrix_references(spec_md: str) -> list[tuple[str, str]]:
    """SPEC.5 数据合约引用的 matrix 名能在 MatrixCatalog 找到 (软警告)."""
    issues: list[tuple[str, str]] = []
    try:
        from quant_core.data.adapter import MatrixCatalog
        cat = MatrixCatalog()
        existing = set(cat.list_by_source("gild")) | set(cat.list_by_source("gogoal")) | \
                   set(cat.list_by_source("ricequant")) | set(cat.list_by_source("wind")) | \
                   set(cat.list_by_source("ifind")) | set(cat.list_by_source("mysteel"))
    except Exception as e:
        issues.append(("WARN", f"MatrixCatalog 不可用, 跳过 matrix 引用校验: {e}"))
        return issues

    matrix_pattern = re.compile(r"`(gild|gogoal|ricequant|wind|ifind|mysteel|manual)_[a-z0-9_]+`")
    refs = set(m.group(0).strip("`") for m in matrix_pattern.finditer(spec_md))
    missing = refs - existing
    if missing:
        issues.append((
            "WARN",
            f"SPEC.5 引用 {len(missing)} 个 matrix 不在 catalog (matrix-build 未跑): "
            f"{sorted(missing)[:3]}{'...' if len(missing) > 3 else ''}",
        ))
    return issues


def main() -> None:
    parser = argparse.ArgumentParser(description="SPEC.md 合规校验")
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
    rel_path = spec_path.relative_to(ROOT) if spec_path.is_relative_to(ROOT) else spec_path
    print(f"=== validate_spec — {rel_path} ===")

    all_issues: list[tuple[str, str]] = []
    all_issues.extend(check_sections(spec_md))
    all_issues.extend(check_legacy_factor_definition_title(spec_md))
    all_issues.extend(check_header(spec_md))
    all_issues.extend(check_source_type_consistency(spec_md))
    all_issues.extend(check_dependency_report_closure(spec_md))
    all_issues.extend(check_anchor_citations(spec_md))
    all_issues.extend(check_anchors_in_spec_8(spec_md))
    all_issues.extend(check_backtest_param_table(spec_md))
    all_issues.extend(check_backtest_data_contract_links(spec_md))
    all_issues.extend(check_forward_bias_list(spec_md))
    all_issues.extend(check_spec_dates(spec_md))
    all_issues.extend(check_matrix_references(spec_md))
    all_issues.extend(check_architecture_decision(spec_md))
    all_issues.extend(check_factor_set_declaration(spec_md, spec_path))

    fails = [i for i in all_issues if i[0] == "FAIL"]
    warns = [i for i in all_issues if i[0] == "WARN"]

    print(f"\n=== 校验结果 ===")
    if fails:
        print(f"❌ FAIL ({len(fails)}):")
        for _, msg in fails:
            print(f"  - {msg}")
    if warns:
        print(f"⚠️  WARN ({len(warns)}):")
        for _, msg in warns:
            print(f"  - {msg}")
    if not all_issues:
        print(f"✅ PASS — 所有校验通过")

    if fails:
        sys.exit(2)
    if warns and args.strict:
        sys.exit(2)
    if warns:
        sys.exit(3)
    sys.exit(0)


if __name__ == "__main__":
    main()
