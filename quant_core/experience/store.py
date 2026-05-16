"""ExperienceStore — 经验库读写封装。

统一 `.data/experience/{domain}/{user}/` 的目录结构管理和文件读写。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any


def _default_root() -> Path:
    """从项目根目录派生默认经验库路径。"""
    root = Path(__file__).resolve().parents[2]
    return root / ".data" / "experience"


def _parse_frontmatter(text: str) -> dict[str, Any]:
    """解析 markdown frontmatter (--- 分隔的 YAML 块)。"""
    if not text.startswith("---"):
        return {}
    end = text.find("---", 3)
    if end < 0:
        return {}
    import yaml
    return yaml.safe_load(text[3:end]) or {}


class ExperienceStore:
    """经验库存储层。"""

    def __init__(self, root: Path | None = None, domain: str = "factor"):
        self.root = (root or _default_root()) / domain
        self.domain = domain

    def ensure_structure(self, user: str) -> None:
        """初始化用户经验目录骨架。"""
        base = self.root / user
        (base / "entries").mkdir(parents=True, exist_ok=True)
        (base / "factors").mkdir(parents=True, exist_ok=True)
        summary = base / "SUMMARY.md"
        if not summary.exists():
            summary.write_text(
                f"---\nuser: {user}\ntotal: 0\nsuccess: 0\nfailure: 0\n"
                f"theory: 0\nlast_updated: null\n---\n\n# {user} 经验概要\n\n"
                "| 标签 | 类别 | 文件 |\n|---|---|---|\n",
                encoding="utf-8",
            )

    def list_entries(self, user: str) -> list[dict]:
        """解析 entries/*.md 的 frontmatter, 返回条目列表。"""
        entries_dir = self.root / user / "entries"
        if not entries_dir.is_dir():
            return []
        results = []
        for md in sorted(entries_dir.glob("*.md")):
            fm = _parse_frontmatter(md.read_text(encoding="utf-8"))
            fm["_file"] = md.name
            fm["_path"] = str(md)
            results.append(fm)
        return results

    def search(
        self,
        user: str,
        keywords: list[str],
        *,
        max_results: int = 5,
    ) -> list[dict]:
        """按关键词搜索经验条目, 返回按相关性排序的 top-N。"""
        entries = self.list_entries(user)
        scored: list[tuple[int, dict]] = []
        kw_lower = [k.lower() for k in keywords]
        for entry in entries:
            score = 0
            entry_kws = [str(k).lower() for k in entry.get("keywords", [])]
            tag = str(entry.get("tag", "")).lower()
            for kw in kw_lower:
                if any(kw in ek for ek in entry_kws):
                    score += 2
                if kw in tag:
                    score += 1
            if score > 0:
                scored.append((score, entry))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [e for _, e in scored[:max_results]]

    def read_entry(self, user: str, slug: str) -> str:
        """读单条经验全文。"""
        path = self.root / user / "entries" / f"{slug}.md"
        if not path.exists():
            raise FileNotFoundError(f"经验条目不存在: {path}")
        return path.read_text(encoding="utf-8")

    def write_entry(self, user: str, slug: str, content: str) -> Path:
        """写入/覆盖单条经验。"""
        self.ensure_structure(user)
        path = self.root / user / "entries" / f"{slug}.md"
        path.write_text(content, encoding="utf-8")
        return path

    def update_summary(self, user: str) -> Path:
        """从 entries/ 重建 SUMMARY.md 统计。"""
        entries = self.list_entries(user)
        n_success = sum(1 for e in entries if e.get("category") == "成功经验")
        n_failure = sum(1 for e in entries if e.get("category") == "失败经验")
        n_theory = sum(1 for e in entries if e.get("category") == "理论经验")
        from datetime import date
        today = date.today().isoformat()

        rows = []
        for e in entries:
            rows.append(f"| {e.get('tag', '')} | {e.get('category', '')} | {e['_file']} |")
        table = "\n".join(rows)

        summary_path = self.root / user / "SUMMARY.md"
        summary_path.write_text(
            f"---\nuser: {user}\ntotal: {len(entries)}\nsuccess: {n_success}\n"
            f"failure: {n_failure}\ntheory: {n_theory}\nlast_updated: {today}\n---\n\n"
            f"# {user} 经验概要\n\n| 标签 | 类别 | 文件 |\n|---|---|---|\n{table}\n",
            encoding="utf-8",
        )
        return summary_path

    def get_all_users(self) -> list[str]:
        """扫描域下所有用户目录。"""
        if not self.root.is_dir():
            return []
        return sorted(
            d.name for d in self.root.iterdir()
            if d.is_dir() and not d.name.startswith(".")
        )
