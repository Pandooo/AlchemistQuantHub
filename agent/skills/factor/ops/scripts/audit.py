#!/usr/bin/env python3
"""audit.py — 算子库审计工具 (P8: 算子=公式 markdown, 偶有代码组件毕业)

定期扫描 quant_core/factor/ops/ 以防止算子膨胀/语义漂移, 输出审计报告供 agent/用户 review。
审计本身**不修改任何代码**, 后续改造通过 merge/update/delete/formula-update 模式执行。

三个审计维度 (--scope):

  algorithms  代码组件 (例外形态) 同类检测 — 找出名称/参数/docstring/AST 高相似度的函数对,
              建议无损合并 (update 扩展兼容两者, 或 delete 冗余者). AQH 中代码组件极少,
              本维度通常仅扫几个高门槛毕业的算子 (BrinsonBHB / CovEstimator 等).

  semantics   代码组件计算语义通用性 — 扫描每个公共函数是否存在:
              硬编码频率/策略名/品种名, rolling 未暴露 min_periods, 缺失 version, 参数爆炸.

  formulas    ★ 主审计维度 — 扫描 quant_core/factor/ops/operators/*.md, 检测:
              canonical 冲突, 别名重叠, 变体无决策锚点, 失效关联组件,
              ★ 简单 pandas 调参嫌疑 (pandas 等价 ≤ 3 行 + sources 缺失) — SKILL §6.1 防膨胀.

用法:
    python agent/skills/factor/ops/scripts/audit.py                 # --scope all, 完整审计
    python agent/skills/factor/ops/scripts/audit.py --scope algorithms
    python agent/skills/factor/ops/scripts/audit.py --scope semantics --min-score 0.7
    python agent/skills/factor/ops/scripts/audit.py --scope formulas --out logs/ops_audit/custom.md

输出:
    默认写入 logs/ops_audit/{YYYY-MM-DD}.md
    终端同时打印 summary (总候选数 / 违规数)
    退出码: 0 = 无建议项; 1 = 有建议项 (非错误, 仅提示需 review)
"""
from __future__ import annotations

import argparse
import ast
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
OPS_ROOT = PROJECT_ROOT / "quant_core" / "factor" / "ops"
FORMULAS_DIR = OPS_ROOT / "operators"
DEFAULT_OUT_DIR = PROJECT_ROOT / "logs" / "ops_audit"

# AQH ops 主形态是公式 markdown; 代码组件极少 (高门槛毕业).
# 若有代码组件, 它们位于 OPS_ROOT 直接子目录 (如 financial/ math_helpers/).
TOOL_MODULES: list[str] = []  # 默认空 — 由 _discover_code_modules() 动态发现

# 名称相似度计算时忽略的通用前缀/动词
NAME_STOPWORDS = {
    "compute", "calculate", "calc", "get", "make", "build", "create",
    "fn", "func", "util", "helper", "apply", "do", "run",
}

# 相似度阈值 (综合)
DEFAULT_SIM_THRESHOLD = 0.55

# 参数上限 (按模块差异化: universe 过滤函数天然需要多个面板参数)
MAX_PARAMS = 7
MAX_PARAMS_BY_MODULE = {
    "universe": 8,  # 品种/股票池过滤函数, 每个过滤器一面板参数属于合理设计
}

# --- 策略名 / 品种名 token (硬编码检测用) ---
STRATEGY_TOKENS = {
    "huatai", "guotai", "jianghai", "bohai", "zhongxin", "cicc", "galaxy",
    "hs300", "zz500", "zz1000", "ashare", "a_share", "cn_eq",
}

# 表示"天/月/频率"的硬编码字面量, 出现在函数体中提示频率耦合
FREQ_LITERALS = {252, 250, 240, 21, 20, 63, 126, 5, 22, 244}


# =============================================================================
# 共用工具
# =============================================================================

