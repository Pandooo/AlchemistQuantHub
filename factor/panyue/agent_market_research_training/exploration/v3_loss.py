"""SPEC v3 四视角表示、单纯形反应函数与残差化多样性。"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_types import (
    V3AlphaOutput,
    V3BetaConflict,
    V3ForwardResult,
    V3ReactionAtomResult,
    V3RichLossBundle,
    V3TeacherReport,
    V3WindowTeacherPack,
)


class V3LossError(RuntimeError):
    """表示、embedding、数值求解或 RichLoss 身份违反冻结合同。"""


class V3EmbeddingProvider(Protocol):
    @property
    def model_id(self) -> str: ...

    def encode(
        self,
        cfg: V3ProjectConfig,
        texts: Sequence[str],
    ) -> np.ndarray: ...


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _non_whitespace_count(value: str) -> int:
    return sum(not char.isspace() for char in value)


def _unit_vector(value: np.ndarray, *, epsilon: float, label: str) -> np.ndarray:
    vector = np.asarray(value, dtype=np.float32)
    if vector.ndim != 1 or not np.isfinite(vector).all():
        raise V3LossError(f"{label} 必须是一维有限向量")
    norm = float(np.linalg.norm(vector.astype(np.float64)))
    if norm <= epsilon:
        raise V3LossError(f"{label} 为零向量")
    result = np.asarray(vector / norm, dtype=np.float32)
    result.setflags(write=False)
    return result


def _squared_unit_distance(left: np.ndarray, right: np.ndarray) -> float:
    value = float(
        np.sum(
            (
                np.asarray(left, dtype=np.float64)
                - np.asarray(right, dtype=np.float64)
            )
            ** 2
        )
    )
    return float(np.clip(value, 0.0, 4.0))


@dataclass(frozen=True)
class V3RepresentationText:
    logical_key: str
    entity_kind: str
    entity_id: str
    view: str
    full_text_hash: str
    chunks: tuple[str, ...]
    chunk_non_whitespace_chars: tuple[int, ...]

    def manifest_dict(self) -> dict[str, Any]:
        return {
            "logical_key": self.logical_key,
            "entity_kind": self.entity_kind,
            "entity_id": self.entity_id,
            "view": self.view,
            "full_text_hash": self.full_text_hash,
            "chunk_hashes": [_hash_text(chunk) for chunk in self.chunks],
            "chunk_non_whitespace_chars": list(
                self.chunk_non_whitespace_chars
            ),
        }


@dataclass(frozen=True)
class V3StyleVectorRecord:
    logical_key: str
    entity_kind: str
    entity_id: str
    raw_features: tuple[float, ...]
    scaled_unit_vector: tuple[float, ...]
    feature_names: tuple[str, ...]

    def manifest_dict(self) -> dict[str, Any]:
        return {
            "logical_key": self.logical_key,
            "entity_kind": self.entity_kind,
            "entity_id": self.entity_id,
            "raw_features": list(self.raw_features),
            "scaled_unit_vector": list(self.scaled_unit_vector),
            "feature_names": list(self.feature_names),
        }


@dataclass(frozen=True)
class V3RepresentationPlan:
    schema_version: str
    window_id: str
    texts: tuple[V3RepresentationText, ...]
    style_vectors: tuple[V3StyleVectorRecord, ...]
    source_forward_hash: str
    source_teacher_hash: str
    plan_hash: str

    def embedding_inputs(self) -> tuple[str, ...]:
        return tuple(chunk for record in self.texts for chunk in record.chunks)

    def manifest_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "window_id": self.window_id,
            "texts": [record.manifest_dict() for record in self.texts],
            "style_vectors": [
                record.manifest_dict() for record in self.style_vectors
            ],
            "source_forward_hash": self.source_forward_hash,
            "source_teacher_hash": self.source_teacher_hash,
            "plan_hash": self.plan_hash,
        }


@dataclass(frozen=True)
class V3RepresentationVectors:
    schema_version: str
    window_id: str
    vectors: Mapping[str, np.ndarray]
    style_vectors: Mapping[str, np.ndarray]
    embedding_model_id: str
    plan_hash: str
    vector_manifest_hash: str

    def vector(self, key: str) -> np.ndarray:
        value = self.vectors.get(str(key))
        if value is None:
            raise V3LossError(f"缺 embedding vector: {key}")
        return value

    def style(self, key: str) -> np.ndarray:
        value = self.style_vectors.get(str(key))
        if value is None:
            raise V3LossError(f"缺 style vector: {key}")
        return value


@dataclass(frozen=True)
class _SimplexSolution:
    weights: np.ndarray
    residual: float
    status: str
    iterations: int
    kkt_error: float


class V3StyleVectorCompiler(V3ConfigBound):
    """冻结 16 维文本体裁解析器；只做确定性字符级计算。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        super().__init__(cfg)

    def compile(
        self,
        cfg: V3ProjectConfig,
        text: str,
        *,
        logical_key: str,
        entity_kind: str,
        entity_id: str,
    ) -> V3StyleVectorRecord:
        self.require_config(cfg)
        rendered = str(text).strip()
        if not rendered:
            raise V3LossError(f"{logical_key} StyleVector 文本为空")
        self._validate_parser_contract(cfg)
        nonspace = max(_non_whitespace_count(rendered), 1)
        per_thousand = 1000.0 / nonspace
        paragraphs = [line.strip() for line in rendered.splitlines() if line.strip()]
        sentences = [
            item.strip()
            for item in re.split(r"(?<=[。！？!?；;])", rendered)
            if item.strip()
        ]
        sentence_lengths = np.asarray(
            [_non_whitespace_count(item) for item in sentences],
            dtype=np.float64,
        )
        paragraph_lengths = np.asarray(
            [_non_whitespace_count(item) for item in paragraphs],
            dtype=np.float64,
        )
        headings = sum(
            bool(
                re.match(r"^\s{0,3}#{1,6}\s+", line)
                or re.match(
                    r"^\s*(?:[一二三四五六七八九十]+|\d+)[、.．)]\s*",
                    line,
                )
            )
            for line in rendered.splitlines()
            if line.strip()
        )
        numeric = len(
            re.findall(
                r"(?<![\w.])[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
                r"(?:%|％|个?百分点|倍|亿元|万元|元|点|万|亿)?",
                rendered,
            )
        )
        enumeration = len(
            re.findall(
                r"(?m)^\s*(?:[-*+]|\d+[.)、]|[一二三四五六七八九十]+[、.)])\s*",
                rendered,
            )
        )
        quotations = len(
            re.findall(
                r"“[^”]+”|‘[^’]+’|\"[^\"]+\"|'[^']+'",
                rendered,
            )
        )
        lexicons = cfg.get(cfg, "representations.style.lexicons")

        def density(name: str) -> float:
            return self._term_count(cfg, rendered, lexicons[name]) * per_thousand

        raw_by_name = {
            "paragraphs_per_1000_chars": len(paragraphs) * per_thousand,
            "sentences_per_1000_chars": len(sentences) * per_thousand,
            "mean_sentence_chars": float(sentence_lengths.mean()),
            "sentence_length_std": float(sentence_lengths.std(ddof=0)),
            "mean_paragraph_chars": float(paragraph_lengths.mean()),
            "heading_density_per_1000": headings * per_thousand,
            "numeric_density_per_1000": numeric * per_thousand,
            "evidence_marker_density_per_1000": density("evidence"),
            "causal_connector_density_per_1000": density("causal"),
            "transition_density_per_1000": density("transition"),
            "uncertainty_density_per_1000": density("uncertainty"),
            "certainty_density_per_1000": density("certainty"),
            "condition_density_per_1000": density("condition"),
            "enumeration_density_per_1000": enumeration * per_thousand,
            "quotation_density_per_1000": quotations * per_thousand,
            "conclusion_density_per_1000": density("conclusion"),
        }
        feature_cfg = tuple(cfg.get(cfg, "representations.style.features"))
        names = tuple(str(item["name"]) for item in feature_cfg)
        if set(names) != set(raw_by_name) or len(names) != len(raw_by_name):
            raise V3LossError("StyleVector feature 合同与实现不闭合")
        raw = np.asarray([raw_by_name[name] for name in names], dtype=np.float64)
        caps = np.asarray([float(item["cap"]) for item in feature_cfg], dtype=np.float64)
        if np.any(caps <= 0) or not np.isfinite(caps).all():
            raise V3LossError("StyleVector cap 必须为有限正数")
        scaled = np.clip(raw / caps, 0.0, 1.0)
        epsilon = float(cfg.get(cfg, "loss.reaction.epsilon"))
        norm = float(np.linalg.norm(scaled))
        if norm <= epsilon:
            raise V3LossError(f"{logical_key} StyleVector 退化为零")
        unit = scaled / norm
        return V3StyleVectorRecord(
            logical_key=logical_key,
            entity_kind=str(entity_kind),
            entity_id=str(entity_id),
            raw_features=tuple(float(value) for value in raw),
            scaled_unit_vector=tuple(float(value) for value in unit),
            feature_names=names,
        )

    def _term_count(
        self,
        cfg: V3ProjectConfig,
        text: str,
        terms: Sequence[str],
    ) -> int:
        self.require_config(cfg)
        folded = text.casefold()
        return sum(folded.count(str(term).casefold()) for term in terms)

    def _validate_parser_contract(self, cfg: V3ProjectConfig) -> None:
        self.require_config(cfg)
        expected = {
            "character_count": "unicode_non_whitespace",
            "paragraph_split": "nonempty_lines",
            "sentence_split": "chinese_english_terminal_characters",
            "heading_parser": "markdown_and_chinese_numbered",
            "numeric_parser": "signed_decimal_percent_with_optional_unit.v1",
            "enumeration_parser": "markdown_chinese_arabic.v1",
            "quotation_parser": "chinese_english_quote_pairs.v1",
        }
        if dict(cfg.get(cfg, "representations.style.parser")) != expected:
            raise V3LossError("StyleVector parser 合同漂移")


