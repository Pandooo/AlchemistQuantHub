"""Agent Market Research v4 的三个 primary-only 同构 PIT 文本矩阵。

上游三个 v1 内容 matrix 只承担 title/body/summary 文本事实；冻结的 v4
``matrix_projection.parquet`` 只承担一行一文档的 Topic/状态标签。本文不执行 LLM
分类，也不从多快照 Registry 猜测投影口径；没有经过项目 harness 发布的 staging pointer
时构建会 fail closed。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError
from quant_core.runtime import resolve_cache_dir

SOURCE_CHANNELS = {
    "title": "mac_cn_doc_research_pit_title",
    "body": "mac_cn_doc_research_pit_body",
    "summary": "mac_cn_doc_research_pit_summary",
}
OUTPUT_CHANNELS = {
    "title": "mac_cn_doc_researchv4_pit_title",
    "body": "mac_cn_doc_researchv4_pit_body",
    "summary": "mac_cn_doc_researchv4_pit_summary",
}
STAGING_CACHE = ("panyue", "agent", "market_research_training_v4")
PUBLISHED_POINTER = "published_matrix_projection.json"
PROJECTION_FILE = "matrix_projection.parquet"
PROJECTION_MANIFEST = "matrix_projection_manifest.json"
PROJECTION_SCHEMA = "v4_matrix_projection.v1"
INDEX_NAMES = ("ann_date", "biz_date", "document_id")
VALID_STATES = frozenset({"RESEARCH_ELIGIBLE", "UNKNOWN", "DROP_NOISE"})


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise MatrixBuildError(f"v4 Matrix projection artifact 不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise MatrixBuildError(f"v4 Matrix projection JSON 非法: {path}") from exc
    if not isinstance(value, dict):
        raise MatrixBuildError(f"v4 Matrix projection JSON 顶层必须为 object: {path}")
    return value


def _published_root(cache_root: Path) -> tuple[Path, dict[str, Any]]:
    pointer = _read_json(cache_root / PUBLISHED_POINTER)
    if pointer.get("schema_version") != "v4_matrix_projection_pointer.v1":
        raise MatrixBuildError("v4 Matrix projection pointer schema 漂移")
    pointer_core = dict(pointer)
    pointer_hash = str(pointer_core.pop("pointer_hash", ""))
    if pointer_hash != _hash_json(pointer_core):
        raise MatrixBuildError("v4 Matrix projection pointer hash 漂移")
    relative = Path(str(pointer.get("relative_run_path") or ""))
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise MatrixBuildError("v4 Matrix projection pointer 路径越界")
    run_root = (cache_root / relative).resolve()
    try:
        run_root.relative_to(cache_root.resolve())
    except ValueError as exc:
        raise MatrixBuildError("v4 Matrix projection pointer 路径越界") from exc
    manifest = _read_json(run_root / PROJECTION_MANIFEST)
    manifest_core = dict(manifest)
    manifest_hash = str(manifest_core.pop("manifest_hash", ""))
    if manifest_hash != _hash_json(manifest_core):
        raise MatrixBuildError("v4 Matrix projection manifest hash 漂移")
    if pointer.get("manifest_hash") != manifest_hash:
        raise MatrixBuildError("v4 Matrix projection pointer/manifest hash 漂移")
    pointer_checks = {
        "config_hash": manifest.get("config_hash"),
        "registry_version": manifest.get("registry_version"),
        "projection_hash": manifest.get("projection_hash"),
        "projection_policy": manifest.get("projection_policy"),
    }
    drift = {
        key: {"pointer": pointer.get(key), "manifest": expected}
        for key, expected in pointer_checks.items()
        if pointer.get(key) != expected
    }
    if drift:
        raise MatrixBuildError(f"v4 Matrix projection pointer 漂移: {drift}")
    return run_root, manifest


def matrix_frame_hash(frame: pd.DataFrame) -> str:
    """用 pandas 矢量哈希冻结完整 index、列序和单元格。"""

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


def _channel_values(frame: pd.DataFrame, *, channel: str) -> pd.Series:
    normalized = frame.replace(r"^\s*$", pd.NA, regex=True)
    conflicts = normalized.nunique(axis=1, dropna=True).gt(1)
    if bool(conflicts.any()):
        sample = frame.index[conflicts][:8].get_level_values("document_id")
        raise MatrixBuildError(f"v4 {channel} 源 matrix 同文档出现不同文本: {sample.tolist()}")
    return normalized.bfill(axis=1).iloc[:, 0].fillna("").astype(str)


def _normalize_projection(projection: pd.DataFrame) -> pd.DataFrame:
    required = {
        "ann_date",
        "biz_date",
        "document_id",
        "value_status",
        "primary_topic_code",
        "config_hash",
        "registry_version",
    }
    missing = required - set(map(str, projection.columns))
    if missing:
        raise MatrixBuildError(f"v4 matrix_projection 缺字段: {sorted(missing)}")
    out = projection.copy()
    out["ann_date"] = pd.to_datetime(out["ann_date"], errors="coerce")
    out["biz_date"] = pd.to_datetime(out["biz_date"], errors="coerce")
    if out[["ann_date", "biz_date"]].isna().any().any():
        raise MatrixBuildError("v4 matrix_projection 含非法日期")
    out["document_id"] = out["document_id"].fillna("").astype(str)
    if out["document_id"].eq("").any():
        raise MatrixBuildError("v4 matrix_projection document_id 为空")
    out = out.set_index(list(INDEX_NAMES), drop=False).sort_index(kind="stable")
    if not out.index.is_unique:
        raise MatrixBuildError("v4 matrix_projection 事件索引不唯一")
    return out


def project_v4_document_matrices(
    source_frames: Mapping[str, pd.DataFrame],
    projection: pd.DataFrame,
    manifest: Mapping[str, Any],
) -> dict[str, pd.DataFrame]:
    """按已冻结 projection 标签做确定性、primary-only 三通道投影。"""

    if set(source_frames) != set(SOURCE_CHANNELS):
        raise MatrixBuildError("v4 source_frames 必须严格为 title/body/summary")
    first = source_frames["title"].sort_index(kind="stable")
    if tuple(map(str, first.index.names)) != INDEX_NAMES:
        raise MatrixBuildError("v4 源 matrix index 合同漂移")
    if not first.index.is_unique:
        raise MatrixBuildError("v4 源 matrix index 不唯一")
    frames = {channel: frame.sort_index(kind="stable") for channel, frame in source_frames.items()}
    if any(tuple(frame.index) != tuple(first.index) for frame in frames.values()):
        raise MatrixBuildError("v4 三个源 matrix index 不同构")
    ann = pd.DatetimeIndex(first.index.get_level_values("ann_date"))
    biz = pd.DatetimeIndex(first.index.get_level_values("biz_date"))
    if not ann.equals(biz):
        raise MatrixBuildError("v4 源 matrix 存在 ann_date != biz_date")

    staged = _normalize_projection(projection)
    if tuple(staged.index) != tuple(first.index):
        raise MatrixBuildError("v4 matrix_projection 与源 matrix index 不同构")
    if manifest.get("schema_version") != PROJECTION_SCHEMA:
        raise MatrixBuildError("v4 Matrix projection manifest schema 漂移")
    config_hash = str(manifest.get("config_hash") or "")
    registry_version = str(manifest.get("registry_version") or "")
    policy = str(manifest.get("projection_policy") or "")
    if len(config_hash) != 64 or len(registry_version) != 64 or not policy:
        raise MatrixBuildError("v4 Matrix projection manifest 身份不完整")
    if not staged["config_hash"].astype(str).eq(config_hash).all():
        raise MatrixBuildError("v4 matrix_projection config_hash 漂移")
    if not staged["registry_version"].astype(str).eq(registry_version).all():
        raise MatrixBuildError("v4 matrix_projection registry_version 漂移")
    states = staged["value_status"].fillna("").astype(str)
    invalid_states = sorted(set(states) - VALID_STATES)
    if invalid_states:
        raise MatrixBuildError(f"v4 matrix_projection 含非法状态: {invalid_states}")
    axis = tuple(map(str, manifest.get("topic_axis") or ()))
    if len(axis) != 8 or len(set(axis)) != 8:
        raise MatrixBuildError("v4 Matrix projection Topic axis 不是冻结八轴")
    primary = staged["primary_topic_code"].fillna("").astype(str)
    eligible = states.eq("RESEARCH_ELIGIBLE")
    if not primary.loc[eligible].isin(axis).all():
        raise MatrixBuildError("v4 eligible 文档缺合法 primary Topic")
    if primary.loc[~eligible].ne("").any():
        raise MatrixBuildError("v4 UNKNOWN/DROP_NOISE 不得投影 Topic")

    source_hashes = {channel: matrix_frame_hash(frame) for channel, frame in frames.items()}
    if dict(manifest.get("source_matrix_hashes") or {}) != source_hashes:
        raise MatrixBuildError("v4 Matrix projection 与源 matrix hash 漂移")
    projection_hash = matrix_frame_hash(staged.sort_index(kind="stable"))
    if manifest.get("projection_hash") != projection_hash:
        raise MatrixBuildError("v4 matrix_projection hash 漂移")
    if int(manifest.get("source_document_count", -1)) != len(first):
        raise MatrixBuildError("v4 Matrix projection 文档计数漂移")

    channel_values = {channel: _channel_values(frame, channel=channel) for channel, frame in frames.items()}
    outputs = {
        OUTPUT_CHANNELS[channel]: pd.DataFrame(
            pd.NA,
            index=first.index.copy(),
            columns=list(axis),
            dtype="object",
        )
        for channel in SOURCE_CHANNELS
    }
    for topic_code in axis:
        mask = eligible & primary.eq(topic_code)
        for channel, output_name in OUTPUT_CHANNELS.items():
            outputs[output_name].loc[mask, topic_code] = channel_values[channel].loc[mask]
    axes = [(tuple(frame.index), tuple(map(str, frame.columns))) for frame in outputs.values()]
    if any(axis_value != axes[0] for axis_value in axes[1:]):
        raise MatrixBuildError("v4 三个输出 matrix 未保持完全同构")
    return outputs


class MacResearchV4DocumentMatrices(BaseMatrix):
    """标题、正文和八段摘要三个 primary-only 同构 v4 matrix。"""

    matrix_name = "mac_cn_doc_researchv4_pit_title"
    source = "mac"
    author = "panyue"
    version = "v4.0.0"
    matrix_source = "mac v1 title/body/summary matrix + frozen v4 Topic projection staging"
    transform_desc = (
        "验证 config/Registry/源 Matrix/projection hash 后，将每篇报告仅投影到一个 "
        "primary topic_code；UNKNOWN/DROP_NOISE 保留空行"
    )
    derivation = (
        "index=(ann_date,biz_date,document_id); columns=frozen eight topic_code; "
        "cell=one report channel text; ann=biz=root publish time"
    )
    owner_code = "AGENT_MARKET_RESEARCH_TRAINING_V4"
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build mac_cn_doc_researchv4_pit_title --force"
    scope = "MAC Article + Report 文本研究资料（v4 冻结八轴）"
    adjusted = "not applicable"
    frequency = "event/document"
    known_limitations = (
        "Topic 发现/分类在 owner harness 完成，本类只接受已发布的冻结 projection。",
        "每篇报告最多一个非空 Topic；secondary 只留 Registry 审计，不复制计权。",
        "UNKNOWN/DROP_NOISE 不进入八轴，但保留同一 PIT index 的空单元格。",
        "所有消费必须先读同名 .md，再经 MatrixAdapter(..., keep_ann=True)。",
    )
    dependencies = (
        MatrixDependency(ref="mac_cn_doc_research_pit_title", ref_type="matrix"),
        MatrixDependency(ref="mac_cn_doc_research_pit_body", ref_type="matrix"),
        MatrixDependency(ref="mac_cn_doc_research_pit_summary", ref_type="matrix"),
    )
    outputs = (
        MatrixOutput(
            matrix_name="mac_cn_doc_researchv4_pit_title",
            md_overrides={"transform_desc": "每篇报告标题按冻结 primary Topic 投影"},
        ),
        MatrixOutput(
            matrix_name="mac_cn_doc_researchv4_pit_body",
            md_overrides={"transform_desc": "每篇报告正文按冻结 primary Topic 投影"},
        ),
        MatrixOutput(
            matrix_name="mac_cn_doc_researchv4_pit_summary",
            md_overrides={"transform_desc": "每篇报告完整八段摘要按冻结 primary Topic 投影"},
        ),
    )

    def build(self, ctx: Any) -> dict[str, pd.DataFrame]:
        source_frames = {channel: ctx.load_matrix(name, keep_ann=True) for channel, name in SOURCE_CHANNELS.items()}
        run_root, manifest = _published_root(resolve_cache_dir(*STAGING_CACHE))
        projection = pd.read_parquet(run_root / PROJECTION_FILE)
        return project_v4_document_matrices(
            source_frames,
            projection,
            manifest,
        )


__all__ = [
    "MacResearchV4DocumentMatrices",
    "matrix_frame_hash",
    "project_v4_document_matrices",
]
