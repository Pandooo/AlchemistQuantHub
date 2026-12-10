"""月末 acceptance replay 的无权重、可审计确定性样本选择。"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

import numpy as np
import pandas as pd

from .config import ConfigBound, ProjectConfig
from .context_network import EmbeddingProvider
from .formal_corpus import FormalSample
from .loss import target_atoms


class ReplaySelectionError(RuntimeError):
    """replay 样本、向量、月份或确定性选择合同失败。"""


class ReplayShortageError(ReplaySelectionError):
    def __init__(self, *, batch_id: str, required: int, available: int) -> None:
        self.batch_id = batch_id
        self.required = required
        self.available = available
        super().__init__(
            f"{batch_id} replay 样本不足: required={required}, available={available}"
        )


@dataclass(frozen=True)
class ReplaySelection:
    schema_version: str
    batch_id: str
    selected: tuple[FormalSample, ...]
    audit: tuple[dict[str, Any], ...]
    selection_hash: str


def replay_semantic_text(sample: FormalSample) -> str:
    atoms = target_atoms(sample.feature_pack)
    payload = [
        {"atom_type": atom.atom_type, "text": atom.text}
        for atom in atoms
        if atom.text.strip()
    ]
    if not payload:
        raise ReplaySelectionError(
            f"replay 目标没有可解释原子: {sample.document_id}"
        )
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


class DeterministicReplaySelector(ConfigBound):
    """按“新Topic → 新时间带 → maximin语义 → 时间距离 → seed”选样。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        embedder: EmbeddingProvider,
    ) -> None:
        super().__init__(cfg)
        self.embedder = embedder

    def select(
        self,
        cfg: ProjectConfig,
        *,
        samples: Sequence[FormalSample],
        batch_id: str,
        master_seed: int,
    ) -> ReplaySelection:
        self.require_config(cfg)
        required = int(cfg.get("training.acceptance_replay_samples"))
        ordered = tuple(
            sorted(samples, key=lambda item: (item.publish_ts, item.document_id))
        )
        if len(ordered) < required:
            raise ReplayShortageError(
                batch_id=batch_id,
                required=required,
                available=len(ordered),
            )
        if len({sample.document_id for sample in ordered}) != len(ordered):
            raise ReplaySelectionError("replay 候选 document_id 重复")
        if any(sample.split != "train" for sample in ordered):
            raise ReplaySelectionError("acceptance replay 只能读取 train 样本")
        month_ids = {
            pd.Timestamp(sample.publish_ts).strftime("%Y-%m") for sample in ordered
        }
        matched = re.fullmatch(r"epoch_\d{4}__(\d{4}-\d{2})", batch_id)
        calendar_month = matched.group(1) if matched else batch_id
        if month_ids != {calendar_month}:
            raise ReplaySelectionError("replay 候选必须全部属于 batch 自然月")

        vectors = np.asarray(
            self.embedder.encode(
                cfg,
                [replay_semantic_text(sample) for sample in ordered],
            ),
            dtype=np.float64,
        )
        if vectors.ndim != 2 or vectors.shape[0] != len(ordered):
            raise ReplaySelectionError("replay embedding shape 非法")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        if not np.isfinite(vectors).all() or np.any(norms <= 0):
            raise ReplaySelectionError("replay embedding 含非有限值或零向量")
        vectors = vectors / norms
        timestamps = np.asarray(
            [pd.Timestamp(sample.publish_ts).value for sample in ordered],
            dtype=np.int64,
        )
        time_bands = np.asarray(
            [min(3, (position * 4) // len(ordered)) for position in range(len(ordered))],
            dtype=np.int64,
        )
        seed_ranks = [
            int(
                sha256(
                    (
                        f"{master_seed}|acceptance_replay|{batch_id}|"
                        f"{sample.document_id}"
                    ).encode()
                ).hexdigest(),
                16,
            )
            for sample in ordered
        ]

        selected_indices = [min(range(len(ordered)), key=seed_ranks.__getitem__)]
        audit: list[dict[str, Any]] = [
            {
                "step": 0,
                "document_id": ordered[selected_indices[0]].document_id,
                "rule": "minimum_seed_rank_anchor",
                "primary_topic_code": ordered[
                    selected_indices[0]
                ].primary_topic_code,
                "time_band": int(time_bands[selected_indices[0]]),
            }
        ]
        while len(selected_indices) < required:
            selected_topics = {
                ordered[index].primary_topic_code for index in selected_indices
            }
            selected_bands = {int(time_bands[index]) for index in selected_indices}

            def priority(
                index: int,
                selected_topics: frozenset[str] = frozenset(selected_topics),
                selected_bands: frozenset[int] = frozenset(selected_bands),
            ) -> tuple[int, int, float, int, int]:
                semantic_distance = min(
                    1.0 - float(vectors[index] @ vectors[chosen])
                    for chosen in selected_indices
                )
                time_distance = min(
                    abs(int(timestamps[index]) - int(timestamps[chosen]))
                    for chosen in selected_indices
                )
                return (
                    int(ordered[index].primary_topic_code not in selected_topics),
                    int(int(time_bands[index]) not in selected_bands),
                    semantic_distance,
                    time_distance,
                    -seed_ranks[index],
                )

            candidates = [
                index for index in range(len(ordered)) if index not in selected_indices
            ]
            chosen = max(candidates, key=priority)
            chosen_priority = priority(chosen)
            selected_indices.append(chosen)
            audit.append(
                {
                    "step": len(selected_indices) - 1,
                    "document_id": ordered[chosen].document_id,
                    "rule": (
                        "lexicographic_new_topic_then_new_time_band_then_"
                        "semantic_maximin_then_time_distance_then_seed"
                    ),
                    "primary_topic_code": ordered[chosen].primary_topic_code,
                    "time_band": int(time_bands[chosen]),
                    "introduced_new_topic": bool(chosen_priority[0]),
                    "introduced_new_time_band": bool(chosen_priority[1]),
                    "semantic_min_distance": float(chosen_priority[2]),
                    "time_min_distance_ns": int(chosen_priority[3]),
                }
            )
        core = {
            "schema_version": "deterministic_replay_selection.v1.4",
            "config_hash": cfg.config_hash,
            "batch_id": batch_id,
            "calendar_month": calendar_month,
            "master_seed": int(master_seed),
            "required": required,
            "candidate_ids": [sample.document_id for sample in ordered],
            "selected_ids": [ordered[index].document_id for index in selected_indices],
            "audit": audit,
        }
        selection_hash = sha256(
            json.dumps(
                core,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        return ReplaySelection(
            schema_version=str(core["schema_version"]),
            batch_id=batch_id,
            selected=tuple(ordered[index] for index in selected_indices),
            audit=tuple(audit),
            selection_hash=selection_hash,
        )
