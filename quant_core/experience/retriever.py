"""ExperienceRetriever — main agent 经验检索逻辑。

替代旧版 subagent 检索协议, 由 main agent 直接调用。
"""

from __future__ import annotations

from quant_core.experience.store import ExperienceStore


class ExperienceRetriever:
    """经验检索器。"""

    def __init__(self, store: ExperienceStore | None = None):
        self.store = store or ExperienceStore()

    def retrieve(
        self,
        user: str,
        phase: str,
        concern: str,
        *,
        max_results: int = 5,
        cross_user: bool = True,
    ) -> list[dict]:
        """按阶段和关注点检索相关经验。

        匹配维度 (5 维):
          1. 策略/因子类型相似
          2. 数据源相同
          3. 问题模式相似
          4. 技术手段相关
          5. 来源策略/因子相关

        Parameters
        ----------
        user : str
            当前用户名
        phase : str
            调用阶段 (spec / construct / align)
        concern : str
            关注点描述, 空格分隔的关键词
        max_results : int
            最大返回条数
        cross_user : bool
            是否扩展检索其他用户

        Returns
        -------
        list[dict]
            每项含 entry_file / tag / category / title / relevance
        """
        keywords = concern.split()
        if phase:
            keywords.append(phase)

        results = self.store.search(user, keywords, max_results=max_results)

        if cross_user and len(results) < max_results:
            remaining = max_results - len(results)
            seen_files = {r["_file"] for r in results}
            for other_user in self.store.get_all_users():
                if other_user == user:
                    continue
                extra = self.store.search(other_user, keywords, max_results=remaining)
                for e in extra:
                    if e["_file"] not in seen_files:
                        results.append(e)
                        seen_files.add(e["_file"])
                        if len(results) >= max_results:
                            break
                if len(results) >= max_results:
                    break

        formatted = []
        for entry in results:
            title_line = ""
            path = entry.get("_path", "")
            if path:
                try:
                    from pathlib import Path
                    text = Path(path).read_text(encoding="utf-8")
                    for line in text.splitlines():
                        if line.startswith("# "):
                            title_line = line[2:].strip()
                            break
                except Exception:
                    pass
            formatted.append({
                "entry_file": entry.get("_file", ""),
                "tag": entry.get("tag", ""),
                "category": entry.get("category", ""),
                "title": title_line,
                "pipeline": self.store.pipeline,
                "domain": self.store.domain,
                "relevance": f"keywords matched for phase={phase}",
            })
        return formatted

    def retrieve_general(
        self,
        query: str,
        *,
        pipeline: str | None = None,
        domain: str | None = None,
        category: str | None = None,
        max_results: int = 5,
    ) -> list[dict]:
        """通用检索 — 脱离 phase, 支持跨 pipeline。MCP server 主力接口。"""
        keywords = query.split()
        if not keywords:
            return []

        pipelines = (
            [pipeline]
            if pipeline
            else [ExperienceStore.pipeline_for_domain(domain)]
            if domain
            else [
                "auto-factor",
                "auto-factor-replicate",
                "auto-strategy",
                "auto-strategy-replicate",
                "auto-model",
                "auto-quant-core",
                "auto-scaffold",
                "shared",
            ]
        )
        all_results: list[dict] = []

        for p in pipelines:
            store = ExperienceStore(pipeline=p)
            matches = store.search_fulltext(
                keywords, max_results=max_results, category=category
            )
            for entry in matches:
                title_line = ""
                path = entry.get("_path", "")
                if path:
                    try:
                        from pathlib import Path as _P
                        text = _P(path).read_text(encoding="utf-8")
                        for line in text.splitlines():
                            if line.startswith("# "):
                                title_line = line[2:].strip()
                                break
                    except Exception:
                        pass
                all_results.append({
                    "entry_file": entry.get("_file", ""),
                    "tag": entry.get("tag", ""),
                    "category": entry.get("category", ""),
                    "title": title_line,
                    "pipeline": p,
                    "domain": store.domain,
                    "user": entry.get("_user", ""),
                })

        return all_results[:max_results]