def _discover_code_modules() -> list[str]:
    """动态发现 ops 下的代码模块子目录 (AQH 中是高门槛毕业的代码组件存放位置).

    操作规则: 默认空 (AQH 主形态是公式 markdown). 用户毕业代码组件后会出现子目录
    (如 financial/ math_helpers/), 本函数据此自动发现.
    """
    if not OPS_ROOT.is_dir():
        return []
    mods = []
    for child in OPS_ROOT.iterdir():
        if not child.is_dir():
            continue
        if child.name in ("operators", "__pycache__"):
            continue
        # 必须含 __init__.py 才视为正式代码模块
        if (child / "__init__.py").exists():
            mods.append(child.name)
    return mods


def _iter_tool_py_files() -> list[Path]:
    """遍历代码模块下所有非 __init__ .py 文件 (AQH 中代码组件极少, 通常返回空)."""
    files: list[Path] = []
    modules = TOOL_MODULES or _discover_code_modules()
    for mod in modules:
        mod_dir = OPS_ROOT / mod
        if not mod_dir.is_dir():
            continue
        for py in sorted(mod_dir.glob("*.py")):
            if py.name == "__init__.py":
                continue
            files.append(py)
    return files


def _extract_functions(py_file: Path) -> list[dict]:
    """从 .py 文件中提取所有公共顶层函数的元数据。"""
    try:
        source = py_file.read_text()
        tree = ast.parse(source)
    except Exception:
        return []

    source_lines = source.splitlines()
    funcs: list[dict] = []

    for node in ast.iter_child_nodes(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        if node.name.startswith("_"):
            continue

        doc = ast.get_docstring(node) or ""
        first_line = doc.split("\n")[0].strip() if doc else ""

        # 参数
        args = node.args
        positional = [a.arg for a in args.args if a.arg != "self"]
        kwonly = [a.arg for a in args.kwonlyargs]
        all_params = positional + kwonly

        # version 注释 (毕业代码组件强制 # version: N)
        version = None
        start_line = node.decorator_list[0].lineno if node.decorator_list else node.lineno
        for look_back in range(start_line - 1, max(start_line - 6, 0), -1):
            candidate = source_lines[look_back - 1].strip() if look_back > 0 else ""
            if candidate.startswith("# version:"):
                version = candidate.split(":", 1)[1].strip()
                break
            if candidate and not candidate.startswith("#") and not candidate.startswith("@"):
                break

        # AST 节点直方图 (用于结构相似度)
        node_hist: Counter = Counter()
        for child in ast.walk(node):
            node_hist[type(child).__name__] += 1

        # 函数体字面量 / 属性访问, 供规则扫描
        body_src = ast.get_source_segment(source, node) or ""

        funcs.append({
            "name": node.name,
            "file": str(py_file.relative_to(OPS_ROOT)),
            "full_path": f"quant_core/factor/ops/{py_file.relative_to(OPS_ROOT)}::{node.name}",
            "module": py_file.parent.name,
            "line": node.lineno,
            "positional": positional,
            "kwonly": kwonly,
            "all_params": all_params,
            "n_params": len(all_params),
            "docstring_first": first_line,
            "docstring_full": doc,
            "version": version,
            "node_hist": node_hist,
            "body_src": body_src,
            "node": node,
        })

    return funcs


def _tokenize_identifier(name: str) -> set[str]:
    """把下划线分隔的标识符拆 tokens, 并过滤 stopwords。"""
    tokens = set(name.lower().split("_"))
    return tokens - NAME_STOPWORDS - {""}


def _tokenize_text(text: str) -> set[str]:
    """抽取文本中的英文词 + 中文单字 (粗略 fallback)。"""
    if not text:
        return set()
    en = set(re.findall(r"[a-zA-Z]{2,}", text.lower()))
    en -= {"the", "a", "an", "of", "and", "or", "with", "for", "to", "in", "on", "is", "are",
           "this", "that", "returns", "return", "param", "params", "args", "kwargs"}
    zh = set(re.findall(r"[一-鿿]", text))
    return en | zh


def _jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 0.0
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def _cosine_hist(a: Counter, b: Counter) -> float:
    keys = set(a) | set(b)
    if not keys:
        return 0.0
    dot = sum(a[k] * b[k] for k in keys)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


# =============================================================================
# 审计 1: 同类算子检测 (algorithms)
# =============================================================================

def audit_algorithms(min_score: float) -> list[dict]:
    """识别高相似度的函数对。"""
    all_funcs: list[dict] = []
    for py in _iter_tool_py_files():
        all_funcs.extend(_extract_functions(py))

    pairs: list[dict] = []
    n = len(all_funcs)
    for i in range(n):
        for j in range(i + 1, n):
            a, b = all_funcs[i], all_funcs[j]

            # 名称相似度
            name_sim = _jaccard(
                _tokenize_identifier(a["name"]),
                _tokenize_identifier(b["name"]),
            )

            # 参数相似度 (集合 Jaccard)
            param_sim = _jaccard(set(a["all_params"]), set(b["all_params"]))

            # docstring 首行相似度
            doc_sim = _jaccard(
                _tokenize_text(a["docstring_first"]),
                _tokenize_text(b["docstring_first"]),
            )

            # AST 结构相似度
            ast_sim = _cosine_hist(a["node_hist"], b["node_hist"])

            # 综合得分 (权重: 名称 0.35, 参数 0.25, doc 0.25, AST 0.15)
            score = 0.35 * name_sim + 0.25 * param_sim + 0.25 * doc_sim + 0.15 * ast_sim

            # 需至少两个维度有实质共同, 防止单维度 (如常见参数名) 造成假阳性
            strong_dims = sum(1 for s in (name_sim, param_sim, doc_sim, ast_sim) if s >= 0.4)

            # 豁免: 同文件同前缀的"算子族" (如 ts_min/ts_max/ts_std), 语义清晰独立,
            # 本质是 API surface 设计, 不应合并
            same_file = a["file"] == b["file"]
            a_prefix = a["name"].split("_", 1)[0] if "_" in a["name"] else ""
            b_prefix = b["name"].split("_", 1)[0] if "_" in b["name"] else ""
            is_operator_family = (
                same_file
                and a_prefix == b_prefix
                and a_prefix in {"ts", "winsorize", "zscore", "neutralize"}
            )

            if score >= min_score and strong_dims >= 2 and not is_operator_family:
                pairs.append({
                    "a": a["full_path"],
                    "b": b["full_path"],
                    "a_summary": a["docstring_first"],
                    "b_summary": b["docstring_first"],
                    "a_params": a["all_params"],
                    "b_params": b["all_params"],
                    "score": round(score, 3),
                    "name_sim": round(name_sim, 3),
                    "param_sim": round(param_sim, 3),
                    "doc_sim": round(doc_sim, 3),
                    "ast_sim": round(ast_sim, 3),
                    "same_module": a["module"] == b["module"],
                })

    pairs.sort(key=lambda p: -p["score"])
    return pairs


# =============================================================================
# 审计 2: 语义通用性 (semantics)
# =============================================================================

def audit_semantics() -> list[dict]:
    """对每个公共函数扫描通用性反模式。"""
    findings: list[dict] = []

    for py in _iter_tool_py_files():
        for func in _extract_functions(py):
            violations: list[str] = []

            # R1: 参数数量超限 (按模块差异化)
            module_max = MAX_PARAMS_BY_MODULE.get(func["module"], MAX_PARAMS)
            if func["n_params"] > module_max:
                violations.append(
                    f"参数过多 ({func['n_params']}>{module_max}) — 建议拆分或将低频参数 kwargs 化"
                )

            # R2: 函数名 / body 含策略名或品种名
            func_tokens = set(func["name"].lower().split("_"))
            body_lower = func["body_src"].lower()
            bad_name_tokens = func_tokens & STRATEGY_TOKENS
            if bad_name_tokens:
                violations.append(
                    f"函数名含策略/品种 token {sorted(bad_name_tokens)} — 应抽象为通用接口"
                )
            # body 中出现硬编码指数代码等
            body_hits = {tok for tok in STRATEGY_TOKENS if re.search(rf"\b{tok}\b", body_lower)}
            if body_hits - bad_name_tokens:
                violations.append(
                    f"函数体出现硬编码策略/品种 {sorted(body_hits - bad_name_tokens)} — 应参数化"
                )

            # R3: 函数体出现典型频率字面量
            # 仅扫描真正的函数体, 排除:
            #   - 函数签名中的默认参数 (这是好的默认值, 不是硬编码)
            #   - docstring 中的数字
            body_stmts = "\n".join(
                ast.unparse(stmt) for stmt in func["node"].body
                if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)
                        and isinstance(stmt.value.value, str))
            ) if hasattr(ast, "unparse") else func["body_src"]
            freq_found: set[int] = set()
            for num_match in re.finditer(r"(?<![\w.])(\d+)(?![\w.])", body_stmts):
                num = int(num_match.group(1))
                if num in FREQ_LITERALS:
                    freq_found.add(num)
            if freq_found:
                violations.append(
                    f"函数体出现频率字面量 {sorted(freq_found)} — 应改为 bars_per_year/window 参数传入"
                )

            # R4: rolling/expanding 调用但无 min_periods 参数
            uses_rolling = bool(re.search(r"\.(rolling|expanding)\s*\(", func["body_src"]))
            exposes_min_periods = "min_periods" in func["all_params"]
            if uses_rolling and not exposes_min_periods:
                # 如果 rolling(...) 调用内部固定了 min_periods, 不算违反
                if not re.search(r"\.(rolling|expanding)\s*\([^)]*min_periods\s*=", func["body_src"]):
                    violations.append(
                        "使用 rolling/expanding 但未暴露 min_periods — 应允许调用方控制"
                    )

            # R5: 缺失 # version: 注释
            if not func["version"]:
                violations.append("缺失 `# version: N` 注释 — 版本号是 catalog.yaml 追踪依据")

            # R7: 有状态依赖 (self. / global)
            if re.search(r"\bself\.", func["body_src"]) or re.search(r"^\s*global\s+", func["body_src"], re.MULTILINE):
                violations.append("函数依赖外部状态 (self. 或 global) — 应改为纯函数")

            if violations:
                findings.append({
                    "path": func["full_path"],
                    "line": func["line"],
                    "summary": func["docstring_first"],
                    "violations": violations,
                })

    return findings


