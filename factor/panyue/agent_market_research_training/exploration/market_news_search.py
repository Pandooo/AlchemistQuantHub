"""多源工具侧 PIT 新闻检索；不维护会话或用户状态。"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.matrix import MatrixAdapter

from .config import ConfigBound, ProjectConfig

EVENT_LIST_ENCODING = "ascii_record_separator_v1"
EVENT_LIST_SEPARATOR = "\x1e"


class MarketNewsSearchError(RuntimeError):
    """新闻 corpus、查询参数或 PIT 合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _sha256_json(value: Any) -> str:
    return sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _normalize_keyword(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", str(value)).lower()
    return re.sub(r"\s+", " ", normalized).strip()


def _as_string(value: Any) -> str:
    if value is None:
        return ""
    try:
        if bool(pd.isna(value)):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value)


def _as_string_list(value: Any, *, limit: int = 16) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        values = value.split(EVENT_LIST_SEPARATOR) if value else []
    elif isinstance(value, (list, tuple)):
        values = value
    elif hasattr(value, "tolist"):
        converted = value.tolist()
        values = converted if isinstance(converted, list) else [converted]
    else:
        values = [value]
    return [text for item in values[:limit] if (text := _as_string(item).strip())]


def _as_int(value: Any, *, default: int = 0) -> int:
    try:
        if value is None or bool(pd.isna(value)):
            return default
    except (TypeError, ValueError):
        pass
    return int(value)


def _bounded_string(value: Any, *, max_chars: int) -> tuple[str, bool]:
    text = _as_string(value)
    if len(text) <= int(max_chars):
        return text, False
    return text[: int(max_chars)], True


@dataclass(frozen=True)
class CorpusSource:
    adapter_name: str
    matrix_name: str
    corpus_version: str
    manifest: Mapping[str, Any]


