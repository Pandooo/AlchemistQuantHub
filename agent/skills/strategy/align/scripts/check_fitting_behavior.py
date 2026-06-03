"""
agent/skills/strategy/align/scripts/check_fitting_behavior.py

参数拟合行为启发式扫描（Layer 3 辅助脚本）。

扫描目标:
  1. SPEC.md — 参数词汇表"来源页"是否为空；"假设/经验值/调参"等可疑话术
  2. 策略代码 (strategy/research/{user}/{name}/*.py) — 网格搜索/枚举扫描/假设性注释/可疑文件名
  3. SPEC 版本历史 — 变更记录中是否有"为匹配目标指标/调至 SR X"等拟合意图
  4. BACKTEST_REPORT.md 迭代记录 (full 模式, 若存在)

输出结构化 JSON, 每条发现含: kind / location / evidence / risk (高/中/低)

用法:
  python agent/skills/strategy/align/scripts/check_fitting_behavior.py strategy/research/{user}/{name}
  python agent/skills/strategy/align/scripts/check_fitting_behavior.py strategy/research/{user}/{name} --json
  python agent/skills/strategy/align/scripts/check_fitting_behavior.py strategy/research/{user}/{name} --round r3
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

# ── 可疑模式库 ─────────────────────────────────────────────────────────────

# 代码中的网格/扫描类 API (高风险 — 除非原文明确有样本内优化)
# 说明: 故意不把 `for ... in range(...)` 纳入, 避免把年度循环/时间迭代误报为参数扫描。
GRID_SCAN_PATTERNS = [
    (r"\bitertools\.product\b", "itertools.product"),
    (r"\bGridSearchCV\b", "sklearn GridSearchCV"),
    (r"\bRandomizedSearchCV\b", "sklearn RandomizedSearchCV"),
    (r"\bParameterGrid\b", "sklearn ParameterGrid"),
    (r"\boptuna\b", "optuna 超参搜索"),
    (r"\bhyperopt\b", "hyperopt 超参搜索"),
    (r"\bray\.tune\b", "ray.tune 超参搜索"),
    (r"\bbayes(?:_opt|ianOptimization)\b", "bayesian optimization"),
    (r"\bgrid[_\-]search\b", "grid_search 自定义"),
    (r"\bparam[_\-]sweep\b", "param_sweep 自定义"),
    (r"\bhparam[_\-]search\b", "hparam_search 自定义"),
    # 明确的参数枚举: for X in np.linspace / np.arange / [列表]
    (r"for\s+\w+\s+in\s+(?:np\.linspace|np\.arange)\s*\(", "for-loop + linspace/arange 枚举参数"),
    (r"for\s+\w+\s+in\s+\[[^\]]*(?:,\s*[^\]]+){2,}\]", "for-loop + 多元素字面量列表枚举参数"),
]

# 假设性调参注释 (中风险 — 必须有原文支撑, 否则升高风险)
# 说明: "调整/调优"等词在金融语境中泛用(如"波动率调整"), 故这里要求与 "参数/阈值/窗口" 等同线共现,
#       避免把"因子调整"之类的正常术语误判为拟合。
SUSPECT_COMMENT_PATTERNS = [
    (r"#\s*(?:假设|先用|暂用|暂定|试试|猜测|拍脑袋)(?:是|为|用|取)?\s*[:：]?\s*\S", "假设性取值注释"),
    (r"#[^#\n]*(?:经验值|拍脑袋|magic\s*number|魔数)", "经验值/魔数注释"),
    (r"#[^#\n]*(?:tune|tuned|tuning|手动调参|人工调参|调参)\b", "显式调参注释"),
    (r"#\s*TODO[^\n]*(?:tune|tuning|调参|优化参数|参数优化)", "待调参 TODO"),
    (r"#[^#\n]*(?:为(?:了)?匹配|为对齐|为达到|以匹配|以达到|以对齐)[^\n]*(?:原文|论文|报告|目标|基准|benchmark)", "目标导向调整注释"),
    (r"#[^#\n]*(?:Sharpe|SR|IC|IR|Calmar|夏普|信息比率|收益率|回撤)[^\n]*(?:提升|达标|对齐|匹配|接近|调到|调至|调整到|调整为|改到|改为)", "指标导向调整注释"),
    (r"#[^#\n]*(?:过拟合|overfit|fit\s+to\s+(?:paper|target|bench))", "直陈过拟合/目标拟合"),
]

# 可疑文件名 (高风险 — 非 archive 前不应留在策略目录)
SUSPECT_FILENAMES = [
    r"tune\.py$",
    r"tuning\.py$",
    r"sweep\.py$",
    r"grid[_\-]?search\.py$",
    r"optimi[sz]e\.py$",
    r"calibrate\.py$",
    r"calibration\.py$",
    r"hparam\.py$",
    r"hyperopt\.py$",
    r"fit[_\-]?params?\.py$",
]

ANALYSIS_ONLY_FILENAMES = {
    "diagnostics.py",
}

# SPEC 版本历史中的可疑拟合意图话术
SPEC_VERSION_SUSPECT_PATTERNS = [
    (r"为匹配.*(?:目标|基准|论文|原文|报告)", "版本记录声明为匹配目标"),
    (r"调(?:整|大|小|到).*(?:达到|匹配|接近).*(?:Sharpe|SR|IC|收益|夏普)", "版本记录声明为调整到指标"),
    (r"(?:参数|lookback|窗口|阈值).*(?:调|改).*(?:使|让|以)", "版本记录声明调参以某目的"),
    (r"过拟合|overfit|fit to.*(?:bench|target|paper)", "版本记录直接提及过拟合"),
]

# SPEC 参数词汇表中"来源页"的可疑填写值
SPEC_SOURCE_PAGE_SUSPECT = [
    r"^自(?:研|创|定)",
    r"^经验(?:值)?$",
    r"^自己",
    r"^-{1,3}$",
    r"^N/?A$",
    r"^无$",
    r"^暂(?:无|定)",
    r"^猜测",
    r"^拍",
]


def scan_file_for_patterns(path: Path, patterns: list[tuple[str, str]], kind_prefix: str) -> list[dict]:
    """在单个文件中扫描给定模式列表, 返回命中列表。"""
    findings = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return findings

    for lineno, line in enumerate(text.splitlines(), start=1):
        for pat, label in patterns:
            if re.search(pat, line, re.IGNORECASE):
                findings.append(
                    {
                        "kind": f"{kind_prefix}:{label}",
                        "location": f"{path}:{lineno}",
                        "evidence": line.strip()[:200],
                        "risk": "高" if kind_prefix == "grid_scan" else "中",
                    }
                )
    return findings


def should_skip_code_file(path: Path) -> bool:
    path_str = str(path)
    if any(skip in path_str for skip in ["__pycache__", ".ipynb_checkpoints", "/rounds/"]):
        return True
    return path.name in ANALYSIS_ONLY_FILENAMES


def scan_suspect_filenames(research_dir: Path) -> list[dict]:
    """扫描目录下是否有可疑命名的脚本文件。"""
    findings = []
    for path in research_dir.rglob("*.py"):
        if should_skip_code_file(path):
            continue
        for pat in SUSPECT_FILENAMES:
            if re.search(pat, path.name, re.IGNORECASE):
                findings.append(
                    {
                        "kind": f"suspect_file:{path.name}",
                        "location": str(path),
                        "evidence": f"文件名命中拟合类 pattern: {pat}",
                        "risk": "高",
                    }
                )
                break
    return findings


def scan_spec_param_sources(spec_path: Path) -> list[dict]:
    """扫描 SPEC 参数词汇表, 检查每个参数是否有合法的"来源页"标注。"""
    findings = []
    if not spec_path.exists():
        return findings

    text = spec_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    # 定位参数词汇表章节
    in_section = False
    section_lines = []
    section_start = 0
    for idx, line in enumerate(lines):
        if re.match(r"^#{1,3}\s*.*参数词汇表", line, re.IGNORECASE):
            in_section = True
            section_start = idx
            continue
        if in_section and re.match(r"^#{1,3}\s", line):
            break
        if in_section:
            section_lines.append((idx, line))

    if not section_lines:
        return findings

    # 解析 Markdown 表格, 寻找"来源页/来源/出处"列
    table_rows = [(idx, l) for idx, l in section_lines if l.strip().startswith("|")]
    if len(table_rows) < 2:
        return findings

    header_idx, header_line = table_rows[0]
    headers = [h.strip() for h in header_line.split("|") if h.strip()]
    source_col = None
    for i, h in enumerate(headers):
        if re.search(r"来源|出处|页码|source|page", h, re.IGNORECASE):
            source_col = i
            break

    if source_col is None:
        findings.append(
            {
                "kind": "spec_params:missing_source_column",
                "location": f"{spec_path}:{header_idx + 1}",
                "evidence": f"参数词汇表表头 {headers} 未发现'来源页'列, 无法追溯参数出处",
                "risk": "高",
            }
        )
        return findings

    # 逐行扫描数据行
    for row_idx, row_line in table_rows[2:]:  # 跳过表头 + 分隔行
        if re.match(r"^\|[\s\-:]+\|$", row_line.strip()):
            continue
        cells = [c.strip() for c in row_line.split("|") if c.strip()]
        if len(cells) <= source_col:
            continue
        param_name = cells[0] if cells else "?"
        source_val = cells[source_col]

        if not source_val:
            findings.append(
                {
                    "kind": "spec_params:empty_source",
                    "location": f"{spec_path}:{row_idx + 1}",
                    "evidence": f"参数 '{param_name}' 的来源页为空",
                    "risk": "高",
                }
            )
            continue

        for pat in SPEC_SOURCE_PAGE_SUSPECT:
            if re.search(pat, source_val, re.IGNORECASE):
                findings.append(
                    {
                        "kind": "spec_params:suspect_source",
                        "location": f"{spec_path}:{row_idx + 1}",
                        "evidence": f"参数 '{param_name}' 来源页 = '{source_val}' (疑似自研/经验值)",
                        "risk": "高",
                    }
                )
                break

    return findings


def scan_spec_version_history(spec_path: Path) -> list[dict]:
    """扫描 SPEC 版本历史, 寻找拟合意图话术。"""
    findings = []
    if not spec_path.exists():
        return findings
    text = spec_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    in_section = False
    for idx, line in enumerate(lines):
        if re.match(r"^#{1,3}\s*.*(?:版本历史|变更记录|changelog)", line, re.IGNORECASE):
            in_section = True
            continue
        if in_section and re.match(r"^#{1,3}\s", line):
            in_section = False
        if not in_section:
            continue
        for pat, label in SPEC_VERSION_SUSPECT_PATTERNS:
            if re.search(pat, line, re.IGNORECASE):
                findings.append(
                    {
                        "kind": f"spec_version:{label}",
                        "location": f"{spec_path}:{idx + 1}",
                        "evidence": line.strip()[:200],
                        "risk": "高",
                    }
                )
    return findings


def scan_backtest_report_iterations(round_report: Path) -> list[dict]:
    """full 模式: 扫描 BACKTEST_REPORT.md 迭代章节, 寻找"调参以匹配原文"的记录。"""
    findings = []
    if not round_report.exists():
        return findings
    text = round_report.read_text(encoding="utf-8")
    for lineno, line in enumerate(text.splitlines(), start=1):
        for pat, label in SPEC_VERSION_SUSPECT_PATTERNS:
            if re.search(pat, line, re.IGNORECASE):
                findings.append(
                    {
                        "kind": f"backtest_report:{label}",
                        "location": f"{round_report}:{lineno}",
                        "evidence": line.strip()[:200],
                        "risk": "高",
                    }
                )
    return findings


def scan_code_tree(research_dir: Path) -> list[dict]:
    """对策略目录内所有 .py 文件扫描网格/假设性注释模式。"""
    findings = []
    for path in sorted(research_dir.rglob("*.py")):
        if should_skip_code_file(path):
            continue
        findings.extend(scan_file_for_patterns(path, GRID_SCAN_PATTERNS, "grid_scan"))
        findings.extend(scan_file_for_patterns(path, SUSPECT_COMMENT_PATTERNS, "suspect_comment"))
    return findings


def aggregate(research_dir: Path, round_id: str | None) -> dict:
    """聚合所有扫描结果。"""
    spec_path = research_dir / "SPEC.md"
    findings: list[dict] = []

    findings.extend(scan_spec_param_sources(spec_path))
    findings.extend(scan_spec_version_history(spec_path))
    findings.extend(scan_suspect_filenames(research_dir))
    findings.extend(scan_code_tree(research_dir))

    if round_id:
        report_path = research_dir / "rounds" / round_id / "BACKTEST_REPORT.md"
        findings.extend(scan_backtest_report_iterations(report_path))

    # 按风险排序
    risk_order = {"高": 0, "中": 1, "低": 2}
    findings.sort(key=lambda x: (risk_order.get(x["risk"], 9), x["kind"]))

    summary = {
        "total": len(findings),
        "by_risk": {},
        "by_kind": {},
    }
    for f in findings:
        summary["by_risk"][f["risk"]] = summary["by_risk"].get(f["risk"], 0) + 1
        head = f["kind"].split(":", 1)[0]
        summary["by_kind"][head] = summary["by_kind"].get(head, 0) + 1

    return {
        "research_dir": str(research_dir),
        "spec_path": str(spec_path),
        "round": round_id,
        "summary": summary,
        "findings": findings,
    }


def main():
    parser = argparse.ArgumentParser(
        description="参数拟合行为启发式扫描 (align Layer 3 辅助)"
    )
    parser.add_argument("research_dir", help="策略目录 (如 research/cn_eq/selection/huatai_crowding)")
    parser.add_argument("--round", default=None, help="可选, full 模式下的轮次 ID (如 r3)")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    args = parser.parse_args()

    research_dir = Path(args.research_dir).resolve()
    if not research_dir.is_dir():
        print(f"错误: 策略目录不存在: {research_dir}", file=sys.stderr)
        sys.exit(2)

    result = aggregate(research_dir, args.round)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    summary = result["summary"]
    print(f"扫描目录: {result['research_dir']}")
    print(f"SPEC 文件: {result['spec_path']}")
    if result["round"]:
        print(f"回测轮次: {result['round']}")
    print()
    print(f"发现条目: {summary['total']}")
    if summary["by_risk"]:
        risks = ", ".join(f"{k}={v}" for k, v in summary["by_risk"].items())
        print(f"风险分布: {risks}")
    if summary["by_kind"]:
        kinds = ", ".join(f"{k}={v}" for k, v in summary["by_kind"].items())
        print(f"类型分布: {kinds}")
    print()

    if not result["findings"]:
        print("✅ 未检测到明显的参数拟合行为信号")
        return

    print("详细发现 (按风险排序):")
    print("-" * 100)
    for f in result["findings"]:
        print(f"[{f['risk']}] {f['kind']}")
        print(f"      位置: {f['location']}")
        print(f"      证据: {f['evidence']}")
        print()

    print(
        "提示: 脚本输出为启发式信号, 每条发现需人工+subagent 结合原文判定, "
        "避免误伤合法的 SPEC 引用或用户授权的样本内优化。"
    )


if __name__ == "__main__":
    main()