# =============================================================================
# 审计 3: 公式语义 (formulas)
# =============================================================================

_FORMULA_HEADINGS = ("**canonical**", "**别名**", "**基础公式**", "**常见变体**",
                     "**关键决策**", "**关联代码组件**")


def _parse_formula_entries() -> list[dict]:
    """解析 formulas/ 所有条目。"""
    entries: list[dict] = []
    if not FORMULAS_DIR.exists():
        return entries

    for md in sorted(FORMULAS_DIR.glob("*.md")):
        text = md.read_text(encoding="utf-8")
        parts = re.split(r"(?=^### )", text, flags=re.MULTILINE)
        for part in parts:
            part = part.strip()
            if not part.startswith("### "):
                continue
            name_line, *rest = part.split("\n", 1)
            name = name_line[4:].strip()
            body = rest[0] if rest else ""

            canonical = ""
            aliases: list[str] = []
            linked_components: list[str] = []
            if m := re.search(r"\*\*canonical\*\*:\s*(.+)", body):
                canonical = m.group(1).strip()
            if m := re.search(r"\*\*别名\*\*:\s*(.+)", body):
                aliases = [a.strip() for a in m.group(1).split(",") if a.strip()]
            if m := re.search(r"\*\*关联\s*代码组件\*\*:\s*(.+)", body):
                raw = m.group(1).strip()
                # 提取形如 quant_core.factor.ops.xxx 的引用
                linked_components = re.findall(r"quant_core\.[a-zA-Z_][\w.]*", raw)

            has_variants = "**常见变体**" in body
            has_decisions = "**关键决策**" in body
            variant_rows = 0
            if has_variants:
                # 统计变体表的行数 (|---| 之后的数据行)
                variant_section = body.split("**常见变体**", 1)[1]
                # 到下一个 ** 字段为止
                next_field = re.search(r"\n\s*-\s*\*\*", variant_section)
                if next_field:
                    variant_section = variant_section[:next_field.start()]
                variant_rows = len([
                    line for line in variant_section.splitlines()
                    if line.strip().startswith("|") and "---" not in line and "变体" not in line
                ]) - 1  # 减掉表头行
                variant_rows = max(variant_rows, 0)

            entries.append({
                "file": md.name,
                "name": name,
                "canonical": canonical,
                "aliases": aliases,
                "linked_components": linked_components,
                "has_variants": has_variants,
                "has_decisions": has_decisions,
                "variant_rows": variant_rows,
                "body": body,
            })

    return entries