class MarketNewsSearch(ConfigBound):
    """从 matrix 层 corpus 做有界、确定性、无状态查询。"""

    _SCAN_COLUMNS = [
        "operation",
        "is_active",
        "title",
        "summary",
        "title_norm",
        "search_text_norm",
        "source",
        "url",
        "whitelist_flag",
        "max_event_importance",
        "distinct_event_count",
        "event_codes",
        "event_names",
        "has_summary",
        "content_fingerprint64",
    ]

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        adapter: MatrixAdapter | None = None,
    ) -> None:
        super().__init__(cfg)
        self.adapter = adapter or MatrixAdapter(code_style="ricequant")

    def _tool_config(self, cfg: ProjectConfig) -> Mapping[str, Any]:
        self.require_config(cfg)
        value = cfg.get("data.market_tools.smartag_news")
        if not isinstance(value, Mapping):
            raise MarketNewsSearchError("data.market_tools.smartag_news 必须是 mapping")
        return value

    def _corpus_sources(
        self,
        cfg: ProjectConfig,
    ) -> tuple[str, tuple[CorpusSource, ...]]:
        tool = self._tool_config(cfg)
        adapters = tool.get("source_adapters")
        if not isinstance(adapters, Mapping):
            raise MarketNewsSearchError("新闻 source_adapters 必须是 mapping")
        sources: list[CorpusSource] = []
        for adapter_name, adapter_cfg in adapters.items():
            if not isinstance(adapter_cfg, Mapping):
                raise MarketNewsSearchError(
                    f"新闻 source adapter {adapter_name!r} 必须是 mapping"
                )
            if not bool(adapter_cfg.get("enabled")) or not bool(
                adapter_cfg.get("search_enabled")
            ):
                continue
            name = str(adapter_cfg.get("corpus_matrix") or "")
            if not name:
                raise MarketNewsSearchError(
                    f"新闻 source adapter {adapter_name!r} 缺 corpus_matrix"
                )
            matrix_path = self.adapter.matrix_path(name, warn_stale=False)
            path = Path(matrix_path) / "_build_manifest.json"
            if not path.is_file():
                raise MarketNewsSearchError(
                    f"新闻 source adapter {adapter_name!r} 缺 build manifest: {path}"
                )
            try:
                manifest = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise MarketNewsSearchError(
                    f"新闻 source adapter {adapter_name!r} manifest 非法: {path}"
                ) from exc
            if (
                manifest.get("schema_version")
                != "market_news_search_corpus_manifest.v1"
                or manifest.get("matrix_name") != name
                or manifest.get("topic_tagging") is not False
                or manifest.get("active_training_channel") is not False
                or manifest.get("event_list_encoding") != EVENT_LIST_ENCODING
            ):
                raise MarketNewsSearchError(
                    f"新闻 source adapter {adapter_name!r} manifest 身份不合规"
                )
            corpus_version = str(manifest.get("corpus_version") or "")
            if len(corpus_version) != 64:
                raise MarketNewsSearchError(
                    f"新闻 source adapter {adapter_name!r} corpus_version 缺失或非法"
                )
            sources.append(
                CorpusSource(
                    adapter_name=str(adapter_name),
                    matrix_name=name,
                    corpus_version=corpus_version,
                    manifest=manifest,
                )
            )
        if not sources:
            raise MarketNewsSearchError("没有启用且可检索的新闻 source adapter")
        identity = {
            source.adapter_name: {
                "matrix_name": source.matrix_name,
                "corpus_version": source.corpus_version,
            }
            for source in sources
        }
        return _sha256_json(identity), tuple(sources)

    @staticmethod
    def _resolve_as_of(
        value: str,
        *,
        timezone: str,
    ) -> pd.Timestamp:
        text = str(value).strip()
        if not text:
            raise MarketNewsSearchError("as_of 必填，禁止隐式使用当前时间")
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
                return pd.Timestamp(text, tz=timezone) + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
            timestamp = pd.Timestamp(text)
        except (TypeError, ValueError) as exc:
            raise MarketNewsSearchError(f"as_of 不是合法 ISO-8601 日期/时间: {value!r}") from exc
        if timestamp.tzinfo is None:
            return timestamp.tz_localize(
                timezone,
                ambiguous="raise",
                nonexistent="raise",
            )
        return timestamp.tz_convert(timezone)

    @staticmethod
    def _normalize_keywords(
        values: Sequence[str] | None,
        *,
        max_keywords: int,
        max_keyword_chars: int,
    ) -> tuple[str, ...]:
        normalized = tuple(
            dict.fromkeys(keyword for value in values or () if (keyword := _normalize_keyword(str(value))))
        )
        if len(normalized) > int(max_keywords):
            raise MarketNewsSearchError(f"keywords 最多 {int(max_keywords)} 个")
        if any(len(keyword) > int(max_keyword_chars) for keyword in normalized):
            raise MarketNewsSearchError(f"单个 keyword 最多 {int(max_keyword_chars)} 个字符")
        return normalized

    @staticmethod
    def _keyword_candidates(
        frame: pd.DataFrame,
        *,
        keywords: tuple[str, ...],
        match_mode: str,
    ) -> pd.DataFrame:
        text = frame["search_text_norm"].fillna("").astype("string")
        title = frame["title_norm"].fillna("").astype("string")
        text_hits = [text.str.contains(keyword, regex=False, na=False) for keyword in keywords]
        title_hits = [title.str.contains(keyword, regex=False, na=False) for keyword in keywords]
        mask = text_hits[0].copy()
        for hit in text_hits[1:]:
            mask = mask & hit if match_mode == "all" else mask | hit
        selected = frame.loc[mask].copy()
        if selected.empty:
            return selected
        selected["_all_keywords_in_title"] = True
        selected["_title_hit_count"] = 0
        selected["_total_occurrence_count"] = 0
        for keyword, title_hit in zip(
            keywords,
            title_hits,
            strict=True,
        ):
            selected["_all_keywords_in_title"] &= title_hit.loc[selected.index]
            selected["_title_hit_count"] += title_hit.loc[selected.index].astype("int16")
            selected["_total_occurrence_count"] += (
                text.loc[selected.index].str.count(re.escape(keyword)).fillna(0).astype("int32")
            )
        return selected

    @staticmethod
    def _rank(
        frame: pd.DataFrame,
        *,
        mode: str,
        reserve: int,
    ) -> pd.DataFrame:
        if frame.empty:
            return frame
        flat = frame.reset_index()
        # 排序辅助列不得覆盖原始证据；否则缺失重要度会在返回结果中泄漏为 -1。
        flat["_rank_whitelist"] = pd.to_numeric(
            flat["whitelist_flag"],
            errors="coerce",
        ).fillna(0)
        flat["_rank_importance"] = pd.to_numeric(
            flat["max_event_importance"],
            errors="coerce",
        ).fillna(-1)
        flat["_rank_event_count"] = pd.to_numeric(
            flat["distinct_event_count"],
            errors="coerce",
        ).fillna(0)
        flat["_rank_has_summary"] = flat["has_summary"].fillna(False).astype(bool)
        breadth = (
            flat["related_security_count"]
            if "related_security_count" in flat.columns
            else pd.Series(0, index=flat.index)
        )
        flat["_rank_market_breadth"] = pd.to_numeric(
            breadth,
            errors="coerce",
        ).fillna(0)
        if mode == "keyword":
            columns = [
                "_all_keywords_in_title",
                "_title_hit_count",
                "_total_occurrence_count",
                "_rank_importance",
                "_rank_whitelist",
                "_rank_market_breadth",
                "ann_date",
                "document_id",
            ]
            ascending = [False, False, False, False, False, False, False, True]
        else:
            columns = [
                "_rank_importance",
                "_rank_whitelist",
                "_rank_event_count",
                "_rank_market_breadth",
                "_rank_has_summary",
                "ann_date",
                "document_id",
            ]
            ascending = [False, False, False, False, False, False, True]
        ranked = (
            flat.sort_values(
                columns,
                ascending=ascending,
                kind="stable",
                na_position="last",
            )
            .head(reserve)
            .set_index(["ann_date", "biz_date", "document_id"])
        )
        return ranked.drop(
            columns=[
                "_rank_whitelist",
                "_rank_importance",
                "_rank_event_count",
                "_rank_market_breadth",
                "_rank_has_summary",
            ],
            errors="ignore",
        )

    @staticmethod
    def _merge_top(
        current: pd.DataFrame | None,
        incoming: pd.DataFrame,
        *,
        mode: str,
        reserve: int,
    ) -> pd.DataFrame | None:
        if incoming.empty:
            return current
        combined = incoming if current is None or current.empty else pd.concat([current, incoming])
        return MarketNewsSearch._rank(
            combined,
            mode=mode,
            reserve=reserve,
        )

    @staticmethod
    def _item(
        row: pd.Series,
        index: tuple[Any, ...],
        mode: str,
        *,
        max_title_chars: int,
        max_summary_chars: int,
        max_event_tags: int,
    ) -> dict[str, Any]:
        ann_date, biz_date, document_id = index
        title, title_truncated = _bounded_string(
            row.get("title"),
            max_chars=max_title_chars,
        )
        summary, summary_truncated = _bounded_string(
            row.get("summary"),
            max_chars=max_summary_chars,
        )
        ranking = {
            "whitelist_flag": _as_int(row.get("whitelist_flag")),
            "max_event_importance": (
                None if pd.isna(row.get("max_event_importance")) else int(row["max_event_importance"])
            ),
            "distinct_event_count": _as_int(row.get("distinct_event_count")),
            "related_security_count": _as_int(
                row.get("related_security_count")
            ),
            "has_summary": bool(row.get("has_summary")),
        }
        if mode == "keyword":
            ranking.update(
                {
                    "all_keywords_in_title": bool(row.get("_all_keywords_in_title")),
                    "title_hit_count": int(_as_int(row.get("_title_hit_count"))),
                    "total_occurrence_count": int(_as_int(row.get("_total_occurrence_count"))),
                }
            )
        return {
            "document_id": str(document_id),
            "source_adapter": _as_string(row.get("_source_adapter")),
            "ann_date": pd.Timestamp(ann_date).isoformat(),
            "biz_date": pd.Timestamp(biz_date).isoformat(),
            "title": title,
            "summary": summary,
            "source": _as_string(row.get("source")),
            "url": _as_string(row.get("url")),
            "event_codes": _as_string_list(
                row.get("event_codes"),
                limit=max_event_tags,
            ),
            "event_names": _as_string_list(
                row.get("event_names"),
                limit=max_event_tags,
            ),
            "ranking_evidence": ranking,
            "content_fingerprint64": str(_as_int(row.get("content_fingerprint64"))),
            "content_truncated": bool(title_truncated or summary_truncated),
        }

    def search(
        self,
        cfg: ProjectConfig,
        *,
        as_of: str,
        lookback_days: int,
        keywords: Sequence[str] | None = None,
        match_mode: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """执行一次完全由参数和 corpus version 决定的查询。"""
        tool = self._tool_config(cfg)
        search_cfg = tool["search"]
        horizon_cfg = cfg.get("project.study_horizon")
        if not isinstance(horizon_cfg, Mapping):
            raise MarketNewsSearchError("project.study_horizon 必须是 mapping")
        timezone = str(search_cfg["timezone"])
        resolved_as_of = self._resolve_as_of(
            as_of,
            timezone=timezone,
        )
        latest_news_as_of = self._resolve_as_of(
            str(horizon_cfg["latest_news_as_of"]),
            timezone=timezone,
        )
        end_exclusive = pd.Timestamp(
            str(horizon_cfg["end_exclusive"])
        ).tz_localize(
            timezone,
            ambiguous="raise",
            nonexistent="raise",
        )
        if resolved_as_of > latest_news_as_of or resolved_as_of >= end_exclusive:
            raise MarketNewsSearchError(
                "OUTSIDE_FROZEN_RESEARCH_HORIZON: "
                f"as_of={resolved_as_of.isoformat()}; "
                f"latest_supported={latest_news_as_of.isoformat()}; "
                f"end_exclusive={end_exclusive.isoformat()}"
            )
        corpus_version, corpus_sources = self._corpus_sources(cfg)
        try:
            lookback = int(lookback_days)
        except (TypeError, ValueError) as exc:
            raise MarketNewsSearchError("lookback_days 必须是整数") from exc
        minimum = int(search_cfg["min_lookback_days"])
        maximum = int(search_cfg["max_lookback_days"])
        if not minimum <= lookback <= maximum:
            raise MarketNewsSearchError(f"lookback_days 必须在 {minimum}..{maximum}")
        resolved_keywords = self._normalize_keywords(
            keywords,
            max_keywords=int(search_cfg["max_keywords"]),
            max_keyword_chars=int(search_cfg["max_keyword_chars"]),
        )
        resolved_mode = str(match_mode or search_cfg["default_match_mode"]).lower()
        if resolved_mode not in tuple(search_cfg["allowed_match_modes"]):
            raise MarketNewsSearchError("match_mode 只能是 all 或 any")
        resolved_limit = int(search_cfg["default_limit"] if limit is None else limit)
        if not 1 <= resolved_limit <= int(search_cfg["max_limit"]):
            raise MarketNewsSearchError(f"limit 必须在 1..{search_cfg['max_limit']}")
        mode = "keyword" if resolved_keywords else "important"
        left_boundary = resolved_as_of - pd.Timedelta(days=lookback)
        reserve = min(
            int(search_cfg["max_limit"]),
            resolved_limit * int(search_cfg["candidate_reserve_multiplier"]),
        )
        top: pd.DataFrame | None = None
        matched_count = 0
        for source in corpus_sources:
            revision_frames: list[pd.DataFrame] = []
            source_top: pd.DataFrame | None = None
            source_matched_count = 0
            has_revisions = bool(
                source.manifest.get("has_revisions_or_tombstones")
            )
            scan_columns = list(self._SCAN_COLUMNS)
            if "related_security_count" in tuple(
                source.manifest.get("ranking_fields") or ()
            ):
                scan_columns.append("related_security_count")
            for frame in self.adapter.iter_frame_batches(
                source.matrix_name,
                start=left_boundary,
                end=resolved_as_of,
                columns=scan_columns,
                batch_size=int(search_cfg["scan_batch_size"]),
                warn_stale=False,
                translate_output=False,
            ):
                ann = pd.DatetimeIndex(
                    pd.to_datetime(frame.index.get_level_values("ann_date"))
                )
                frame = frame.loc[
                    (ann > left_boundary) & (ann <= resolved_as_of)
                ]
                if frame.empty:
                    continue
                frame = frame.copy()
                frame["_source_adapter"] = source.adapter_name
                if has_revisions:
                    revision_frames.append(frame)
                    continue
                frame = frame.loc[
                    frame["is_active"].fillna(False).astype(bool)
                ]
                if mode == "keyword":
                    frame = self._keyword_candidates(
                        frame,
                        keywords=resolved_keywords,
                        match_mode=resolved_mode,
                    )
                source_matched_count += len(frame)
                source_top = self._merge_top(
                    source_top,
                    frame,
                    mode=mode,
                    reserve=reserve,
                )

            if has_revisions and revision_frames:
                replay = pd.concat(revision_frames).sort_index(kind="stable")
                flat = replay.reset_index().sort_values(
                    ["ann_date", "document_id"],
                    kind="stable",
                )
                latest = flat.drop_duplicates("document_id", keep="last")
                replay = latest.set_index(
                    ["ann_date", "biz_date", "document_id"]
                )
                replay = replay.loc[
                    replay["is_active"].fillna(False).astype(bool)
                ]
                if mode == "keyword":
                    replay = self._keyword_candidates(
                        replay,
                        keywords=resolved_keywords,
                        match_mode=resolved_mode,
                    )
                source_matched_count = len(replay)
                source_top = self._rank(
                    replay,
                    mode=mode,
                    reserve=reserve,
                )

            matched_count += source_matched_count
            if source_top is not None:
                top = self._merge_top(
                    top,
                    source_top,
                    mode=mode,
                    reserve=reserve,
                )

        ranked = pd.DataFrame() if top is None else self._rank(top, mode=mode, reserve=resolved_limit)
        query_identity = {
            "contract_version": str(search_cfg["contract_version"]),
            "study_horizon": {
                "sealed_years": [int(year) for year in horizon_cfg["sealed_years"]],
                "latest_news_as_of": latest_news_as_of.isoformat(),
                "end_exclusive": end_exclusive.isoformat(),
            },
            "corpus_version": corpus_version,
            "corpus_sources": [
                {
                    "adapter": source.adapter_name,
                    "matrix_name": source.matrix_name,
                    "corpus_version": source.corpus_version,
                }
                for source in corpus_sources
            ],
            "as_of": resolved_as_of.isoformat(),
            "window_left_exclusive": left_boundary.isoformat(),
            "lookback_days": lookback,
            "keywords": list(resolved_keywords),
            "match_mode": resolved_mode,
            "limit": resolved_limit,
        }
        query_hash = _sha256_json(query_identity)
        max_chars = int(search_cfg["max_result_chars"])
        items: list[dict[str, Any]] = []
        truncated = matched_count > resolved_limit
        for index, row in ranked.iterrows():
            item = self._item(
                row,
                index,
                mode,
                max_title_chars=int(search_cfg["max_item_title_chars"]),
                max_summary_chars=int(search_cfg["max_item_summary_chars"]),
                max_event_tags=int(search_cfg["max_event_tags"]),
            )
            candidate = {
                "query": query_identity,
                "items": [*items, item],
            }
            if len(_canonical_json(candidate)) > max_chars:
                truncated = True
                break
            items.append(item)
        result_without_hash = {
            "schema_version": "market_news_search_result.v1",
            "mode": mode,
            "resolved_window": {
                "left_exclusive": left_boundary.isoformat(),
                "right_inclusive": resolved_as_of.isoformat(),
                "timezone": str(search_cfg["timezone"]),
                "lookback_days": lookback,
            },
            "keywords": list(resolved_keywords),
            "match_mode": resolved_mode,
            "corpus_version": corpus_version,
            "corpus_sources": query_identity["corpus_sources"],
            "study_horizon": query_identity["study_horizon"],
            "query_hash": query_hash,
            "matched_count": matched_count,
            "returned_count": len(items),
            "items": items,
            "truncated": truncated,
        }
        return {
            **result_without_hash,
            "result_hash": _sha256_json(result_without_hash),
        }


# 兼容 v1.3.0 已发布的类名；实现已升级为多 source adapter。
SmartagMarketNewsSearch = MarketNewsSearch
