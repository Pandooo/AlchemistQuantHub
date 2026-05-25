"""文献库消费层三池管理器 (parquet 存储)。

纯 Python 模块, 不依赖 Web 框架。三种使用方式:
- 研究员: 在 CC 交互模式中让 Claude 调用
- 一般用户: Web 文献库页面操作
- Agent: 通过 skill 自动调用

存储: 每个池一个 parquet 文件, 读写性能优于 YAML。

设计原则:
- triage: 待粗读队列 (有 status 字段 pending/reading)
- research: 适合研究的候选池 (**只存"是否值得研究", 不存研究状态**)
- discard: 不予研究的废弃池

研究是否真正发生 / 由谁推进 / 链接到哪个 factor/strategy, 这些由
factor/research/<n> 与 strategy/research/<n> 目录的存在性自然反映,
不再在本池内冗余记录。

路径布局 (AQH):
- 代码: agent/skills/literature/literature/pool_manager.py
- 数据: .data/literature/pools/
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)

# AQH 项目根: agent/skills/literature/literature/pool_manager.py → parents[4]
_PROJECT_ROOT = Path(__file__).resolve().parents[4]
_LITERATURE_ROOT = _PROJECT_ROOT / ".data" / "literature"
_POOLS_DIR = _LITERATURE_ROOT / "pools"

# 各池的列定义 (research 不再含 linked_research / worker_assigned, 由调用方按需在外部维护研究状态)
_TRIAGE_COLS = ["doc_id", "source", "title", "screened_at", "screened_by", "screen_reason", "priority", "status"]
_DISCARD_COLS = ["doc_id", "source", "title", "discarded_at", "discarded_by", "discard_phase", "reason"]
_RESEARCH_COLS = ["doc_id", "source", "title", "promoted_at", "promoted_by", "review_summary"]

_POOL_COLS = {
    "triage": _TRIAGE_COLS,
    "discard": _DISCARD_COLS,
    "research": _RESEARCH_COLS,
}


class PoolManager:
    """文献库消费层三池的 CRUD 操作 (parquet 存储)。"""

    def __init__(self, pools_dir: Path | None = None) -> None:
        self.pools_dir = pools_dir or _POOLS_DIR
        self.pools_dir.mkdir(parents=True, exist_ok=True)

    # -- 读写 --

    def _read_pool(self, name: str) -> pd.DataFrame:
        path = self.pools_dir / f"{name}.parquet"
        if not path.exists():
            return pd.DataFrame(columns=_POOL_COLS.get(name, ["doc_id"]))
        try:
            return pd.read_parquet(path)
        except Exception:
            return pd.DataFrame(columns=_POOL_COLS.get(name, ["doc_id"]))

    def _write_pool(self, name: str, df: pd.DataFrame) -> None:
        path = self.pools_dir / f"{name}.parquet"
        df.to_parquet(path, index=False)

    def _pool_to_dicts(self, name: str) -> list[dict[str, Any]]:
        """读取池并转为 dict 列表 (供 API 使用, NaN 转 None)。"""
        df = self._read_pool(name)
        if df.empty:
            return []
        df = df.astype(object).where(df.notna(), None)
        return df.to_dict("records")

    # -- 初检池 --

    def add_to_triage(self, doc_id: str, source: str = "", title: str = "",
                      screened_by: str = "agent", screen_reason: str = "",
                      priority: str = "normal") -> None:
        """添加到初检池。doc_id 已存在则跳过。"""
        df = self._read_pool("triage")
        if not df.empty and doc_id in df["doc_id"].values:
            return
        new = pd.DataFrame([{
            "doc_id": doc_id, "source": source, "title": title,
            "screened_at": datetime.now().isoformat(timespec="seconds"),
            "screened_by": screened_by, "screen_reason": screen_reason,
            "priority": priority, "status": "pending",
        }])
        self._write_pool("triage", pd.concat([new, df], ignore_index=True))

    def get_triage_queue(self) -> list[dict[str, Any]]:
        return self._pool_to_dicts("triage")

    def mark_reading(self, doc_id: str) -> None:
        df = self._read_pool("triage")
        df.loc[df["doc_id"] == doc_id, "status"] = "reading"
        self._write_pool("triage", df)

    def mark_pending(self, doc_id: str) -> None:
        df = self._read_pool("triage")
        df.loc[df["doc_id"] == doc_id, "status"] = "pending"
        self._write_pool("triage", df)

    # -- 废弃池 --

    def add_to_discard(self, doc_id: str, source: str = "", title: str = "",
                       discarded_by: str = "agent", discard_phase: str = "manual",
                       reason: str = "") -> None:
        df = self._read_pool("discard")
        if not df.empty and doc_id in df["doc_id"].values:
            return
        new = pd.DataFrame([{
            "doc_id": doc_id, "source": source, "title": title,
            "discarded_at": datetime.now().isoformat(timespec="seconds"),
            "discarded_by": discarded_by, "discard_phase": discard_phase,
            "reason": reason,
        }])
        self._write_pool("discard", pd.concat([new, df], ignore_index=True))

    def get_discard_list(self) -> list[dict[str, Any]]:
        return self._pool_to_dicts("discard")

    # -- 研究池 --

    def add_to_research(self, doc_id: str, source: str = "", title: str = "",
                        promoted_by: str = "agent", review_summary: str = "") -> None:
        df = self._read_pool("research")
        if not df.empty and doc_id in df["doc_id"].values:
            return
        new = pd.DataFrame([{
            "doc_id": doc_id, "source": source, "title": title,
            "promoted_at": datetime.now().isoformat(timespec="seconds"),
            "promoted_by": promoted_by, "review_summary": review_summary,
        }])
        self._write_pool("research", pd.concat([new, df], ignore_index=True))

    def get_research_list(self) -> list[dict[str, Any]]:
        return self._pool_to_dicts("research")

    # -- 跨池操作 --

    def promote_to_research(self, doc_id: str, summary: str, by: str = "agent") -> None:
        """从初检池提升到研究池。"""
        triage = self._read_pool("triage")
        entry = triage[triage["doc_id"] == doc_id]
        source = entry.iloc[0]["source"] if not entry.empty else ""
        title = entry.iloc[0]["title"] if not entry.empty else ""
        self._write_pool("triage", triage[triage["doc_id"] != doc_id])
        self.add_to_research(doc_id, source=source, title=title, promoted_by=by, review_summary=summary)

    def discard_from_any(self, doc_id: str, reason: str, by: str = "human") -> None:
        """从任意池废弃。"""
        source, title = "", ""
        triage = self._read_pool("triage")
        match = triage[triage["doc_id"] == doc_id]
        if not match.empty:
            source = match.iloc[0].get("source", "")
            title = match.iloc[0].get("title", "")
            self._write_pool("triage", triage[triage["doc_id"] != doc_id])
        research = self._read_pool("research")
        match = research[research["doc_id"] == doc_id]
        if not match.empty:
            source = source or match.iloc[0].get("source", "")
            title = title or match.iloc[0].get("title", "")
            self._write_pool("research", research[research["doc_id"] != doc_id])
        phase = "manual" if by == "human" else "review"
        self.add_to_discard(doc_id, source=source, title=title, discarded_by=by, discard_phase=phase, reason=reason)

    def restore_from_discard(self, doc_id: str, target: str = "triage", by: str = "human") -> None:
        """从废弃池恢复。"""
        discard = self._read_pool("discard")
        match = discard[discard["doc_id"] == doc_id]
        if match.empty:
            return
        source = match.iloc[0].get("source", "")
        title = match.iloc[0].get("title", "")
        self._write_pool("discard", discard[discard["doc_id"] != doc_id])
        if target == "research":
            self.add_to_research(doc_id, source=source, title=title, promoted_by=by, review_summary=f"from discard (by {by})")
        else:
            self.add_to_triage(doc_id, source=source, title=title, screened_by=by, screen_reason=f"from discard (by {by})")

    # -- 统计 --

    def get_stats(self) -> dict[str, Any]:
        triage = self._read_pool("triage")
        discard = self._read_pool("discard")
        research = self._read_pool("research")
        return {
            "triage_count": len(triage),
            "discard_count": len(discard),
            "research_count": len(research),
        }

    def find_doc_pool(self, doc_id: str) -> str | None:
        for name in ("triage", "discard", "research"):
            df = self._read_pool(name)
            if not df.empty and doc_id in df["doc_id"].values:
                return name
        return None