def _component_exists(ref: str) -> bool:
    """检查 `quant_core.factor.ops.financial.brinson` 这类引用是否真的存在."""
    # 形如 quant_core.factor.ops.<module>.<func>
    if not ref.startswith("quant_core.factor.ops."):
        return False
    parts = ref.split(".")
    if len(parts) < 5:
        return False
    module = parts[3]
    target = parts[-1]
    mod_dir = OPS_ROOT / module
    if not mod_dir.is_dir():
        return False
    for py in mod_dir.rglob("*.py"):
        try:
            tree = ast.parse(py.read_text())
        except Exception:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == target:
                return True
            if isinstance(node, ast.ClassDef) and node.name == target:
                return True
    return False


def audit_formulas() -> list[dict]:
    """扫描 formulas/ 语义问题。"""
    entries = _parse_formula_entries()
    findings: list[dict] = []

    # F1: canonical 重复
    canonical_map: dict[str, list[str]] = defaultdict(list)
    for e in entries:
        if e["canonical"]:
            canonical_map[e["canonical"]].append(f"{e['file']}::{e['name']}")
    for canonical, locs in canonical_map.items():
        if len(locs) > 1:
            findings.append({
                "type": "canonical_conflict",
                "canonical": canonical,
                "locations": locs,
                "suggestion": "canonical 必须全局唯一, 合并条目或改名其一",
            })

    # F2: 别名重叠 (不同条目共享同一别名)
    alias_map: dict[str, list[str]] = defaultdict(list)
    for e in entries:
        for alias in e["aliases"]:
            alias_map[alias.lower()].append(f"{e['file']}::{e['name']}")
    for alias, locs in alias_map.items():
        if len(set(locs)) > 1:
            findings.append({
                "type": "alias_overlap",
                "alias": alias,
                "locations": sorted(set(locs)),
                "suggestion": "别名冲突会让 formula_lookup 产生歧义, 建议归一到单条目",
            })

    # 逐条目检查
    for e in entries:
        loc = f"{e['file']}::{e['name']}"
        entry_findings: list[str] = []

        # F3: 变体 ≥ 2 但无决策锚
        if e["variant_rows"] >= 2 and not e["has_decisions"]:
            entry_findings.append(
                f"有 {e['variant_rows']} 个变体但缺失 `**关键决策**` 段 — 使用方无法选择变体"
            )

        # F4: 关联组件指向不存在的函数
        for ref in e["linked_components"]:
            if not _component_exists(ref):
                entry_findings.append(f"关联组件 `{ref}` 在 CATALOG 中不存在 (已删除/重命名?)")

        # F5: 变体过多
        if e["variant_rows"] > 6:
            entry_findings.append(
                f"变体过多 ({e['variant_rows']} 个) — 建议按应用场景拆分为独立条目"
            )

        # F6: canonical 为空
        if not e["canonical"]:
            entry_findings.append("canonical 字段为空 — 必须填写英文大写缩写")

        # F7: canonical 命名可疑 (含小写/空格)
        elif not re.match(r"^[A-Z][A-Z0-9_]*$", e["canonical"]):
            entry_findings.append(
                f"canonical `{e['canonical']}` 不符合大写缩写规范 (^[A-Z][A-Z0-9_]*$)"
            )

        if entry_findings:
            findings.append({
                "type": "entry_issues",
                "location": loc,
                "issues": entry_findings,
            })

    return findings


