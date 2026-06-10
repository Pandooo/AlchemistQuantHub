"""RawCatalog — raw 层元数据查询 (统一状态库 raw_registry 表 + .data/raw/)。

统一收口 (2026-06-10): 默认从状态库 (settings state_db) 读取 raw 数据集声明;
data/registry.yaml 是编辑/审计格式, 经 `python -m quant_core.state_index registry-sync`
导入状态库。显式传 registry_path 时保持 yaml 直读 (测试/工具兼容)。

提供:
- list / list_by_source / list_by_tag — 列举
- get(dataset) → RawSpec
- by_field(field_name) → list[RawSpec] — 含此字段的所有 dataset
- suggest(intent, limit=5) — 业务语义匹配 (description + tags + 字段)
- latest_partition_at(dataset) → str | None — 增量调度用
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

import yaml

from quant_core.data.raw_layer.spec import RawSpec


REGISTRY_PATH = Path("data/registry.yaml")


class RawCatalog:
    def __init__(
        self,
        registry_path: str | Path | None = None,
        raw_root: str | Path = ".data/raw",
    ) -> None:
        # 显式传 registry_path → yaml 直读 (测试/工具); 不传 → 状态库
        self.registry_path = Path(registry_path) if registry_path else None
        self.raw_root = Path(raw_root)
        self._specs: dict[str, RawSpec] = {}
        self._loaded = False

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        if self.registry_path is None:
            self._load_from_state_db()
        else:
            self._load_from_yaml(self.registry_path)
        self._loaded = True

    def _load_from_state_db(self) -> None:
        from quant_core.state_index.registry_sync import load_raw_registry_from_db

        datasets = load_raw_registry_from_db()
        if not datasets:
            # 状态库为空 (未初始化) — legacy yaml 在则 fallback (迁移兼容), 否则空 catalog
            if REGISTRY_PATH.exists():
                import warnings
                warnings.warn(
                    "raw_registry 状态库为空, fallback legacy data/registry.yaml — "
                    "运行 bin/init_state_db.sh 或 `state_index registry-import raw <yaml>` 收口",
                    stacklevel=3,
                )
                self._load_from_yaml(REGISTRY_PATH)
            return
        for dataset_name, entry in datasets.items():
            spec = RawSpec.from_dict(entry, dataset=dataset_name)
            self._specs[spec.dataset] = spec

    def _load_from_yaml(self, path: Path) -> None:
        if not path.exists():
            return
        try:
            payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise RuntimeError(f"registry.yaml 解析失败: {exc}") from exc
        for dataset_name, entry in (payload.get("datasets") or {}).items():
            spec = RawSpec.from_dict(entry, dataset=dataset_name)
            self._specs[spec.dataset] = spec

    def reload(self) -> None:
        self._loaded = False
        self._specs.clear()
        self._ensure_loaded()

    def list(self) -> list[RawSpec]:
        self._ensure_loaded()
        return sorted(self._specs.values(), key=lambda s: s.dataset)

    def list_datasets(self) -> list[str]:
        self._ensure_loaded()
        return sorted(self._specs)

    def list_by_source(self, source: str) -> list[RawSpec]:
        self._ensure_loaded()
        return [s for s in self._specs.values() if s.source == source]

    def list_by_tag(self, tag: str) -> list[RawSpec]:
        self._ensure_loaded()
        return [s for s in self._specs.values() if tag in s.tags]

    def get(self, dataset: str) -> RawSpec:
        self._ensure_loaded()
        if dataset not in self._specs:
            raise KeyError(f"dataset {dataset!r} 不在 raw_registry (状态库/registry.yaml)")
        return self._specs[dataset]

    def by_field(self, field_name: str) -> list[RawSpec]:
        """含某字段名的所有 dataset (从 fields 字段或 date_col/asset_col 反查)。"""
        self._ensure_loaded()
        result: list[RawSpec] = []
        for spec in self._specs.values():
            if spec.fields and field_name in spec.fields:
                result.append(spec)
                continue
            if field_name in (spec.date_col, spec.asset_col):
                result.append(spec)
        return result

    def suggest(self, intent: str, *, limit: int = 5) -> list[tuple[RawSpec, float]]:
        """业务语义匹配: 计算 intent 在 description / tags / dataset 名上的命中分。

        简单 BM25-like 评分: 命中 description 词 +1, tag 完全匹配 +2, dataset 名部分匹配 +1.5
        返回 top-limit (spec, score) 按分降序。
        """
        self._ensure_loaded()
        tokens = [t.strip() for t in re.split(r"[\s,，]+", intent) if t.strip()]
        if not tokens:
            return []
        scored: list[tuple[RawSpec, float]] = []
        for spec in self._specs.values():
            score = 0.0
            text = (spec.description + " " + spec.dataset).lower()
            for tok in tokens:
                tok_lower = tok.lower()
                if tok_lower in text:
                    score += 1.0
                if tok in spec.tags:
                    score += 2.0
                if tok_lower in spec.dataset.lower():
                    score += 1.5
            if score > 0:
                scored.append((spec, score))
        scored.sort(key=lambda x: -x[1])
        return scored[:limit]

    def latest_partition_at(self, dataset: str) -> str | None:
        """raw 层最新分片名 (用于增量调度)。"""
        from quant_core.data.raw_layer.loader import ParquetPartitionLoader

        spec = self.get(dataset)
        loader = ParquetPartitionLoader(self.raw_root)
        partitions = loader.available_partitions(spec)
        return partitions[-1] if partitions else None

    def add_spec(self, spec: RawSpec) -> None:
        """运行时注册新 dataset (不持久化到 yaml; 用于测试 / 临时探索)。"""
        self._ensure_loaded()
        self._specs[spec.dataset] = spec

    def write_registry(self, target: str | Path | None = None) -> Path:
        """把当前 specs 落回 yaml (用于 agent 提议新 dataset 后落地)。"""
        self._ensure_loaded()
        out = Path(target) if target else self.registry_path
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": "1.0.0a1",
            "datasets": {s.dataset: s.to_dict() for s in self._specs.values()},
        }
        out.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=True), encoding="utf-8")
        return out
