"""quant_core.experience — 经验沉淀检索 (factor + strategy + model 三域共用底座).

提供 ExperienceStore / ExperienceRetriever — 不破坏 factor / strategy 既有 skill 脚本
(它们自包含读写 .data/experience/{domain}/), 新接入的 model 域直接走本模块.

domain ∈ {"factor", "strategy", "model"}
"""

from quant_core.experience.store import (
    EXPERIENCE_ROOT,
    ExperienceEntry,
    ExperienceRetriever,
    ExperienceStore,
)

__all__ = [
    "EXPERIENCE_ROOT",
    "ExperienceEntry",
    "ExperienceStore",
    "ExperienceRetriever",
]