# =============================================================================
# 报告渲染
# =============================================================================

def render_report(
    pairs: list[dict] | None,
    semantic_findings: list[dict] | None,
    formula_findings: list[dict] | None,
    scope: str,
    min_score: float,
) -> str:
    today = date.today().isoformat()
    lines = [
        f"# 算子库审计报告 — {today}",
        "",
        f"- 审计范围: `{scope}`",
        f"- 相似度阈值: `{min_score}`",
        f"- 本次执行: `python agent/skills/factor/ops/scripts/audit.py --scope {scope} --min-score {min_score}`",
        "",
        "---",
        "",
    ]

    total_findings = 0

    # Algorithms
    if pairs is not None:
        lines.append("## 1. 同类算子检测 (algorithms)")
        lines.append("")
        if not pairs:
            lines.append("✅ 无高相似度候选, 算子分工清晰。")
            lines.append("")
        else:
            lines.append(f"⚠️ 发现 **{len(pairs)}** 对高相似度函数, 建议 review:")
            lines.append("")
            for i, p in enumerate(pairs, 1):
                total_findings += 1
                mark = "**同模块**" if p["same_module"] else "跨模块"
                lines.append(f"### {i}. {p['a']} ↔ {p['b']} ({mark})")
                lines.append("")
                lines.append(f"- 综合得分: **{p['score']}** "
                             f"(name={p['name_sim']}, param={p['param_sim']}, "
                             f"doc={p['doc_sim']}, ast={p['ast_sim']})")
                lines.append(f"- A 摘要: {p['a_summary'] or '(无)'}")
                lines.append(f"- B 摘要: {p['b_summary'] or '(无)'}")
                lines.append(f"- A 参数: `{p['a_params']}`")
                lines.append(f"- B 参数: `{p['b_params']}`")
                lines.append("- **建议**: review 二者语义是否重复 — "
                             "若等价或子集关系, 执行 `/auto-factor-replicate:ops --action update` 合并 + "
                             "`--action delete` 清理冗余; 若语义不同但命名近似, 考虑重命名。")
                lines.append("")

    # Semantics
    if semantic_findings is not None:
        lines.append("## 2. 计算语义通用性 (semantics)")
        lines.append("")
        if not semantic_findings:
            lines.append("✅ 所有函数通过通用性规则检查。")
            lines.append("")
        else:
            lines.append(f"⚠️ 发现 **{len(semantic_findings)}** 个函数存在通用性问题:")
            lines.append("")
            for f in semantic_findings:
                total_findings += 1
                lines.append(f"### {f['path']} (L{f['line']})")
                lines.append("")
                lines.append(f"摘要: {f['summary'] or '(无)'}")
                lines.append("")
                for v in f["violations"]:
                    lines.append(f"- {v}")
                lines.append("")
                lines.append("**建议**: 按违规项逐条修复, 走 `/auto-factor-replicate:ops --action update` 做向后兼容扩展; "
                             "如果语义根本性耦合策略, 考虑回退到策略代码。")
                lines.append("")

    # Formulas
    if formula_findings is not None:
        lines.append("## 3. 公式语义通用性 (formulas)")
        lines.append("")
        if not formula_findings:
            lines.append("✅ 公式条目无命名冲突 / 断链 / 决策缺失。")
            lines.append("")
        else:
            lines.append(f"⚠️ 发现 **{len(formula_findings)}** 个公式条目问题:")
            lines.append("")
            # 按类型分组
            by_type = defaultdict(list)
            for f in formula_findings:
                by_type[f["type"]].append(f)

            if by_type.get("canonical_conflict"):
                lines.append("### 3.1 canonical 冲突")
                lines.append("")
                for f in by_type["canonical_conflict"]:
                    total_findings += 1
                    lines.append(f"- `{f['canonical']}` 出现在多处:")
                    for loc in f["locations"]:
                        lines.append(f"  - {loc}")
                    lines.append(f"  - **建议**: {f['suggestion']}")
                lines.append("")

            if by_type.get("alias_overlap"):
                lines.append("### 3.2 别名重叠")
                lines.append("")
                for f in by_type["alias_overlap"]:
                    total_findings += 1
                    lines.append(f"- 别名 `{f['alias']}` 被多个条目共享:")
                    for loc in f["locations"]:
                        lines.append(f"  - {loc}")
                    lines.append(f"  - **建议**: {f['suggestion']}")
                lines.append("")

            if by_type.get("entry_issues"):
                lines.append("### 3.3 条目级问题")
                lines.append("")
                for f in by_type["entry_issues"]:
                    total_findings += 1
                    lines.append(f"- **{f['location']}**")
                    for issue in f["issues"]:
                        lines.append(f"  - {issue}")
                    lines.append(f"  - **建议**: 走 `/auto-factor-replicate:ops --action formula-update` 修复")
                lines.append("")

    lines.extend([
        "---",
        "",
        "## 下一步",
        "",
        f"- 本次审计共发现 **{total_findings}** 项可优化点。" if total_findings
        else "- ✅ 算子库状态良好, 无需操作。",
        "",
        "- 处理方式:",
        "  - 算子合并/删除 → `/auto-factor-replicate:ops --action update|delete`",
        "  - 语义不通用 → `/auto-factor-replicate:ops --action update` (向后兼容扩展)",
        "  - 公式条目 → `/auto-factor-replicate:ops --action formula-update`",
        "",
        "- 审计本身**不修改任何代码**, 所有改造走正规 action 以保留变更轨迹。",
        "",
    ])

    return "\n".join(lines), total_findings


