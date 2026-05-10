"""convert — 任意因子代码 ↔ DAG / BaseFactor 双向半自动转换

工作流 (M1):
1. 调用方 (agent) 给一段研究员代码 (jupyter / .py)
2. ConvertHelper 加载 ops/catalog.yaml + ops/operators/*.md
3. 字符串模式匹配 (semantic_aliases) 命中算子 → 给出建议清单
4. 命中后让 agent 看 .md 公式描述自己生成 Python 代码 + 人 review
5. 未命中算子 → 提议新 markdown 加入库 (数据飞轮)

M1 不做完整 AST 转换 (需 M2 接 libcst 或 ast); 这里只提供 ConvertHelper 支架 +
to_dag / to_basefactor 入口 (返回 ConvertSuggestions, 由 agent / 人完成最后一步)。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from quant_core.factor.core import Node


CATALOG_PATH = Path(__file__).parent / "ops" / "catalog.yaml"
OPERATORS_DIR = Path(__file__).parent / "ops" / "operators"


@dataclass
class ConvertSuggestion:
    operator: str
    matched_pattern: str
    formula_md: Path
    needs_review: bool = True
    note: str = ""


@dataclass
class ConvertSuggestions:
    matched: list[ConvertSuggestion] = field(default_factory=list)
    unmatched_snippets: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "matched": [
                {
                    "operator": s.operator,
                    "matched_pattern": s.matched_pattern,
                    "formula_md": str(s.formula_md),
                    "note": s.note,
                }
                for s in self.matched
            ],
            "unmatched_snippets": list(self.unmatched_snippets),
            "notes": list(self.notes),
        }


class ConvertHelper:
    def __init__(
        self,
        catalog_path: Path | None = None,
        operators_dir: Path | None = None,
    ) -> None:
        self.catalog_path = Path(catalog_path or CATALOG_PATH)
        self.operators_dir = Path(operators_dir or OPERATORS_DIR)
        self._catalog: dict[str, Any] = yaml.safe_load(self.catalog_path.read_text())
        self._aliases: dict[str, str] = self._catalog.get("semantic_aliases") or {}

    def suggest(self, source_code: str) -> ConvertSuggestions:
        """字符串模式匹配 + 公式 .md 路径建议。

        模式中的占位符 (x, y, n, p, q, c, lower, upper, industry, sector, cond) 视作
        任意变量 / 字面量, 用宽松正则匹配。
        """
        matched: list[ConvertSuggestion] = []
        used_patterns: set[str] = set()
        normalized_source = self._simplify(source_code)
        for pattern, op_name in self._aliases.items():
            regex = self._pattern_to_regex(pattern)
            if regex and regex.search(normalized_source):
                used_patterns.add(pattern)
                matched.append(
                    ConvertSuggestion(
                        operator=op_name,
                        matched_pattern=pattern,
                        formula_md=self.operators_dir / f"{op_name}.md",
                        note="agent 看公式 markdown 后自行生成 Python; 人 review",
                    )
                )
        # 未命中片段: 把代码按行/语句拆出来, 留给 agent 提议新算子
        suggestions = ConvertSuggestions(matched=matched)
        for line in source_code.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if any(self._simplify(p) in self._simplify(stripped) for p in used_patterns):
                continue
            if any(re.search(r"\b(import|def|class|return|@|print)\b", stripped) for _ in [0]):
                continue
            suggestions.unmatched_snippets.append(stripped)
        if not matched:
            suggestions.notes.append(
                "无 catalog 命中; agent 应识别新算子并 propose 加入 catalog.yaml.new_operator_proposals"
            )
        return suggestions

    @staticmethod
    def _simplify(text: str) -> str:
        """忽略空白后的简化形式 (避免 `x .shift(n)` 与 `x.shift(n)` 不匹配)。"""
        return re.sub(r"\s+", "", text)

    _PLACEHOLDERS = ("industry", "sector", "cond", "lower", "upper", "x", "y", "n", "p", "q", "c")

    def _pattern_to_regex(self, pattern: str) -> re.Pattern[str] | None:
        r"""把 catalog 模式 (含 x/y/n 等占位符) 编译为宽松正则。

        - 占位符 → 任意标识符 / 字面量 (允许 data['close'] / pb / 20 等)
        - 其余字符 escape
        """
        text = self._simplify(pattern)
        if not text:
            return None
        # 用唯一 token 替换占位符, escape 后再换回正则
        tokens: list[tuple[str, str]] = []
        for idx, ph in enumerate(self._PLACEHOLDERS):
            token = f"\x00PH{idx}\x00"
            text = re.sub(rf"\b{re.escape(ph)}\b", token, text)
            tokens.append((token, r"[A-Za-z_0-9.\[\]\(\)'\"-]+?"))
        escaped = re.escape(text)
        for token, regex in tokens:
            escaped = escaped.replace(re.escape(token), regex)
        try:
            return re.compile(escaped)
        except re.error:
            return None


def _load_source(source: str | Path) -> str:
    """支持文件路径或源码字符串。"""
    candidate = Path(str(source))
    if candidate.exists() and candidate.is_file():
        return candidate.read_text(encoding="utf-8")
    return str(source)


def to_dag(source_code: str | Path) -> ConvertSuggestions:
    """任意因子代码 → DAG 转换建议 (半自动)。

    返回 ConvertSuggestions: 命中的算子清单 + 未命中片段。
    实际 DAG 构建由 agent 看公式 markdown 后手写; M2 接入 AST 全自动。
    """
    helper = ConvertHelper()
    return helper.suggest(_load_source(source_code))


def to_basefactor(source_code: str | Path) -> ConvertSuggestions:
    """任意因子代码 → BaseFactor 风格转换建议 (半自动)。"""
    helper = ConvertHelper()
    suggestions = helper.suggest(_load_source(source_code))
    suggestions.notes.append(
        "BaseFactor 风格: 依赖字段写到 dependencies = (Dependency('field', window=N),...), "
        "calc(self, data) 内调用 data['field'] 索引"
    )
    return suggestions


def build_dag_from_dict(payload: dict[str, Any]) -> Node:
    """字典 → DAG 反序列化 (即 deserialize 别名)。"""
    from quant_core.factor.core import deserialize

    return deserialize(payload)
