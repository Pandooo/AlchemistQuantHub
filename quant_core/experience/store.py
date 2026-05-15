"""ExperienceStore / ExperienceRetriever — 三级结构 + 简单语义检索.

目录布局 (与 factor experience skill 同款):
    .data/experience/{domain}/{user}/INDEX.md          ← 顶层索引 (可选)
    .data/experience/{domain}/{user}/SUMMARY.md        ← 用户总结
    .data/experience/{domain}/{user}/entries/*.md       ← 单条经验
    .data/experience/{domain}/{user}/{strategies|factors|models}/{name}_{ver}.md ← 单条版本笔记
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


EXPERIENCE_ROOT = Path(".data/experience")


@dataclass
class ExperienceEntry:
    path: Path
    domain: str
    user: str
    keywords: list[str] = field(default_factory=list)
    title: str = ""
    body_excerpt: str = ""

    def matches(self, query_tokens: set[str]) -> float:
        """简单评分: 命中 keywords token / title token / body token 数 加权."""
        if not query_tokens:
            return 0.0
        kw_set = {k.lower() for k in self.keywords}
        title_tokens = set(re.findall(r"[a-zA-Z_一-鿿]+", self.title.lower()))
        body_tokens = set(re.findall(r"[a-zA-Z_一-鿿]+", self.body_excerpt.lower()))
        score = 0.0
        for t in query_tokens:
            tl = t.lower()
            if tl in kw_set:
                score += 3.0
            if tl in title_tokens:
                score += 2.0
            if tl in body_tokens:
                score += 1.0
        return score


@dataclass
class ExperienceStore:
    domain: str   # "factor" / "strategy" / "model"
    user: str = "default"
    root: Path = EXPERIENCE_ROOT

    @property
    def user_dir(self) -> Path:
        return self.root / self.domain / self.user

    def ensure_structure(self) -> None:
        d = self.user_dir
        (d / "entries").mkdir(parents=True, exist_ok=True)
        # domain-specific 版本笔记目录
        notes_subdir = {"factor": "factors", "strategy": "strategies", "model": "models"}.get(self.domain, "items")
        (d / notes_subdir).mkdir(parents=True, exist_ok=True)
        summary = d / "SUMMARY.md"
        if not summary.exists():
            summary.write_text(f"# SUMMARY — {self.user} @ {self.domain}\n\n> 本文件记录用户经验总结, 由 `/auto-{self.domain}:experience` 维护.\n",
                              encoding="utf-8")

    def list_entries(self) -> list[ExperienceEntry]:
        out: list[ExperienceEntry] = []
        d = self.user_dir / "entries"
        if not d.exists():
            return out
        for md in sorted(d.glob("*.md")):
            entry = _parse_entry(md, self.domain, self.user)
            if entry:
                out.append(entry)
        # 同时收集 factors/ strategies/ models/ 下版本笔记 (轻量, 也参与检索)
        for sub in ("factors", "strategies", "models"):
            sd = self.user_dir / sub
            if not sd.exists():
                continue
            for md in sorted(sd.glob("*.md")):
                entry = _parse_entry(md, self.domain, self.user)
                if entry:
                    out.append(entry)
        return out


@dataclass
class ExperienceRetriever:
    """按 domain 查询经验. 跨 user 时, 设 user='*' (扫所有 user 目录)."""

    domain: str
    user: str = "*"
    root: Path = EXPERIENCE_ROOT

    def retrieve(
        self,
        *,
        keywords: list[str] | None = None,
        theme: str | None = None,
        sub_logic: str | None = None,
        phase: str = "spec",
        top_k: int = 5,
    ) -> list[tuple[ExperienceEntry, float]]:
        """检索匹配的经验, 返 [(entry, score)] 按 score 降序, 截 top_k.

        语义: token bag-of-words 匹配 keywords + title + body. phase 不影响检索逻辑,
        仅供主 agent 在不同阶段 (spec/construct/align) 标记调用上下文.
        """
        query = set(keywords or [])
        if theme:
            query.add(theme)
        if sub_logic:
            query.add(sub_logic)
        if not query:
            return []
        all_entries = self._scan_all_users()
        scored: list[tuple[ExperienceEntry, float]] = []
        for e in all_entries:
            s = e.matches(query)
            if s > 0:
                scored.append((e, s))
        scored.sort(key=lambda kv: kv[1], reverse=True)
        return scored[:top_k]

    def _scan_all_users(self) -> list[ExperienceEntry]:
        domain_dir = self.root / self.domain
        if not domain_dir.exists():
            return []
        users = [self.user] if self.user != "*" else [
            d.name for d in domain_dir.iterdir() if d.is_dir()
        ]
        out: list[ExperienceEntry] = []
        for u in users:
            out.extend(ExperienceStore(domain=self.domain, user=u, root=self.root).list_entries())
        return out


def _parse_entry(path: Path, domain: str, user: str) -> ExperienceEntry | None:
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001
        return None
    title = ""
    m = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    if m:
        title = m.group(1).strip()
    # 关键词从 frontmatter keywords: [a, b, c] 或 markdown "**keywords**: a, b" 提取
    keywords: list[str] = []
    m2 = re.search(r"keywords\s*:\s*\[([^\]]+)\]", text, re.IGNORECASE)
    if m2:
        keywords = [k.strip().strip('"').strip("'") for k in m2.group(1).split(",") if k.strip()]
    else:
        m3 = re.search(r"\*\*keywords\*\*\s*:\s*([^\n]+)", text, re.IGNORECASE)
        if m3:
            keywords = [k.strip() for k in re.split(r"[,，]", m3.group(1)) if k.strip()]
    excerpt = text[:1500]
    return ExperienceEntry(
        path=path, domain=domain, user=user.split("/")[-1] if "/" in user else user,
        keywords=keywords, title=title, body_excerpt=excerpt,
    )