# =============================================================================
# Main
# =============================================================================

def main() -> None:
    parser = argparse.ArgumentParser(description="算子库审计")
    parser.add_argument(
        "--scope",
        choices=["all", "algorithms", "semantics", "formulas"],
        default="all",
        help="审计范围 (默认 all)",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=DEFAULT_SIM_THRESHOLD,
        help=f"algorithms 模式的综合相似度阈值 (默认 {DEFAULT_SIM_THRESHOLD})",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help=f"报告输出路径 (默认 {DEFAULT_OUT_DIR}/{{date}}.md)",
    )
    parser.add_argument(
        "--stdout-only",
        action="store_true",
        help="不写文件, 只打印到 stdout",
    )
    args = parser.parse_args()

    pairs = None
    semantic_findings = None
    formula_findings = None

    if args.scope in ("all", "algorithms"):
        pairs = audit_algorithms(args.min_score)

    if args.scope in ("all", "semantics"):
        semantic_findings = audit_semantics()

    if args.scope in ("all", "formulas"):
        formula_findings = audit_formulas()

    report, total = render_report(
        pairs=pairs,
        semantic_findings=semantic_findings,
        formula_findings=formula_findings,
        scope=args.scope,
        min_score=args.min_score,
    )

    # 输出
    if args.stdout_only:
        print(report)
    else:
        out_path = args.out or (DEFAULT_OUT_DIR / f"{date.today().isoformat()}.md")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report, encoding="utf-8")
        print(f"✅ 审计报告已写入: {out_path}")
        print()
        # 打印 summary
        if pairs is not None:
            print(f"  同类算子候选: {len(pairs)}")
        if semantic_findings is not None:
            print(f"  语义违规函数: {len(semantic_findings)}")
        if formula_findings is not None:
            print(f"  公式问题条目: {len(formula_findings)}")
        print()
        print(f"总计: {total} 项待 review")

    sys.exit(1 if total > 0 else 0)


if __name__ == "__main__":
    main()
