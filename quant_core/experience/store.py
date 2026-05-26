"""ExperienceStore — 经验库读写封装。

统一 `.data/experience/{pipeline}/{user}/` 的目录结构管理和文件读写。
`domain` 仅保留为历史兼容别名, 新代码应显式传入 `pipeline`。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any


DEFAULT_PIPELINE = "auto-factor-replicate"

DOMAIN_TO_PIPELINE = {
    "factor": "auto-factor-replicate",
    "strategy": "auto-strategy-replicate",
    "model": "auto-model",
    "core": "auto-quant-core",
    "scaffold": "auto-scaffold",
    "shared": "shared",
}

PIPELINE_TO_DOMAIN = {
    "auto-factor-replicate": "factor",
    "auto-strategy-replicate": "strategy",
    "auto-model": "model",
    "auto-quant-core": "core",
    "auto-scaffold": "scaffold",
    "shared": "shared",
}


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


def normalize_pipeline(pipeline: str | None = None, domain: str | None = None) -> str:
    """将旧 domain 或新 pipeline 归一为经验池一级目录名。"""
    if pipeline:
        return pipeline
    if domain:
        return DOMAIN_TO_PIPELINE.get(domain, domain)
    return DEFAULT_PIPELINE


def domain_for_pipeline(pipeline: str) -> str:
    """从 pipeline 推导旧 domain 语义, 供 UI / 兼容输出使用。"""
    if pipeline in PIPELINE_TO_DOMAIN:
        return PIPELINE_TO_DOMAIN[pipeline]
    if pipeline.startswith("auto-factor-"):
        return "factor"
    if pipeline.startswith("auto-strategy-"):
        return "strategy"
    if pipeline.startswith("auto-model"):
        return "model"
    return pipeline


def artifact_dir_for_pipeline(pipeline: str, artifact_kind: str | None = None) -> str:
    """返回 pipeline 下版本笔记目录名。"""
    if artifact_kind:
        return artifact_kind
    if pipeline.startswith("auto-factor-"):
        return "factors"
    if pipeline.startswith("auto-strategy-"):
        return "strategies"
    if pipeline.startswith("auto-model"):
        return "models"
    return "entries"


class ExperienceStore:
    """经验库存储层。"""

    def __init__(
        self,
        root: Path | None = None,
        domain: str | None = None,
        *,
        pipeline: str | None = None,
        artifact_kind: str | None = None,
    ):
        self.base_root = root or _default_root()
        self.pipeline = normalize_pipeline(pipeline=pipeline, domain=domain)
        self.domain = domain_for_pipeline(self.pipeline)
        self.artifact_kind = artifact_dir_for_pipeline(self.pipeline, artifact_kind)
        self.root = self.base_root / self.pipeline

    @staticmethod
    def pipeline_for_domain(domain: str | None) -> str:
        """兼容旧脚本的 domain -> pipeline 映射。"""
        return normalize_pipeline(domain=domain)

    def ensure_structure(self, user: str) -> None:
        """初始化用户经验目录骨架。"""
        base = self.root / user
        (base / "entries").mkdir(parents=True, exist_ok=True)
        if self.artifact_kind != "entries":
            (base / self.artifact_kind).mkdir(parents=True, exist_ok=True)
        (base / "events").mkdir(parents=True, exist_ok=True)
        summary = base / "SUMMARY.md"
        if not summary.exists():
            summary.write_text(
                f"---\npipeline: {self.pipeline}\ndomain: {self.domain}\nuser: {user}\n"
                f"total: 0\nsuccess: 0\nfailure: 0\n"
                f"theory: 0\nlast_updated: null\n---\n\n# {user} 经验概要\n\n"
                f"> 导航: [[../../INDEX|← 经验总索引]]\n\n"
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
            fm["_pipeline"] = self.pipeline
            fm["_domain"] = self.domain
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
            body_lower = ""
            title_lower = ""
            path = entry.get("_path")
            if path:
                try:
                    text = Path(path).read_text(encoding="utf-8")
                    body_lower = text.lower()
                    for line in text.splitlines():
                        if line.startswith("# "):
                            title_lower = line[2:].strip().lower()
                            break
                except OSError:
                    pass
            for kw in kw_lower:
                if any(kw in ek for ek in entry_kws):
                    score += 3
                if kw in tag:
                    score += 2
                if title_lower and kw in title_lower:
                    score += 2
                if body_lower and kw in body_lower:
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
            f"---\npipeline: {self.pipeline}\ndomain: {self.domain}\nuser: {user}\n"
            f"total: {len(entries)}\nsuccess: {n_success}\n"
            f"failure: {n_failure}\ntheory: {n_theory}\nlast_updated: {today}\n---\n\n"
            f"# {user} 经验概要\n\n> 导航: [[../../INDEX|← 经验总索引]]\n\n"
            f"| 标签 | 类别 | 文件 |\n|---|---|---|\n{table}\n",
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

    # ── 跨用户全文搜索 (MCP server 用) ──

    def search_fulltext(
        self,
        keywords: list[str],
        *,
        max_results: int = 5,
        category: str | None = None,
    ) -> list[dict]:
        """跨用户全文搜索 — 匹配 frontmatter + body 正文。"""
        kw_lower = [k.lower() for k in keywords if k.strip()]
        if not kw_lower:
            return []

        scored: list[tuple[float, dict]] = []
        for user in self.get_all_users():
            entries_dir = self.root / user / "entries"
            if not entries_dir.is_dir():
                continue
            for md in entries_dir.glob("*.md"):
                text = md.read_text(encoding="utf-8")
                fm = _parse_frontmatter(text)
                if category and fm.get("category") != category:
                    continue

                fm["_file"] = md.name
                fm["_path"] = str(md)
                fm["_user"] = user
                fm["_pipeline"] = self.pipeline
                fm["_domain"] = self.domain

                score = 0.0
                entry_kws = [str(k).lower() for k in fm.get("keywords", [])]
                tag = str(fm.get("tag", "")).lower()
                body_lower = text.lower()

                for kw in kw_lower:
                    if any(kw in ek for ek in entry_kws):
                        score += 3
                    if kw in tag:
                        score += 2
                    # 标题匹配
                    for line in text.splitlines():
                        if line.startswith("# "):
                            if kw in line.lower():
                                score += 2
                            break
                    # body 全文
                    if kw in body_lower:
                        score += 1

                if score > 0:
                    scored.append((score, fm))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [e for _, e in scored[:max_results]]

    def list_all_entries(self, *, category: str | None = None) -> list[dict]:
        """跨用户列出所有条目 (含 frontmatter)。"""
        results = []
        for user in self.get_all_users():
            for entry in self.list_entries(user):
                if category and entry.get("category") != category:
                    continue
                entry["_user"] = user
                results.append(entry)
        return results

    def get_stats(self) -> dict:
        """聚合统计: 总数/分类/用户分布。"""
        all_entries = self.list_all_entries()
        by_category: dict[str, int] = {}
        by_user: dict[str, int] = {}
        for e in all_entries:
            cat = e.get("category", "未分类")
            by_category[cat] = by_category.get(cat, 0) + 1
            user = e.get("_user", "unknown")
            by_user[user] = by_user.get(user, 0) + 1
        return {
            "total": len(all_entries),
            "by_category": by_category,
            "by_user": by_user,
            "pipeline": self.pipeline,
            "domain": self.domain,
        }
