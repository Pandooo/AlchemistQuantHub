"""MatrixCatalog — matrix 层反向检索 (扫描 .data/matrix/*.parquet + *.md)。

提供:
- list / list_by_source / list_by_form — 列举
- get_by_field(code) — 按字段名后缀模糊匹配 matrix (field_registry 已弃用 2026-05-12)
- search_md(query) — .md 全文搜索
- suggest(intent) — 业务语义匹配 (基于 .md 第 1/3 节描述)
- alternatives_of(matrix_name) — 解析 .md 第 4 节列出替代 matrix
- inspect(matrix_name) → 返回 dict (parquet 元数据 + .md 摘要)
"""

from __future__ import annotations

import re
from pathlib import Path

from quant_core.matrix import store

_MD_SECTION_HEADINGS = ("## 1.", "## 2.", "## 3.", "## 4.")


class MatrixCatalog:
    def __init__(self, matrix_root: str | Path = ".data/matrix") -> None:
        self.matrix_root = Path(matrix_root)

    def list(self) -> list[str]:
        if not self.matrix_root.exists():
            return []
        names_set = set(store.list_matrices(self.matrix_root))
        names_set.update(p.stem for p in self.matrix_root.glob("*.parquet"))  # 迁移窗口 legacy
        return sorted(names_set)

    def list_by_source(self, source: str) -> list[str]:
        prefix = f"{source}_"
        return [n for n in self.list() if n.startswith(prefix)]

    # matrix 命名约定 → 形态推断 (与 quant_core/matrix/form_handlers 5 形态对齐)
    _NAME_FORM_HINTS: dict[str, tuple[str, ...]] = {
        "OV": ("_static_", "_basic_", "_meta_"),
        "OTV": ("_quote_", "_capflow_", "_indicator_"),
        "OOTV": ("_member_weight_", "_index_static_member"),
        "OTTV": ("_event_intraday_", "_anomaly_", "_intraday_"),
        "OTIV": ("_fundamental_", "_financials_"),
    }

    def list_by_form(self, form_hint: str) -> list[str]:
        """形态过滤 — 优先 .md 关键词, 其次 matrix_name 命名约定。"""
        form_upper = form_hint.upper()
        name_patterns = self._NAME_FORM_HINTS.get(form_upper, ())
        result: list[str] = []
        for name in self.list():
            md_path = self.matrix_root / f"{name}.md"
            md_text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
            in_md = form_upper in md_text
            in_name = any(p in name for p in name_patterns)
            if in_md or in_name:
                result.append(name)
        return result

    def get_by_field(self, field_code: str) -> list[str]:
        """按字段名后缀模糊查 matrix (field_registry 已弃用 2026-05-12).

        策略: 扫所有本地 matrix 名, 优先返**精确后缀** (matrix 末段 == field_code,
        或精确以 `_<field_code>` 结尾) 命中, 其次返**子串模糊**命中. 调用方按数据源
        前缀进一步筛选.

        Examples:
          - get_by_field("close") → 包含 close 的 matrix
          - get_by_field("npparentcompanyowners") → ["gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners"]
        """
        all_matrices = self.list()
        exact_suffix: list[str] = []
        substring: list[str] = []
        for name in all_matrices:
            tail = name.rsplit("_", 1)[-1] if "_" in name else name
            if tail == field_code or name.endswith(f"_{field_code}"):
                exact_suffix.append(name)
            elif field_code.lower() in name.lower():
                substring.append(name)
        return exact_suffix + substring

    def search_md(self, query: str) -> list[tuple[str, str]]:
        """.md 全文搜索, 返回 [(matrix_name, 命中片段)]。"""
        result: list[tuple[str, str]] = []
        for name in self.list():
            md_path = self.matrix_root / f"{name}.md"
            if not md_path.exists():
                continue
            text = md_path.read_text(encoding="utf-8")
            idx = text.lower().find(query.lower())
            if idx >= 0:
                snippet_start = max(0, idx - 30)
                snippet_end = min(len(text), idx + 80)
                snippet = text[snippet_start:snippet_end].replace("\n", " ")
                result.append((name, snippet))
        return result

    def suggest(self, intent: str, *, limit: int = 5) -> list[tuple[str, float]]:
        """业务语义匹配 (基于 .md 文本 + matrix_name 命名段)。"""
        tokens = [t.strip() for t in re.split(r"[\s,，]+", intent) if t.strip()]
        if not tokens:
            return []
        scored: list[tuple[str, float]] = []
        for name in self.list():
            md_path = self.matrix_root / f"{name}.md"
            text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
            text_lower = text.lower()
            name_lower = name.lower()
            score = 0.0
            for tok in tokens:
                t_lower = tok.lower()
                if t_lower in name_lower:
                    score += 2.0
                if t_lower in text_lower:
                    score += 1.0
            if score > 0:
                scored.append((name, score))
        scored.sort(key=lambda x: -x[1])
        return scored[:limit]

    def alternatives_of(self, matrix_name: str) -> dict[str, list[dict[str, str]]]:
        """从 .md 第 4 节解析替代方向 → {'4.1': [...], '4.2': [...]}。"""
        md_path = self.matrix_root / f"{matrix_name}.md"
        if not md_path.exists():
            return {"4.1": [], "4.2": []}
        text = md_path.read_text(encoding="utf-8")
        # 找 ## 4. 起始
        idx = text.find("## 4.")
        if idx < 0:
            return {"4.1": [], "4.2": []}
        section_4 = text[idx:]
        # 拆 4.1 / 4.2
        parts = re.split(r"###\s+4\.[12]", section_4)
        # 第一段是 "## 4. 数据替代方向" 标题, 后续为 4.1, 4.2 内容
        sub_4_1 = parts[1] if len(parts) > 1 else ""
        sub_4_2 = parts[2] if len(parts) > 2 else ""

        def parse_lines(block: str) -> list[dict[str, str]]:
            items = []
            for line in block.splitlines():
                line = line.strip()
                if not line.startswith("- "):
                    continue
                body = line[2:].strip()
                if body == "(待 agent 补充)":
                    continue
                if ":" in body:
                    path, _, desc = body.partition(":")
                    items.append({"path": path.strip(), "diff_desc": desc.strip()})
                else:
                    items.append({"path": body, "diff_desc": ""})
            return items

        return {"4.1": parse_lines(sub_4_1), "4.2": parse_lines(sub_4_2)}

    def inspect(self, matrix_name: str) -> dict:
        # ``inspect`` 只报告物理元数据，不能为了查看 shape 把完整 matrix 物化。
        # 千万级文本/事件 matrix 可达数十 GiB；旧实现的 ``read_all`` 会令一个
        # 只读检查命令触发 OOM。MatrixAdapter.inspect() 通过 Parquet footer 逐文件
        # 累加行数，并保留目录式与 legacy 单文件兼容语义。
        from quant_core.matrix.matrix_query import MatrixAdapter

        metadata = MatrixAdapter(
            matrix_root=self.matrix_root,
            auto_update=False,
        ).inspect(matrix_name, warn_stale=False)
        rows = int(metadata["rows"])
        cols = int(metadata["cols"])
        index_levels = int(metadata["index_nlevels"])
        result = {
            "matrix_name": matrix_name,
            "parquet_path": metadata["parquet_path"],
            "md_path": metadata["md_path"],
            "shape": [rows, cols],
            "index_type": "MultiIndex" if index_levels > 1 else "Index",
            "index_levels": index_levels,
            "columns_type": "Index",
            "columns_levels": 1,
            # Footer-only inspection intentionally does not materialize pandas
            # dtypes. The key remains for CLI/output compatibility.
            "dtypes": {},
            "size_bytes": int(metadata["size_bytes"]),
            "rows": rows,
            "cols": cols,
            "mtime": float(metadata["mtime"]),
            "n_data_files": int(metadata["n_data_files"]),
            "n_day_files": int(metadata["n_day_files"]),
            "watermark": metadata["watermark"],
            "event_state_snapshot": bool(metadata["event_state_snapshot"]),
            "non_pit": bool(metadata["non_pit"]),
            "non_pit_warning": metadata["non_pit_warning"],
        }
        result["alternatives"] = self.alternatives_of(matrix_name)
        return result
