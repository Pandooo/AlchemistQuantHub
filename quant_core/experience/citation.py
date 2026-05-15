"""CitationLogger — 经验引用记录。

追加写入 citations.jsonl (append-only), 供引用统计和晋升判断。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def _default_citations_path() -> Path:
    root = Path(__file__).resolve().parents[2]
    return root / ".data" / "experience" / "citations.jsonl"


class CitationLogger:
    """经验引用日志管理器。"""

    def __init__(self, citations_path: Path | None = None):
        self.path = citations_path or _default_citations_path()

    def cite(
        self,
        entry_file: str,
        tag: str,
        factor_name: str,
        phase: str,
        user: str,
    ) -> dict:
        """追加一条引用记录。"""
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "entry_file": entry_file,
            "tag": tag,
            "cited_by_factor": factor_name,
            "phase": phase,
            "user": user,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def stats(self) -> dict[str, int]:
        """按 entry_file 聚合引用次数。"""
        counts: dict[str, int] = {}
        if not self.path.exists():
            return counts
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                key = rec.get("entry_file", "unknown")
                counts[key] = counts.get(key, 0) + 1
            except json.JSONDecodeError:
                continue
        return counts
