"""冻结多快照 Topic/held-out 标签并发布 BaseMatrix 可消费的投影 staging。"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.matrix import MatrixAdapter
from quant_core.runtime import resolve_cache_dir

from .config import V4ConfigBound, V4ConfigError, V4ProjectConfig
from .lineage import accepted_topic_config_hashes, resolve_topic_root


class V4ProjectionError(RuntimeError):
    """投影口径、Registry、held-out、源 Matrix 或发布指针不闭合。"""


SOURCE_CHANNELS = {
    "title": "mac_cn_doc_research_pit_title",
    "body": "mac_cn_doc_research_pit_body",
    "summary": "mac_cn_doc_research_pit_summary",
}
PROJECTION_SCHEMA = "v4_matrix_projection.v1"
PUBLISHED_POINTER = "published_matrix_projection.json"
INDEX_NAMES = ("ann_date", "biz_date", "document_id")
STATIC_POLICIES = frozenset({"birth_snapshot_primary", "final_fit_snapshot_primary"})


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(
                dict(value),
                handle,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    return path


def _json_object(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V4ProjectionError(f"投影依赖不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise V4ProjectionError(f"投影依赖 JSON 非法: {path}") from exc
    if not isinstance(value, dict):
        raise V4ProjectionError(f"投影依赖顶层必须为 object: {path}")
    return value


def matrix_frame_hash(frame: pd.DataFrame) -> str:
    """与 matrix 构建侧相同的矢量 frame identity。"""

    ordered = frame.sort_index(kind="stable")
    payload = {
        "index_names": list(map(str, ordered.index.names)),
        "columns": list(map(str, ordered.columns)),
        "dtypes": [str(dtype) for dtype in ordered.dtypes],
        "row_count": len(ordered),
    }
    digest = hashlib.sha256(_canonical_json(payload).encode("utf-8"))
    digest.update(
        pd.util.hash_pandas_object(
            ordered,
            index=True,
            categorize=True,
        )
        .to_numpy(dtype="uint64", copy=False)
        .tobytes()
    )
    return digest.hexdigest()


DISPOSITION_SCHEMA = "text_integrity_disposition.v1"


def _load_text_integrity_disposition(
    cfg: V4ProjectConfig,
) -> tuple[frozenset[str], frozenset[str], dict[str, Any]]:
    """按 config pin 装载 hash 自封处置清单；任何漂移一律 fail closed。"""

    try:
        pin = dict(cfg.get(cfg, "data.matrix_contract.text_integrity_disposition"))
    except V4ConfigError as exc:
        raise V4ProjectionError(
            "config 未绑定 data.matrix_contract.text_integrity_disposition"
        ) from exc
    relative = Path(str(pin.get("path") or ""))
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise V4ProjectionError("text_integrity_disposition path 越界")
    artifact_path = cfg.source_path.resolve().parent / relative
    if not artifact_path.is_file():
        raise V4ProjectionError(f"处置清单不存在: {artifact_path}")
    if _hash_file(artifact_path) != str(pin.get("file_sha256")):
        raise V4ProjectionError("处置清单 file_sha256 与 config pin 不匹配")
    artifact = _json_object(artifact_path)
    sealed = dict(artifact)
    content_sha256 = str(sealed.pop("content_sha256", ""))
    if _hash_json(sealed) != content_sha256:
        raise V4ProjectionError("处置清单自封 content_sha256 校验失败")
    if content_sha256 != str(pin.get("content_sha256")):
        raise V4ProjectionError("处置清单 content_sha256 与 config pin 不匹配")
    if artifact.get("schema_version") != DISPOSITION_SCHEMA:
        raise V4ProjectionError("处置清单 schema 漂移")
    if artifact.get("status") != "approved":
        raise V4ProjectionError("处置清单未获批准")
    effects = dict(artifact.get("effects") or {})
    supplement_rows = list(artifact.get("supplement") or ())
    demote_rows = list(artifact.get("demote") or ())
    supplement_ids = [str(row.get("document_id") or "") for row in supplement_rows]
    demote_ids = [str(row.get("document_id") or "") for row in demote_rows]
    if "" in supplement_ids or "" in demote_ids:
        raise V4ProjectionError("处置清单含空 document_id")
    if len(set(supplement_ids)) != len(supplement_ids) or len(set(demote_ids)) != len(demote_ids):
        raise V4ProjectionError("处置清单 document_id 重复")
    if set(supplement_ids) & set(demote_ids):
        raise V4ProjectionError("处置清单 supplement/demote 交叉")
    if len(supplement_ids) != int(effects.get("supplement_count", -1)):
        raise V4ProjectionError("处置清单 supplement 计数不闭合")
    if len(demote_ids) != int(effects.get("demote_count", -1)):
        raise V4ProjectionError("处置清单 demote 计数不闭合")
    eligible_before = int(effects.get("eligible_before", -1))
    eligible_after = int(effects.get("eligible_after", -1))
    demote_already_ineligible = int(effects.get("demote_already_ineligible_count", -1))
    if demote_already_ineligible < 0 or demote_already_ineligible > len(demote_ids):
        raise V4ProjectionError("处置清单 demote_already_ineligible_count 越界")
    if eligible_before - eligible_after != len(demote_ids) - demote_already_ineligible:
        raise V4ProjectionError("处置清单 eligible 前后计数与 demote 数不闭合")
    binding = {
        "approval_id": str(artifact.get("approval_id") or ""),
        "path": str(pin.get("path")),
        "content_sha256": content_sha256,
        "file_sha256": str(pin.get("file_sha256")),
        "supplement_count": len(supplement_ids),
        "demote_count": len(demote_ids),
        "demote_already_ineligible_count": demote_already_ineligible,
        "eligible_before": eligible_before,
        "eligible_after": eligible_after,
    }
    return frozenset(supplement_ids), frozenset(demote_ids), binding


AMENDMENT_SCHEMA = "unknown_catalog_content_hash_amendment.v1"


def load_unknown_catalog_content_hash_amendment(
    cfg: V4ProjectConfig,
) -> dict[tuple[str, str], str]:
    """按 config pin 装载 UNKNOWN 目录内容指纹修订；返回
    ``(document_id, catalog_content_hash) -> amended_content_hash``。
    pin 未绑定视为空修订（最严口径）；任何漂移一律 fail closed。"""

    try:
        pin = dict(
            cfg.get(
                cfg,
                "data.matrix_contract.unknown_catalog_content_hash_amendment",
            )
        )
    except V4ConfigError:
        return {}
    relative = Path(str(pin.get("path") or ""))
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise V4ProjectionError("unknown_catalog_content_hash_amendment path 越界")
    artifact_path = cfg.source_path.resolve().parent / relative
    if not artifact_path.is_file():
        raise V4ProjectionError(f"UNKNOWN 指纹修订工件不存在: {artifact_path}")
    if _hash_file(artifact_path) != str(pin.get("file_sha256")):
        raise V4ProjectionError("UNKNOWN 指纹修订工件 file_sha256 与 config pin 不匹配")
    artifact = _json_object(artifact_path)
    sealed = dict(artifact)
    content_sha256 = str(sealed.pop("content_sha256", ""))
    if _hash_json(sealed) != content_sha256:
        raise V4ProjectionError("UNKNOWN 指纹修订工件自封 content_sha256 校验失败")
    if content_sha256 != str(pin.get("content_sha256")):
        raise V4ProjectionError("UNKNOWN 指纹修订工件 content_sha256 与 config pin 不匹配")
    if artifact.get("schema_version") != AMENDMENT_SCHEMA:
        raise V4ProjectionError("UNKNOWN 指纹修订工件 schema 漂移")
    if artifact.get("status") != "approved":
        raise V4ProjectionError("UNKNOWN 指纹修订工件未获批准")
    amendments: dict[tuple[str, str], str] = {}
    for row in list(artifact.get("amendments") or ()):
        document_id = str(row.get("document_id") or "")
        catalog_hash = str(row.get("catalog_content_hash") or "")
        amended_hash = str(row.get("amended_content_hash") or "")
        for label, value in (
            ("catalog_content_hash", catalog_hash),
            ("amended_content_hash", amended_hash),
        ):
            if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
                raise V4ProjectionError(f"UNKNOWN 指纹修订 {label} 必须为 64 位 hex")
        if not document_id or document_id in {key[0] for key in amendments}:
            raise V4ProjectionError("UNKNOWN 指纹修订 document_id 为空或重复")
        if catalog_hash == amended_hash:
            raise V4ProjectionError("UNKNOWN 指纹修订前后指纹相同，无修订意义")
        amendments[(document_id, catalog_hash)] = amended_hash
    return amendments


def _flatten_index(frame: pd.DataFrame) -> pd.DataFrame:
    """把 Registry map 的 ``(snapshot_year, document_id)`` 索引摊平成纯列表。"""

    names = {str(name) for name in frame.index.names if name is not None}
    if not names:
        return frame.reset_index(drop=True)
    columns = {str(column) for column in frame.columns}
    if names <= columns:
        return frame.reset_index(drop=True)
    return frame.reset_index()


def select_training_projection(
    document_topic_map: pd.DataFrame,
    *,
    policy: str,
) -> pd.DataFrame:
    """把 ``(snapshot_year, document_id)`` 降为一行一报告；不修改原 map。"""

    document_topic_map = _flatten_index(document_topic_map)
    required = {
        "document_id",
        "ann_date",
        "biz_date",
        "snapshot_year",
        "value_status",
        "primary_topic_code",
        "content_hash",
        "config_hash",
        "topic_registry_version",
    }
    missing = required - set(map(str, document_topic_map.columns))
    if missing:
        raise V4ProjectionError(f"document_topic_map 缺字段: {sorted(missing)}")
    if policy not in STATIC_POLICIES:
        raise V4ProjectionError(f"静态 ann=biz=publish Matrix 只接受已冻结的静态投影口径；实际 {policy!r}")
    frame = document_topic_map.copy()
    frame["document_id"] = frame["document_id"].astype(str)
    frame["snapshot_year"] = pd.to_numeric(frame["snapshot_year"], errors="raise").astype("int64")
    if frame[["document_id", "snapshot_year"]].duplicated().any():
        raise V4ProjectionError("document_topic_map snapshot 主键重复")
    ascending = policy == "birth_snapshot_primary"
    selected = (
        frame.sort_values(
            ["snapshot_year", "document_id"],
            ascending=[ascending, True],
            kind="stable",
        )
        .drop_duplicates("document_id", keep="first")
        .sort_values(["ann_date", "document_id"], kind="stable")
        .reset_index(drop=True)
    )
    if policy == "birth_snapshot_primary":
        birth_year = pd.to_datetime(selected["ann_date"]).dt.year
        if not selected["snapshot_year"].eq(birth_year).all():
            raise V4ProjectionError("出生快照不等于报告 publish year")
    return selected


class V4MatrixProjectionPublisher(V4ConfigBound):
    """只做标签降维与发布；Matrix 文件仍由 BaseMatrix runner 构建。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        adapter: MatrixAdapter | None = None,
    ) -> None:
        super().__init__(cfg)
        namespace = str(cfg.get(cfg, "project.cache_namespace"))
        self._cache_root = resolve_cache_dir("panyue", "agent", namespace)
        self._run_root = self._cache_root / "runs" / cfg.config_hash
        # Topic 标签只读继承，投影产物写入当前 config 的 run。
        self._topic_root = resolve_topic_root(cfg, cache_root=self._cache_root)
        self._writer = CacheWriter("panyue", "agent", namespace, root=self._run_root)
        self._adapter = adapter or MatrixAdapter()

    def publish(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        try:
            policy = str(cfg.get(cfg, "data.matrix_contract.projection_policy"))
        except V4ConfigError as exc:
            raise V4ProjectionError("config 尚未冻结 data.matrix_contract.projection_policy") from exc
        if policy not in STATIC_POLICIES:
            raise V4ProjectionError(f"不支持的静态投影口径: {policy}")
        registry_manifest = _json_object(self._topic_root / "topic_registry_manifest.json")
        freeze_manifest = _json_object(self._topic_root / "topic_registry_freeze_manifest.json")
        if registry_manifest.get("status") != "TOPIC_REGISTRY_FROZEN":
            raise V4ProjectionError("训练期 Topic Registry 未冻结")
        if freeze_manifest.get("freeze_hash") != registry_manifest.get("registry_freeze_hash"):
            raise V4ProjectionError("Topic Registry freeze hash 漂移")
        registry_version = str(registry_manifest["registry_version"])

        heldout_root = self._heldout_root(cfg)
        heldout_manifest = _json_object(heldout_root / "heldout_classification_manifest.json")
        if heldout_manifest.get("status") != ("HELDOUT_TOPIC_CLASSIFICATION_COMPLETE"):
            raise V4ProjectionError("held-out Topic 分类尚未完成")
        accepted = accepted_topic_config_hashes(cfg)
        if heldout_manifest.get("config_hash") not in accepted:
            raise V4ProjectionError(f"held-out 分类 config_hash 不在 topic 血缘内: {heldout_manifest.get('config_hash')}")
        heldout_checks = {
            "registry_version": registry_version,
            "frozen_document_topic_map_hash": registry_manifest["document_topic_map_hash"],
            "training_artifacts_unchanged": True,
        }
        drift = {
            key: {
                "expected": expected,
                "actual": heldout_manifest.get(key),
            }
            for key, expected in heldout_checks.items()
            if heldout_manifest.get(key) != expected
        }
        if drift:
            raise V4ProjectionError(f"held-out 分类身份漂移: {drift}")

        fit_path = self._topic_root / "document_topic_map.parquet"
        heldout_path = heldout_root / "heldout_document_map.parquet"
        fit_map = _flatten_index(pd.read_parquet(fit_path))
        heldout_map = _flatten_index(pd.read_parquet(heldout_path))
        selected_fit = select_training_projection(fit_map, policy=policy)
        if heldout_map["document_id"].astype(str).duplicated().any():
            raise V4ProjectionError("held-out document_id 重复")
        overlap = sorted(set(selected_fit["document_id"].astype(str)) & set(heldout_map["document_id"].astype(str)))
        if overlap:
            raise V4ProjectionError(f"fit/held-out 文档重叠: {overlap[:8]}")
        labels = pd.concat([selected_fit, heldout_map], ignore_index=True)
        labels["document_id"] = labels["document_id"].astype(str)
        labels["ann_date"] = pd.to_datetime(labels["ann_date"], errors="coerce")
        labels["biz_date"] = pd.to_datetime(labels["biz_date"], errors="coerce")
        if labels[["ann_date", "biz_date"]].isna().any().any():
            raise V4ProjectionError("合并投影标签含非法日期")
        if not labels["ann_date"].eq(labels["biz_date"]).all():
            raise V4ProjectionError("投影标签存在 ann_date != biz_date")

        source_frames = self._source_frames(cfg)
        first = source_frames["title"]
        label_index = pd.MultiIndex.from_frame(labels.loc[:, list(INDEX_NAMES)], names=list(INDEX_NAMES))
        if not label_index.is_unique:
            raise V4ProjectionError("合并投影标签事件索引重复")
        labels.index = label_index
        labels = labels.sort_index(kind="stable")
        if tuple(labels.index) != tuple(first.index):
            source_ids = set(first.index.get_level_values("document_id").astype(str))
            label_ids = set(labels.index.get_level_values("document_id").astype(str))
            raise V4ProjectionError(
                "合并投影标签与源 Matrix 不同构: "
                f"source_only={sorted(source_ids - label_ids)[:8]}, "
                f"label_only={sorted(label_ids - source_ids)[:8]}"
            )
        states = labels["value_status"].astype(str)
        primary = labels["primary_topic_code"].fillna("").astype(str)
        axis = tuple(str(item["topic_code"]) for item in cfg.get(cfg, "data.topic_registry.axis"))
        eligible = states.eq("RESEARCH_ELIGIBLE")
        if not primary.loc[eligible].isin(axis).all():
            raise V4ProjectionError("eligible 投影含非法 primary Topic")
        if primary.loc[~eligible].ne("").any():
            raise V4ProjectionError("UNKNOWN/DROP_NOISE 不得有 primary Topic")

        supplement_ids, demote_ids, disposition_binding = (
            _load_text_integrity_disposition(cfg)
        )
        doc_ids = labels.index.get_level_values("document_id").astype(str)
        listed_missing = sorted(
            (set(supplement_ids) | set(demote_ids)) - set(doc_ids)
        )
        if listed_missing:
            raise V4ProjectionError(f"处置清单文档缺失于源 Matrix: {listed_missing[:8]}")
        if int(eligible.sum()) != disposition_binding["eligible_before"]:
            raise V4ProjectionError(
                "eligible_before 与处置清单不闭合: "
                f"projection={int(eligible.sum())}, "
                f"disposition={disposition_binding['eligible_before']}"
            )
        demote_mask = doc_ids.isin(demote_ids)
        already_ineligible_ids = sorted(
            doc_ids[demote_mask & ~eligible.to_numpy()].tolist()
        )
        if len(already_ineligible_ids) != disposition_binding[
            "demote_already_ineligible_count"
        ]:
            raise V4ProjectionError(
                "demote 备案篇数与处置清单不闭合: "
                f"projection={len(already_ineligible_ids)}, "
                f"disposition={disposition_binding['demote_already_ineligible_count']}"
            )
        disposition_binding["demote_already_ineligible_document_ids"] = (
            already_ineligible_ids
        )
        active_demote_mask = demote_mask & eligible.to_numpy()
        labels.loc[active_demote_mask, "value_status"] = "DROP_NOISE"
        labels.loc[active_demote_mask, "primary_topic_code"] = ""
        states = labels["value_status"].astype(str)
        primary = labels["primary_topic_code"].fillna("").astype(str)
        eligible = states.eq("RESEARCH_ELIGIBLE")
        if int(eligible.sum()) != disposition_binding["eligible_after"]:
            raise V4ProjectionError("eligible_after 与处置清单不闭合")
        body_text = self._collapsed_channel(source_frames["body"], channel="body")
        summary_text = self._collapsed_channel(
            source_frames["summary"], channel="summary"
        )
        supplement_mask = doc_ids.isin(supplement_ids)
        if not states.loc[supplement_mask].eq("RESEARCH_ELIGIBLE").all():
            raise V4ProjectionError("supplement 清单存在非 eligible 文档")
        if (
            body_text.loc[supplement_mask].str.strip().eq("").any()
            or summary_text.loc[supplement_mask].str.strip().eq("").any()
        ):
            raise V4ProjectionError(
                "supplement 文档 body/summary 仍为空，拒绝发布投影"
            )
        empty_body_eligible = eligible & body_text.str.strip().eq("")
        if bool(empty_body_eligible.any()):
            sample = sorted(doc_ids[empty_body_eligible.to_numpy()])[:8]
            raise V4ProjectionError(f"清单外空正文 eligible 文档: {sample}")
        empty_summary_eligible = eligible & summary_text.str.strip().eq("")
        if bool(empty_summary_eligible.any()):
            sample = sorted(doc_ids[empty_summary_eligible.to_numpy()])[:8]
            raise V4ProjectionError(f"清单外空八段 eligible 文档: {sample}")

        projection = labels.loc[
            :,
            [
                "ann_date",
                "biz_date",
                "document_id",
                "value_status",
                "primary_topic_code",
                "content_hash",
                "source_content_hash",
            ],
        ].copy()
        projection["config_hash"] = cfg.config_hash
        projection["registry_version"] = registry_version
        projection_path = self._writer.write_indicator("matrix_projection", projection)
        source_hashes = {channel: matrix_frame_hash(frame) for channel, frame in source_frames.items()}
        projection_hash = matrix_frame_hash(projection)
        status_counts = dict(sorted(Counter(states).items()))
        manifest_core = {
            "schema_version": PROJECTION_SCHEMA,
            "status": "V4_MATRIX_PROJECTION_PUBLISHED",
            "config_hash": cfg.config_hash,
            "registry_version": registry_version,
            "projection_policy": policy,
            "topic_axis": list(axis),
            "source_matrices": dict(SOURCE_CHANNELS),
            "source_matrix_hashes": source_hashes,
            "source_document_count": len(first),
            "projection_hash": projection_hash,
            "projection_file_sha256": _hash_file(projection_path),
            "status_counts": status_counts,
            "training_document_map_hash": registry_manifest["document_topic_map_hash"],
            "heldout_document_map_hash": heldout_manifest["heldout_document_map_hash"],
            "heldout_manifest_hash": heldout_manifest["manifest_hash"],
            "topic_source_config_hash": str(registry_manifest["config_hash"]),
            "topic_root": str(self._topic_root),
            "text_integrity_disposition": disposition_binding,
            "automatic_parameter_compromise": False,
        }
        manifest = {
            **manifest_core,
            "manifest_hash": _hash_json(manifest_core),
        }
        manifest_path = _atomic_json(self._run_root / "matrix_projection_manifest.json", manifest)
        relative = self._run_root.resolve().relative_to(self._cache_root.resolve())
        pointer_core = {
            "schema_version": "v4_matrix_projection_pointer.v1",
            "relative_run_path": str(relative),
            "config_hash": cfg.config_hash,
            "registry_version": registry_version,
            "projection_hash": projection_hash,
            "projection_policy": policy,
            "manifest_hash": manifest["manifest_hash"],
        }
        pointer = {**pointer_core, "pointer_hash": _hash_json(pointer_core)}
        pointer_path = _atomic_json(self._cache_root / PUBLISHED_POINTER, pointer)
        return {
            **manifest,
            "manifest_path": str(manifest_path),
            "projection_path": str(projection_path),
            "pointer_path": str(pointer_path),
        }

    def _heldout_root(self, cfg: V4ProjectConfig) -> Path:
        self.require_config(cfg)
        start = pd.Timestamp(cfg.get(cfg, "data.topic_registry.fit_cutoff")).strftime("%Y%m%d")
        end = pd.Timestamp(cfg.get(cfg, "data.windows.unseen_end_exclusive")).strftime("%Y%m%d")
        return self._topic_root / "heldout" / f"{start}_{end}"

    def _source_frames(self, cfg: V4ProjectConfig) -> dict[str, pd.DataFrame]:
        self.require_config(cfg)
        end = pd.Timestamp(cfg.get(cfg, "data.windows.unseen_end_exclusive"))
        as_of = end - pd.Timedelta(nanoseconds=1)
        configured = cfg.get(cfg, "data.source_matrices")
        frames = {
            channel: self._adapter.get_matrix(str(configured[channel]), T=as_of, keep_ann=True).sort_index(
                kind="stable"
            )
            for channel in SOURCE_CHANNELS
        }
        first = frames["title"]
        if tuple(map(str, first.index.names)) != INDEX_NAMES:
            raise V4ProjectionError("源 Matrix index 合同漂移")
        if any(tuple(frame.index) != tuple(first.index) for frame in frames.values()):
            raise V4ProjectionError("三个源 Matrix index 不同构")
        ann = pd.DatetimeIndex(first.index.get_level_values("ann_date"))
        biz = pd.DatetimeIndex(first.index.get_level_values("biz_date"))
        if not ann.equals(biz):
            raise V4ProjectionError("源 Matrix 存在 ann_date != biz_date")
        return frames

    @staticmethod
    def _collapsed_channel(frame: pd.DataFrame, *, channel: str) -> pd.Series:
        normalized = frame.replace(r"^\s*$", pd.NA, regex=True)
        conflicts = normalized.nunique(axis=1, dropna=True).gt(1)
        if bool(conflicts.any()):
            sample = frame.index[conflicts][:8].get_level_values("document_id")
            raise V4ProjectionError(
                f"{channel} 源 Matrix 同文档出现不同文本: {sample.tolist()}"
            )
        return normalized.bfill(axis=1).iloc[:, 0].fillna("").astype(str)


__all__ = [
    "V4MatrixProjectionPublisher",
    "V4ProjectionError",
    "matrix_frame_hash",
    "select_training_projection",
]