class V3RepresentationCompiler(V3ConfigBound):
    """把 Forward/Teacher 编译成可批量 embedding 的多视角文本计划。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        style_compiler: V3StyleVectorCompiler | None = None,
    ) -> None:
        super().__init__(cfg)
        self._style = style_compiler or V3StyleVectorCompiler(cfg)

    def plan(
        self,
        cfg: V3ProjectConfig,
        *,
        forward: V3ForwardResult,
        teacher: V3WindowTeacherPack,
    ) -> V3RepresentationPlan:
        self.require_config(cfg)
        if forward.window_id != teacher.window_id:
            raise V3LossError("Forward 与 Teacher window_id 不一致")
        if not teacher.reports:
            raise V3LossError("Teacher pack 没有目标报告")
        alpha_count = int(cfg.get(cfg, "workflow.alpha_layer.nodes_per_layer"))
        beta_count = int(cfg.get(cfg, "workflow.beta_layer.conflict_count"))
        if len(forward.alpha_outputs) != alpha_count:
            raise V3LossError("Alpha 输出数量漂移")
        if len(forward.beta_output.conflicts) != beta_count:
            raise V3LossError("Beta 输出数量漂移")
        block_text = {
            block.anonymous_block_id: block.text
            for blocks in forward.fusion.visible_blocks.values()
            for block in blocks
        }
        texts: list[V3RepresentationText] = []
        styles: list[V3StyleVectorRecord] = []
        for alpha in forward.alpha_outputs:
            alpha_texts = self._alpha_texts(cfg, alpha, block_text)
            for view, text in alpha_texts.items():
                texts.append(
                    self._text_record(
                        cfg,
                        logical_key=f"alpha/{alpha.node_id}/{view}",
                        entity_kind="alpha",
                        entity_id=alpha.node_id,
                        view=view,
                        text=text,
                    )
                )
            styles.append(
                self._style.compile(
                    cfg,
                    alpha.report_text,
                    logical_key=f"alpha/{alpha.node_id}/style",
                    entity_kind="alpha",
                    entity_id=alpha.node_id,
                )
            )
        report_ids: set[str] = set()
        atom_ids: set[str] = set()
        logic_fields = tuple(
            map(str, cfg.get(cfg, "representations.logic.teacher_fields"))
        )
        evidence_fields = tuple(
            map(str, cfg.get(cfg, "representations.evidence.teacher_fields"))
        )
        for report in sorted(teacher.reports, key=lambda item: item.document_id_hash):
            if report.document_id_hash in report_ids:
                raise V3LossError("Teacher document_id_hash 重复")
            report_ids.add(report.document_id_hash)
            semantic = self._teacher_semantic_text(cfg, report)
            logic = self._named_feature_text(
                cfg,
                report.feature_pack,
                logic_fields,
                label=f"teacher/{report.document_id_hash}/logic",
            )
            evidence = self._named_feature_text(
                cfg,
                report.feature_pack,
                evidence_fields,
                label=f"teacher/{report.document_id_hash}/evidence",
            )
            for view, text in {
                "semantic": semantic,
                "logic": logic,
                "evidence": evidence,
            }.items():
                texts.append(
                    self._text_record(
                        cfg,
                        logical_key=(
                            f"teacher_report/{report.document_id_hash}/{view}"
                        ),
                        entity_kind="teacher_report",
                        entity_id=report.document_id_hash,
                        view=view,
                        text=text,
                    )
                )
            styles.append(
                self._style.compile(
                    cfg,
                    report.report_text,
                    logical_key=(
                        f"teacher_report/{report.document_id_hash}/style"
                    ),
                    entity_kind="teacher_report",
                    entity_id=report.document_id_hash,
                )
            )
            for atom in sorted(report.atoms, key=lambda item: item.atom_id):
                if atom.atom_id in atom_ids:
                    raise V3LossError(f"Teacher atom_id 重复: {atom.atom_id}")
                atom_ids.add(atom.atom_id)
                atom_text = "\n".join(
                    value
                    for value in (
                        atom.standardized_concept.strip(),
                        atom.text.strip(),
                    )
                    if value
                )
                texts.append(
                    self._text_record(
                        cfg,
                        logical_key=f"teacher_atom/{atom.atom_id}/semantic",
                        entity_kind="teacher_atom",
                        entity_id=atom.atom_id,
                        view="semantic",
                        text=atom_text,
                    )
                )
        if not atom_ids:
            raise V3LossError("Teacher pack 没有语义原子")
        for conflict in forward.beta_output.conflicts:
            texts.append(
                self._text_record(
                    cfg,
                    logical_key=f"beta/{conflict.conflict_id}/semantic",
                    entity_kind="beta",
                    entity_id=conflict.conflict_id,
                    view="semantic",
                    text=self._beta_text(cfg, conflict),
                )
            )
        keys = [item.logical_key for item in texts]
        style_keys = [item.logical_key for item in styles]
        if len(keys) != len(set(keys)) or len(style_keys) != len(set(style_keys)):
            raise V3LossError("Representation logical key 重复")
        core = {
            "schema_version": "representation_plan.v3",
            "window_id": forward.window_id,
            "texts": [item.manifest_dict() for item in texts],
            "style_vectors": [item.manifest_dict() for item in styles],
            "source_forward_hash": forward.output_hash,
            "source_teacher_hash": teacher.payload_hash,
        }
        return V3RepresentationPlan(
            schema_version="representation_plan.v3",
            window_id=forward.window_id,
            texts=tuple(texts),
            style_vectors=tuple(styles),
            source_forward_hash=forward.output_hash,
            source_teacher_hash=teacher.payload_hash,
            plan_hash=_hash_json(core),
        )

    def encode(
        self,
        cfg: V3ProjectConfig,
        plan: V3RepresentationPlan,
        *,
        embedder: V3EmbeddingProvider,
    ) -> V3RepresentationVectors:
        self.require_config(cfg)
        if plan.schema_version != "representation_plan.v3":
            raise V3LossError("Representation plan schema 漂移")
        model_id = str(embedder.model_id)
        expected_model_id = (
            f"{cfg.get(cfg, 'models.embedding.model')}@"
            f"{cfg.get(cfg, 'models.embedding.revision')}"
            f"#dim={cfg.get(cfg, 'models.embedding.output_dimension')}"
            f"#max_tokens={cfg.get(cfg, 'models.embedding.max_sequence_tokens')}"
        )
        if model_id != expected_model_id and not model_id.startswith("fixture_"):
            raise V3LossError(
                f"embedding model identity 漂移: {model_id!r} != {expected_model_id!r}"
            )
        flat = plan.embedding_inputs()
        raw = np.asarray(embedder.encode(cfg, flat), dtype=np.float32)
        if raw.ndim != 2 or raw.shape[0] != len(flat):
            raise V3LossError(
                f"embedding shape 漂移: {raw.shape}, expected rows={len(flat)}"
            )
        if not np.isfinite(raw).all() or raw.shape[1] < 2:
            raise V3LossError("embedding 必须为至少二维的有限向量")
        epsilon = float(cfg.get(cfg, "loss.reaction.epsilon"))
        chunk_vectors = np.stack(
            [
                _unit_vector(row, epsilon=epsilon, label=f"embedding[{index}]")
                for index, row in enumerate(raw)
            ],
            axis=0,
        )
        vectors: dict[str, np.ndarray] = {}
        cursor = 0
        manifest_rows = []
        for record in plan.texts:
            count = len(record.chunks)
            selected = np.asarray(
                chunk_vectors[cursor : cursor + count],
                dtype=np.float64,
            )
            cursor += count
            weights = np.asarray(
                record.chunk_non_whitespace_chars,
                dtype=np.float64,
            )
            aggregate = np.average(selected, axis=0, weights=weights)
            unit = _unit_vector(
                aggregate,
                epsilon=epsilon,
                label=record.logical_key,
            )
            vectors[record.logical_key] = unit
            manifest_rows.append(
                {
                    "logical_key": record.logical_key,
                    "vector_hash": hashlib.sha256(unit.tobytes()).hexdigest(),
                    "dimension": int(unit.shape[0]),
                }
            )
        if cursor != len(flat):
            raise V3LossError("embedding chunk cursor 未闭合")
        styles: dict[str, np.ndarray] = {}
        for record in plan.style_vectors:
            vector = _unit_vector(
                np.asarray(record.scaled_unit_vector, dtype=np.float32),
                epsilon=epsilon,
                label=record.logical_key,
            )
            styles[record.logical_key] = vector
            manifest_rows.append(
                {
                    "logical_key": record.logical_key,
                    "vector_hash": hashlib.sha256(vector.tobytes()).hexdigest(),
                    "dimension": int(vector.shape[0]),
                }
            )
        vector_hash = _hash_json(
            {
                "schema_version": "representation_vectors.v3",
                "window_id": plan.window_id,
                "embedding_model_id": model_id,
                "plan_hash": plan.plan_hash,
                "vectors": sorted(manifest_rows, key=lambda item: item["logical_key"]),
            }
        )
        return V3RepresentationVectors(
            schema_version="representation_vectors.v3",
            window_id=plan.window_id,
            vectors=vectors,
            style_vectors=styles,
            embedding_model_id=model_id,
            plan_hash=plan.plan_hash,
            vector_manifest_hash=vector_hash,
        )

    def _text_record(
        self,
        cfg: V3ProjectConfig,
        *,
        logical_key: str,
        entity_kind: str,
        entity_id: str,
        view: str,
        text: str,
    ) -> V3RepresentationText:
        self.require_config(cfg)
        rendered = re.sub(r"[ \t]+", " ", str(text)).strip()
        if not rendered:
            raise V3LossError(f"{logical_key} 表示文本为空")
        chunks = self._chunk_text(cfg, rendered)
        weights = tuple(_non_whitespace_count(chunk) for chunk in chunks)
        if not chunks or any(value <= 0 for value in weights):
            raise V3LossError(f"{logical_key} chunking 退化")
        return V3RepresentationText(
            logical_key=str(logical_key),
            entity_kind=str(entity_kind),
            entity_id=str(entity_id),
            view=str(view),
            full_text_hash=_hash_text(rendered),
            chunks=chunks,
            chunk_non_whitespace_chars=weights,
        )

    def _chunk_text(
        self,
        cfg: V3ProjectConfig,
        text: str,
    ) -> tuple[str, ...]:
        self.require_config(cfg)
        contract = cfg.get(cfg, "representations.embedding_aggregation")
        if (
            str(contract["chunker"])
            != "deterministic_paragraph_sentence_pack.v1"
            or int(contract["overlap_chars"]) != 0
            or contract["tail_truncation_allowed"] is not False
        ):
            raise V3LossError("embedding chunking 合同漂移")
        limit = int(contract["max_non_whitespace_chars_per_chunk"])
        units: list[str] = []
        for paragraph in [line.strip() for line in text.splitlines() if line.strip()]:
            if _non_whitespace_count(paragraph) <= limit:
                units.append(paragraph)
                continue
            sentences = [
                item.strip()
                for item in re.split(r"(?<=[。！？!?；;])", paragraph)
                if item.strip()
            ]
            for sentence in sentences:
                units.extend(self._hard_nonspace_chunks(cfg, sentence, limit))
        packed: list[str] = []
        current: list[str] = []
        current_count = 0
        for unit in units:
            count = _non_whitespace_count(unit)
            if current and current_count + count > limit:
                packed.append("\n".join(current))
                current = []
                current_count = 0
            current.append(unit)
            current_count += count
        if current:
            packed.append("\n".join(current))
        if any(_non_whitespace_count(item) > limit for item in packed):
            raise V3LossError("embedding chunk 超过冻结上限")
        return tuple(packed)

    def _hard_nonspace_chunks(
        self,
        cfg: V3ProjectConfig,
        text: str,
        limit: int,
    ) -> tuple[str, ...]:
        self.require_config(cfg)
        output: list[str] = []
        start = 0
        count = 0
        for index, char in enumerate(text):
            count += not char.isspace()
            if count == limit:
                output.append(text[start : index + 1].strip())
                start = index + 1
                count = 0
        tail = text[start:].strip()
        if tail:
            output.append(tail)
        return tuple(item for item in output if item)

    def _alpha_texts(
        self,
        cfg: V3ProjectConfig,
        alpha: V3AlphaOutput,
        block_text: Mapping[str, str],
    ) -> dict[str, str]:
        self.require_config(cfg)

        def refs(values: Sequence[str]) -> str:
            missing = sorted(set(values) - set(block_text))
            if missing:
                raise V3LossError(
                    f"{alpha.node_id} 表示引用未知匿名块: {missing}"
                )
            return "\n".join(block_text[value] for value in values)

        claims = "\n".join(
            _canonical_json(item.to_dict()) for item in alpha.claim_attribution
        )
        logic = "\n\n".join(
            value
            for value in (
                alpha.report_text,
                refs(alpha.causal_refs),
                refs(alpha.conflict_refs),
                claims,
                "\n".join(alpha.invalidation_conditions),
            )
            if value
        )
        evidence = "\n\n".join(
            value
            for value in (
                alpha.report_text,
                refs(alpha.evidence_refs),
                claims,
            )
            if value
        )
        return {
            "semantic": alpha.report_text,
            "logic": logic,
            "evidence": evidence,
        }

    def _teacher_semantic_text(
        self,
        cfg: V3ProjectConfig,
        report: V3TeacherReport,
    ) -> str:
        self.require_config(cfg)
        if str(cfg.get(cfg, "representations.semantic.teacher_source")) != (
            "all_meaningful_feature_pack_atoms"
        ):
            raise V3LossError("teacher semantic source 合同漂移")
        values = []
        for atom in sorted(report.atoms, key=lambda item: item.atom_id):
            values.extend(
                value
                for value in (
                    atom.standardized_concept.strip(),
                    atom.text.strip(),
                )
                if value
            )
        if not values:
            raise V3LossError(
                f"Teacher report {report.document_id_hash} 没有 meaningful atom"
            )
        return "\n".join(values)

    def _named_feature_text(
        self,
        cfg: V3ProjectConfig,
        feature_pack: Mapping[str, Any],
        fields: Sequence[str],
        *,
        label: str,
    ) -> str:
        self.require_config(cfg)
        wanted = set(map(str, fields))
        found: list[tuple[str, Any]] = []

        def visit(value: Any, path: str) -> None:
            if isinstance(value, Mapping):
                for key in sorted(value, key=str):
                    child = value[key]
                    child_path = f"{path}.{key}" if path else str(key)
                    if str(key) in wanted:
                        found.append((child_path, child))
                    else:
                        visit(child, child_path)
            elif isinstance(value, (list, tuple)):
                for index, child in enumerate(value):
                    visit(child, f"{path}[{index}]")

        visit(feature_pack, "")
        meaningful = [
            {"path": path, "value": value}
            for path, value in found
            if value not in (None, "", [], {})
        ]
        if not meaningful:
            raise V3LossError(f"{label} 没有冻结 FeaturePack 字段")
        return _canonical_json(meaningful)

    def _beta_text(
        self,
        cfg: V3ProjectConfig,
        conflict: V3BetaConflict,
    ) -> str:
        self.require_config(cfg)
        return _canonical_json(
            {
                "conflict_text": conflict.conflict_text,
                "force_a": conflict.force_a,
                "force_b": conflict.force_b,
                "binding_constraint": conflict.binding_constraint,
                "transmission_path": conflict.transmission_path,
                "horizon": conflict.horizon,
                "invalidation_conditions": list(
                    conflict.invalidation_conditions
                ),
                "uncertainty": conflict.uncertainty,
            }
        )


class V3LossEngine(V3ConfigBound):
    """三个等权宏观项的唯一 deterministic evaluator。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        representations: V3RepresentationCompiler | None = None,
    ) -> None:
        super().__init__(cfg)
        self._representations = representations or V3RepresentationCompiler(cfg)

    def evaluate(
        self,
        cfg: V3ProjectConfig,
        *,
        forward: V3ForwardResult,
        teacher: V3WindowTeacherPack,
        embedder: V3EmbeddingProvider,
    ) -> V3RichLossBundle:
        self.require_config(cfg)
        self._validate_loss_contract(cfg)
        plan = self._representations.plan(
            cfg,
            forward=forward,
            teacher=teacher,
        )
        vectors = self._representations.encode(cfg, plan, embedder=embedder)
        alpha_precision, alpha_loss = self._alpha_precision(
            cfg,
            forward=forward,
            teacher=teacher,
            vectors=vectors,
        )
        reaction, atom_results, reaction_loss, beta_weights = self._reaction(
            cfg,
            forward=forward,
            teacher=teacher,
            vectors=vectors,
        )
        diversity, diversity_loss = self._diversity(
            cfg,
            forward=forward,
            teacher=teacher,
            vectors=vectors,
            beta_weights=beta_weights,
        )
        attribution = self._attribution(
            cfg,
            forward=forward,
            teacher=teacher,
            reaction_atoms=atom_results,
        )
        component_losses = {
            "alpha": float(alpha_loss),
            "reaction_residual": float(reaction_loss),
            "diversity": float(diversity_loss),
        }
        total = float(sum(component_losses.values()))
        if not np.isfinite(np.asarray([*component_losses.values(), total])).all():
            raise V3LossError("RichLoss 含非有限值")
        backward_core = {
            "schema_version": str(cfg.get(cfg, "loss.schema_version")),
            "window_id": forward.window_id,
            "alpha_precision": alpha_precision,
            "reaction": reaction,
            "diversity": diversity,
            "reaction_atoms": [item.to_dict() for item in atom_results],
            "attribution": attribution,
            "component_losses": component_losses,
        }
        return V3RichLossBundle(
            schema_version=str(cfg.get(cfg, "loss.schema_version")),
            window_id=forward.window_id,
            alpha_precision=alpha_precision,
            reaction=reaction,
            diversity=diversity,
            reaction_atoms=atom_results,
            attribution=attribution,
            component_losses=component_losses,
            total_loss=total,
            payload_hash=_hash_json(backward_core),
        )

    def _alpha_precision(
        self,
        cfg: V3ProjectConfig,
        *,
        forward: V3ForwardResult,
        teacher: V3WindowTeacherPack,
        vectors: V3RepresentationVectors,
    ) -> tuple[dict[str, Any], float]:
        self.require_config(cfg)
        views = ("semantic", "logic", "evidence", "style")
        alphas = tuple(forward.alpha_outputs)
        report_rows = []
        nearest_values = []
        component_at_nearest: dict[str, list[float]] = {
            view: [] for view in views
        }
        for report in sorted(teacher.reports, key=lambda item: item.document_id_hash):
            candidates = []
            for alpha in alphas:
                distances = {}
                for view in views:
                    alpha_key = f"alpha/{alpha.node_id}/{view}"
                    target_key = (
                        f"teacher_report/{report.document_id_hash}/{view}"
                    )
                    if view == "style":
                        distance = _squared_unit_distance(
                            vectors.style(alpha_key),
                            vectors.style(target_key),
                        )
                    else:
                        distance = _squared_unit_distance(
                            vectors.vector(alpha_key),
                            vectors.vector(target_key),
                        )
                    distances[view] = distance
                report_distance = float(
                    sum(distances.values()) / len(views)
                )
                candidates.append(
                    {
                        "alpha_id": alpha.node_id,
                        "distances": distances,
                        "report_distance": report_distance,
                    }
                )
            candidates.sort(
                key=lambda item: (item["report_distance"], item["alpha_id"])
            )
            nearest = candidates[0]
            nearest_values.append(float(nearest["report_distance"]))
            for view in views:
                component_at_nearest[view].append(
                    float(nearest["distances"][view])
                )
            worst = max(
                views,
                key=lambda view: (nearest["distances"][view], view),
            )
            report_rows.append(
                {
                    "target_report_id": report.document_id_hash,
                    "nearest_alpha_id": nearest["alpha_id"],
                    "nearest_report_distance": nearest["report_distance"],
                    "nearest_worst_view": worst,
                    "alpha_candidates": candidates,
                }
            )
        loss = float(np.mean(nearest_values))
        return (
            {
                "representation_views": list(views),
                "equal_view_weight": 0.25,
                "report_matches": report_rows,
                "mean_nearest_component_distance": {
                    view: float(np.mean(values))
                    for view, values in component_at_nearest.items()
                },
                "loss": loss,
                "representation_plan_hash": vectors.plan_hash,
                "vector_manifest_hash": vectors.vector_manifest_hash,
                "embedding_model_id": vectors.embedding_model_id,
            },
            loss,
        )

    def _reaction(
        self,
        cfg: V3ProjectConfig,
        *,
        forward: V3ForwardResult,
        teacher: V3WindowTeacherPack,
        vectors: V3RepresentationVectors,
    ) -> tuple[
        dict[str, Any],
        tuple[V3ReactionAtomResult, ...],
        float,
        np.ndarray,
    ]:
        self.require_config(cfg)
        alpha_ids = tuple(item.node_id for item in forward.alpha_outputs)
        beta_ids = tuple(
            item.conflict_id for item in forward.beta_output.conflicts
        )
        alpha = np.stack(
            [vectors.vector(f"alpha/{item}/semantic") for item in alpha_ids],
            axis=1,
        ).astype(np.float64)
        beta = np.stack(
            [vectors.vector(f"beta/{item}/semantic") for item in beta_ids],
            axis=1,
        ).astype(np.float64)
        joint = np.concatenate([alpha, beta], axis=1)
        atoms = tuple(
            atom
            for report in sorted(
                teacher.reports,
                key=lambda item: item.document_id_hash,
            )
            for atom in sorted(report.atoms, key=lambda item: item.atom_id)
        )
        results: list[V3ReactionAtomResult] = []
        beta_weight_rows: list[np.ndarray] = []
        for atom in atoms:
            y = np.asarray(
                vectors.vector(f"teacher_atom/{atom.atom_id}/semantic"),
                dtype=np.float64,
            )
            alpha_solution = self._solve_simplex(cfg, alpha, y)
            joint_solution = self._solve_simplex(cfg, joint, y)
            if joint_solution.residual > alpha_solution.residual + 1e-6:
                raise V3LossError(
                    f"joint simplex 不应劣于 Alpha-only: {atom.atom_id}"
                )
            alpha_weights = joint_solution.weights[: len(alpha_ids)]
            beta_weights = joint_solution.weights[len(alpha_ids) :]
            beta_weight_rows.append(beta_weights)
            alpha_cos = y @ alpha
            beta_cos = y @ beta
            nearest_alpha_index = int(np.argmax(alpha_cos))
            nearest_beta_index = int(np.argmax(beta_cos))
            fully_uncovered = bool(
                max(float(np.max(alpha_cos)), float(np.max(beta_cos))) <= 0.0
            )
            results.append(
                V3ReactionAtomResult(
                    atom_id=atom.atom_id,
                    alpha_weights=tuple(float(value) for value in alpha_weights),
                    beta_weights=tuple(float(value) for value in beta_weights),
                    nearest_alpha_id=alpha_ids[nearest_alpha_index],
                    nearest_beta_id=beta_ids[nearest_beta_index],
                    alpha_only_residual=alpha_solution.residual,
                    joint_residual=joint_solution.residual,
                    beta_marginal_improvement=max(
                        0.0,
                        alpha_solution.residual - joint_solution.residual,
                    ),
                    fully_uncovered=fully_uncovered,
                    solver_status=joint_solution.status,
                    solver_iterations=joint_solution.iterations,
                    kkt_error=joint_solution.kkt_error,
                )
            )
        beta_matrix = np.stack(beta_weight_rows, axis=0)
        residuals = [item.joint_residual for item in results]
        loss = float(np.mean(residuals))
        return (
            {
                "alpha_ids": list(alpha_ids),
                "beta_ids": list(beta_ids),
                "atom_count": len(results),
                "mean_alpha_only_residual": float(
                    np.mean([item.alpha_only_residual for item in results])
                ),
                "mean_joint_residual": loss,
                "mean_beta_marginal_improvement": float(
                    np.mean(
                        [item.beta_marginal_improvement for item in results]
                    )
                ),
                "fully_uncovered_atom_ids": [
                    item.atom_id for item in results if item.fully_uncovered
                ],
                "solver_status_counts": {
                    status: sum(item.solver_status == status for item in results)
                    for status in sorted({item.solver_status for item in results})
                },
                "loss": loss,
            },
            tuple(results),
            loss,
            beta_matrix,
        )

    def _solve_simplex(
        self,
        cfg: V3ProjectConfig,
        matrix: np.ndarray,
        target: np.ndarray,
    ) -> _SimplexSolution:
        self.require_config(cfg)
        x = np.asarray(matrix, dtype=np.float64)
        y = np.asarray(target, dtype=np.float64)
        if x.ndim != 2 or y.ndim != 1 or x.shape[0] != y.shape[0]:
            raise V3LossError("simplex matrix/target shape 非法")
        if not np.isfinite(x).all() or not np.isfinite(y).all():
            raise V3LossError("simplex 输入含非有限值")
        count = x.shape[1]
        if count < 1:
            raise V3LossError("simplex 没有候选头")
        epsilon = float(cfg.get(cfg, "loss.reaction.epsilon"))
        tolerance = float(cfg.get(cfg, "loss.reaction.tolerance"))
        max_iterations = int(cfg.get(cfg, "loss.reaction.max_iterations"))
        gram = x.T @ x
        largest = float(np.linalg.eigvalsh(gram)[-1])
        if largest <= epsilon:
            raise V3LossError("simplex Gram 最大特征值退化")
        step = 1.0 / (2.0 * largest)
        weights = np.full(count, 1.0 / count, dtype=np.float64)
        status = "max_iterations"
        iterations = max_iterations
        for iteration in range(1, max_iterations + 1):
            gradient = 2.0 * x.T @ (x @ weights - y)
            updated = self._project_simplex(cfg, weights - step * gradient)
            if float(np.max(np.abs(updated - weights))) <= tolerance:
                weights = updated
                status = "converged"
                iterations = iteration
                break
            weights = updated
        gradient = 2.0 * x.T @ (x @ weights - y)
        fixed_point = self._project_simplex(cfg, weights - step * gradient)
        kkt_error = float(np.max(np.abs(weights - fixed_point)))
        residual = float(np.sum((y - x @ weights) ** 2))
        if (
            np.any(weights < -tolerance)
            or not math.isclose(float(weights.sum()), 1.0, abs_tol=1e-7)
            or not np.isfinite([residual, kkt_error]).all()
        ):
            raise V3LossError("simplex 解不满足非负单纯形")
        weights.setflags(write=False)
        return _SimplexSolution(
            weights=weights,
            residual=residual,
            status=status,
            iterations=iterations,
            kkt_error=kkt_error,
        )

    def _project_simplex(
        self,
        cfg: V3ProjectConfig,
        value: np.ndarray,
    ) -> np.ndarray:
        self.require_config(cfg)
        vector = np.asarray(value, dtype=np.float64)
        ordered = np.sort(vector)[::-1]
        cumulative = np.cumsum(ordered) - 1.0
        indices = np.arange(1, len(vector) + 1, dtype=np.float64)
        positive = ordered - cumulative / indices > 0
        if not np.any(positive):
            raise V3LossError("欧氏单纯形投影未找到有效 rho")
        rho = int(np.nonzero(positive)[0][-1])
        theta = cumulative[rho] / float(rho + 1)
        projected = np.maximum(vector - theta, 0.0)
        projected /= projected.sum()
        return projected

    def _diversity(
        self,
        cfg: V3ProjectConfig,
        *,
        forward: V3ForwardResult,
        teacher: V3WindowTeacherPack,
        vectors: V3RepresentationVectors,
        beta_weights: np.ndarray,
    ) -> tuple[dict[str, Any], float]:
        self.require_config(cfg)
        alpha_ids = tuple(item.node_id for item in forward.alpha_outputs)
        beta_ids = tuple(
            item.conflict_id for item in forward.beta_output.conflicts
        )
        alpha = np.stack(
            [vectors.vector(f"alpha/{item}/semantic") for item in alpha_ids]
        ).astype(np.float64)
        beta = np.stack(
            [vectors.vector(f"beta/{item}/semantic") for item in beta_ids]
        ).astype(np.float64)
        atoms = np.stack(
            [
                vectors.vector(f"teacher_atom/{atom.atom_id}/semantic")
                for report in sorted(
                    teacher.reports,
                    key=lambda item: item.document_id_hash,
                )
                for atom in sorted(report.atoms, key=lambda item: item.atom_id)
            ]
        ).astype(np.float64)
        epsilon = float(cfg.get(cfg, "loss.reaction.epsilon"))
        mean = atoms.mean(axis=0)
        mean_norm = float(np.linalg.norm(mean))
        degenerate_theme = mean_norm <= epsilon
        theme = np.zeros_like(mean) if degenerate_theme else mean / mean_norm
        alpha_residual = alpha - np.outer(alpha @ theme, theme)
        beta_residual = beta - np.outer(beta @ theme, theme)
        alpha_raw = alpha @ alpha.T
        beta_raw = beta @ beta.T
        alpha_corr, alpha_degenerate, alpha_penalty = self._residual_pair_penalty(
            cfg,
            alpha_residual,
            alpha_ids,
        )
        beta_corr, beta_degenerate, beta_penalty = self._residual_pair_penalty(
            cfg,
            beta_residual,
            beta_ids,
        )
        responsibilities = np.asarray(beta_weights, dtype=np.float64).mean(axis=0)
        total_responsibility = float(responsibilities.sum())
        if total_responsibility <= epsilon:
            distribution = np.zeros_like(responsibilities)
            entropy = 0.0
            collapse = float(
                cfg.get(
                    cfg,
                    "loss.diversity.zero_beta_responsibility_penalty",
                )
            )
        else:
            distribution = responsibilities / total_responsibility
            nonzero = distribution[distribution > 0]
            entropy = float(-np.sum(nonzero * np.log(nonzero)))
            normalized_entropy = entropy / math.log(len(beta_ids))
            collapse = float(1.0 - normalized_entropy)
        normalized_entropy = (
            0.0
            if total_responsibility <= epsilon
            else entropy / math.log(len(beta_ids))
        )
        loss = float((alpha_penalty + beta_penalty + collapse) / 3.0)
        return (
            {
                "common_theme_vector_hash": hashlib.sha256(
                    np.asarray(theme, dtype=np.float32).tobytes()
                ).hexdigest(),
                "degenerate_common_theme": degenerate_theme,
                "alpha_ids": list(alpha_ids),
                "beta_ids": list(beta_ids),
                "alpha_raw_correlation": alpha_raw.tolist(),
                "beta_raw_correlation": beta_raw.tolist(),
                "alpha_residual_correlation": alpha_corr.tolist(),
                "beta_residual_correlation": beta_corr.tolist(),
                "alpha_degenerate_residual_ids": list(alpha_degenerate),
                "beta_degenerate_residual_ids": list(beta_degenerate),
                "alpha_pair_penalty": alpha_penalty,
                "beta_pair_penalty": beta_penalty,
                "beta_mean_responsibility": responsibilities.tolist(),
                "beta_responsibility_distribution": distribution.tolist(),
                "beta_responsibility_entropy": entropy,
                "beta_normalized_entropy": normalized_entropy,
                "beta_collapse": collapse,
                "loss": loss,
            },
            loss,
        )

    def _residual_pair_penalty(
        self,
        cfg: V3ProjectConfig,
        residuals: np.ndarray,
        ids: Sequence[str],
    ) -> tuple[np.ndarray, tuple[str, ...], float]:
        self.require_config(cfg)
        epsilon = float(cfg.get(cfg, "loss.reaction.epsilon"))
        degenerate_penalty = float(
            cfg.get(
                cfg,
                "loss.diversity.degenerate_residual_pair_penalty",
            )
        )
        norms = np.linalg.norm(residuals, axis=1)
        degenerate = norms <= epsilon
        correlation = np.zeros((len(ids), len(ids)), dtype=np.float64)
        penalties = []
        for left in range(len(ids)):
            for right in range(len(ids)):
                if left == right:
                    correlation[left, right] = 0.0 if degenerate[left] else 1.0
                    continue
                if degenerate[left] or degenerate[right]:
                    penalties.append(degenerate_penalty)
                    continue
                cosine = float(
                    residuals[left].dot(residuals[right])
                    / (norms[left] * norms[right])
                )
                correlation[left, right] = float(np.clip(cosine, -1.0, 1.0))
                penalties.append(correlation[left, right] ** 2)
        if not penalties:
            raise V3LossError("多样性至少需要两个头")
        return (
            correlation,
            tuple(str(ids[index]) for index in np.nonzero(degenerate)[0]),
            float(np.mean(penalties)),
        )

    def _attribution(
        self,
        cfg: V3ProjectConfig,
        *,
        forward: V3ForwardResult,
        teacher: V3WindowTeacherPack,
        reaction_atoms: Sequence[V3ReactionAtomResult],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        block_rows = [
            {
                "anonymous_block_id": row.anonymous_block_id,
                "source_node_ids": list(row.source_node_ids),
                "source_document_hashes": list(row.source_document_hashes),
                "tool_ledger_hashes": list(row.tool_ledger_hashes),
                "alpha_claim_ids": list(row.downstream_attribution),
            }
            for row in forward.fusion.private_sidecar
        ]
        claim_to_beta = {}
        all_claims: set[str] = set()
        for row in forward.alpha_identity_sidecar:
            all_claims.update(map(str, row["opaque_claim_ids"]))
            for claim_id, conflicts in row.get(
                "beta_conflict_attribution", {}
            ).items():
                claim_to_beta[str(claim_id)] = list(map(str, conflicts))
        beta_ids = tuple(
            item.conflict_id for item in forward.beta_output.conflicts
        )
        beta_to_atoms = {
            beta_id: [
                {
                    "atom_id": result.atom_id,
                    "weight": result.beta_weights[index],
                }
                for result in reaction_atoms
                if result.beta_weights[index] > 0
            ]
            for index, beta_id in enumerate(beta_ids)
        }
        used_blocks = {
            row["anonymous_block_id"]
            for row in block_rows
            if row["alpha_claim_ids"]
        }
        used_claims = {
            claim_id for claim_id, conflicts in claim_to_beta.items() if conflicts
        }
        target_atom_ids = {
            atom.atom_id for report in teacher.reports for atom in report.atoms
        }
        if {item.atom_id for item in reaction_atoms} != target_atom_ids:
            raise V3LossError("Reaction atom attribution 与 Teacher 不闭合")
        return {
            "workflow_block_to_alpha_claim": block_rows,
            "alpha_claim_to_beta_conflict": claim_to_beta,
            "beta_conflict_to_teacher_atom": beta_to_atoms,
            "unused_anonymous_block_ids": sorted(
                {
                    row["anonymous_block_id"] for row in block_rows
                }
                - used_blocks
            ),
            "unused_alpha_claim_ids": sorted(all_claims - used_claims),
            "contract_errors": [],
        }

    def _validate_loss_contract(self, cfg: V3ProjectConfig) -> None:
        self.require_config(cfg)
        if dict(cfg.get(cfg, "loss.macro_weights")) != {
            "alpha": 1.0,
            "reaction_residual": 1.0,
            "diversity": 1.0,
        }:
            raise V3LossError("三个宏观 loss 必须等权为 1")
        expected = {
            "solver": "projected_gradient_simplex.v1",
            "nonnegative": True,
            "sum_to_one": True,
            "initialization": "uniform",
            "step_size": "inverse_twice_largest_eigenvalue",
            "solve_alpha_only_baseline": True,
            "llm_computation_allowed": False,
            "fully_uncovered_rule": "max_head_cosine_le_zero",
        }
        reaction = cfg.get(cfg, "loss.reaction")
        for key, value in expected.items():
            if reaction[key] != value:
                raise V3LossError(f"loss.reaction.{key} 合同漂移")
