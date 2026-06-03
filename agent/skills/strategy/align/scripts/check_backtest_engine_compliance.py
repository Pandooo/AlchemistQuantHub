"""
agent/skills/strategy/align/scripts/check_backtest_engine_compliance.py

align 第 5 层检查 — 回测引擎合规性 + parity 验证.

两段:
1. **静态扫描** (BacktestEngineGuard): 扫策略 code/ 检查违规模式 (legacy BacktestRunner / 自写 nav 累乘)
2. **parity check** (可选): 用 RQAlphaPlusRunner 重跑当前策略, 与 archived nav.csv 比对 (容差 1bp)
   - 仅在策略已迁移到 unified 时跑 (signal/weight + price 文件齐全)
   - parity diff > 1bp 报警, > 100bp 视为 FAIL

输出:
- ALIGN_REPORT.md 追加"Layer 5: 回测引擎合规" 章节
- 返回 {"compliance_score": 0.0~1.0, "static_violations": int, "parity_check": dict|None}

调用:
    python agent/skills/strategy/align/scripts/check_backtest_engine_compliance.py \\
        --strategy-dir research/factor/foo \\
        --round r3 \\
        --report-path research/factor/foo/rounds/r3/ALIGN_REPORT.md
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import namedtuple
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

try:
    from quant_core.factor.ops.guard.backtest_engine_guard import scan_repo
except ModuleNotFoundError:  # guard was removed from quant_core; keep align usable.
    scan_repo = None


Violation = namedtuple("Violation", ["kind", "path", "line", "snippet"])


FALLBACK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("custom_nav_cumprod", re.compile(r"\.cumprod\(|np\.cumprod|numpy\.cumprod")),
    ("manual_portfolio_value", re.compile(r"\bportfolio_value\b|\btotal_value\b")),
    ("legacy_backtest_runner", re.compile(r"\bBacktestRunner\b")),
    ("direct_rqalpha_run", re.compile(r"\brun_func\b|\brun_file\b")),
    ("qlib_engine", re.compile(r"\bqlib\b")),
    ("direct_parquet_runtime_read", re.compile(r"pd\.read_parquet|read_parquet\(")),
)


def _fallback_scan_repo(root: Path, files: list[Path]) -> list[Violation]:
    violations: list[Violation] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = path.read_text(encoding="utf-8", errors="replace")
        for line_no, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            for kind, pattern in FALLBACK_PATTERNS:
                if pattern.search(line):
                    violations.append(
                        Violation(
                            kind=kind,
                            path=str(path.relative_to(root)),
                            line=line_no,
                            snippet=stripped[:160],
                        )
                    )
    return violations


def check_static_compliance(strategy_dir: Path) -> dict:
    """静态扫策略目录, 返回违规清单."""
    code_dirs = [strategy_dir / "exploration", strategy_dir / "code"]
    py_files = []
    for d in code_dirs:
        if d.exists():
            py_files.extend(d.rglob("*.py"))
    py_files = [
        p for p in py_files
        if p.name not in {"diagnostics.py"}
    ]
    if not py_files:
        return {"n_violations": 0, "files_scanned": 0, "violations": []}

    # 用 ROOT 作为 root 计算 rel path; scan_repo 接 files 列表
    if scan_repo is None:
        violations = _fallback_scan_repo(ROOT, py_files)
    else:
        violations = scan_repo(ROOT, files=py_files)
    # 该 strategy 下的违规 (frozen 用 .archive 区分, 这里通常都 active)
    by_kind = {}
    for v in violations:
        by_kind.setdefault(v.kind, []).append({"path": v.path, "line": v.line, "snippet": v.snippet})
    return {
        "n_violations": len(violations),
        "files_scanned": len(py_files),
        "by_kind": {k: len(vs) for k, vs in by_kind.items()},
        "details": by_kind,
    }


def check_engine_parity(strategy_dir: Path, round_dir: Path | None = None) -> dict | None:
    """
    parity check: 用 unified engine 重跑, 与 archived nav.csv 比对.

    需要的文件 (任一缺失返回 None, 跳过):
    - <round_dir>/signals.csv 或 weights.csv  (策略输出)
    - <round_dir>/prices.csv 或 strategy_dir 中可推断
    - <round_dir>/nav.csv  (旧引擎 archived 净值, 作为 ground truth)

    返回:
        None — 文件不齐, 跳过
        dict — {"diff_pct": float, "max_diff_bp": float, "status": "PASS"|"WARN"|"FAIL"}
    """
    if round_dir is None:
        return None

    nav_old = round_dir / "nav.csv"
    if not nav_old.exists():
        return None

    # 此处仅占位 — 实际 parity 需要 (weights, prices) 重跑 unified, 与 archived nav 对比
    # 实施完整 parity 需要每只策略提供 signal/weight CSV + price CSV 标准化输出格式
    # 当前大部分 archived 策略未提供, 先 stub 报告"parity_skipped: 无标准重跑入口"
    return {
        "status": "SKIPPED",
        "reason": "需要标准化的 weights.csv + prices.csv 输入, 当前策略归档未提供 (M3 后续标准化)",
        "archived_nav_path": str(nav_old.relative_to(ROOT)),
    }


def render_report_section(static: dict, parity: dict | None) -> str:
    L = ["", "## Layer 5: 回测引擎合规 (BacktestEngineGuard)", ""]
    n = static["n_violations"]
    if n == 0:
        L.append(f"✅ **合规** — 扫描 {static['files_scanned']} 个 .py 文件, 无违规")
    else:
        L.append(f"⚠️ **{n} 处违规** (扫描 {static['files_scanned']} 个文件):")
        for kind, cnt in sorted(static.get("by_kind", {}).items(), key=lambda x: -x[1]):
            L.append(f"- `{kind}`: {cnt} 处")
        L.append("")
        L.append("**前 10 处明细**:")
        L.append("| 类型 | 文件 | 行 | 片段 |")
        L.append("|---|---|---:|---|")
        cnt = 0
        for kind, items in static.get("details", {}).items():
            for item in items:
                if cnt >= 10:
                    break
                L.append(f"| `{kind}` | `{item['path']}` | {item['line']} | `{item['snippet']}` |")
                cnt += 1
            if cnt >= 10:
                break
        L.append("")
        L.append("**修复**: 迁移到 `quant_core.strategy.unified.RQAlphaPlusRunner` 主路径, 详见 `quant_core/factor/ops/engine/README.md`")

    L.append("")
    L.append("### Parity Check (vs archived nav)")
    if parity is None:
        L.append("- 未配置 — 缺 archived nav.csv 或未指定 round_dir")
    elif parity.get("status") == "SKIPPED":
        L.append(f"- ⏭ SKIPPED — {parity.get('reason')}")
        L.append(f"- archived nav: `{parity.get('archived_nav_path')}`")
    elif parity.get("status") == "PASS":
        L.append(f"- ✅ PASS — max_diff = {parity.get('max_diff_bp', 0):.2f} bp (容差 ≤ 1bp)")
    elif parity.get("status") == "WARN":
        L.append(f"- ⚠️ WARN — max_diff = {parity.get('max_diff_bp', 0):.2f} bp (1-100bp)")
    else:
        L.append(f"- ❌ FAIL — max_diff = {parity.get('max_diff_bp', 0):.2f} bp (> 100bp), 数值偏差超阈值")
    return "\n".join(L)


def main() -> int:
    parser = argparse.ArgumentParser(description="align Layer 5 — 回测引擎合规 + parity")
    parser.add_argument("--strategy-dir", required=True, type=Path, help="策略目录 (含 exploration/ 或 code/)")
    parser.add_argument("--round-dir", type=Path, default=None, help="某轮次 round 目录 (含 nav.csv)")
    parser.add_argument("--report-path", type=Path, default=None, help="ALIGN_REPORT.md 路径 (追加章节)")
    parser.add_argument("--json", action="store_true", help="JSON 输出代替 markdown")
    args = parser.parse_args()

    static = check_static_compliance(args.strategy_dir.resolve())
    parity = check_engine_parity(args.strategy_dir.resolve(), args.round_dir.resolve() if args.round_dir else None)

    if args.json:
        print(json.dumps({"static": static, "parity": parity}, ensure_ascii=False, indent=2))
    else:
        section = render_report_section(static, parity)
        if args.report_path:
            args.report_path.parent.mkdir(parents=True, exist_ok=True)
            existing = args.report_path.read_text(encoding="utf-8") if args.report_path.exists() else ""
            args.report_path.write_text(existing + section + "\n", encoding="utf-8")
            print(f"已追加 Layer 5 章节: {args.report_path}")
        else:
            print(section)

    return 0


if __name__ == "__main__":
    sys.exit(main())
