"""ModelRegistry — model 发现 + 加载 (类比 FactorRegistry).

discover():
- research: 扫 model/research/<user>/<name>/exploration/model.py + .../model.py
- standard: 读 model/catalog.yaml#models

load(model_code, layer="any") → BaseModel 子类 (动态 import)
"""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from quant_core.model.legacy import BaseModel

RESEARCH_ROOT = Path("model/research")
STANDARD_CATALOG = Path("model/catalog.yaml")


@dataclass(frozen=True)
class ModelEntry:
    model_code: str
    layer: str  # "research" | "standard"
    path: Path
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ModelRegistry:
    research_root: Path = RESEARCH_ROOT
    catalog_path: Path = STANDARD_CATALOG

    def discover(self) -> list[ModelEntry]:
        entries: list[ModelEntry] = []
        if self.research_root.exists():
            # 优先匹配 exploration/model.py (与 factor/strategy 同构)
            for model_py in sorted(self.research_root.glob("*/*/exploration/model.py")):
                code = model_py.parts[-3]  # <name>
                entries.append(
                    ModelEntry(model_code=code, layer="research", path=model_py)
                )
            # 兼容根目录 model.py (轻量探索场景)
            for model_py in sorted(self.research_root.glob("*/*/model.py")):
                code = model_py.parts[-2]
                if not any(e.model_code == code and e.layer == "research" for e in entries):
                    entries.append(
                        ModelEntry(model_code=code, layer="research", path=model_py)
                    )
        if self.catalog_path.exists():
            with self.catalog_path.open(encoding="utf-8") as f:
                catalog = yaml.safe_load(f) or {}
            for code, meta in (catalog.get("models") or {}).items():
                entries.append(
                    ModelEntry(
                        model_code=code,
                        layer="standard",
                        path=Path(meta.get("path", "")),
                        metadata=dict(meta),
                    )
                )
        return entries

    def load(self, model_code: str, layer: str = "any") -> type[BaseModel]:
        target = model_code.upper()
        for entry in self.discover():
            # 大小写不敏感: discover 用目录名 (snake_case), BaseModel.model_code 是 UPPER_SNAKE
            if entry.model_code.upper() != target:
                continue
            if layer != "any" and entry.layer != layer:
                continue
            return load_model_class(entry.path)
        raise KeyError(
            f"model_code={model_code!r} (layer={layer!r}) 未在 research/standard 找到"
        )

    def rebuild_catalog(
        self,
        standard_root: Path | str = "model/standard",
    ) -> Path:
        """扫 model/standard/<cat>/<name>/v{N}/ 的 MANIFEST.json + 类属性 → 重建 catalog.yaml.

        派生索引规则 (与 factor/standard/catalog.yaml 同构):
            models:
              <model_code>:
                path: model/standard/<cat>/<name>/v{N}/model.py
                version: v{N}
                category: ...
                scorer_hint: ...
                source_factors: [...]
                metrics: {peer_delta_ic_top3, ic_mean, ...}
        """
        import json
        standard = Path(standard_root)
        models: dict[str, dict[str, Any]] = {}
        if standard.exists():
            for manifest in sorted(standard.glob("*/*/v*/MANIFEST.json")):
                try:
                    payload = json.loads(manifest.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001
                    continue
                code = payload.get("model_code")
                if not code:
                    continue
                models[code] = {
                    "path": str(manifest.parent / "model.py"),
                    "version": payload.get("version"),
                    "category": payload.get("category"),
                    "scorer_hint": payload.get("scorer_hint"),
                    "source_factors": payload.get("source_factors", []),
                    "metrics": payload.get("metrics", {}),
                    "origin": payload.get("origin"),
                }
        catalog_payload = {
            "schema_version": "1.0.0a0",
            "models": models,
        }
        self.catalog_path.parent.mkdir(parents=True, exist_ok=True)
        with self.catalog_path.open("w", encoding="utf-8") as f:
            yaml.safe_dump(catalog_payload, f, allow_unicode=True, sort_keys=False)
        return self.catalog_path


def load_model_class(file_path: str | Path) -> type[BaseModel]:
    """动态导入 model.py, 返回首个 BaseModel 子类."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"model.py not found: {path}")
    spec = importlib.util.spec_from_file_location(
        f"_aqh_model_{path.stem}_{abs(hash(str(path)))}", path
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载 {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in dir(module):
        obj = getattr(module, name)
        if (
            isinstance(obj, type)
            and issubclass(obj, BaseModel)
            and obj is not BaseModel
        ):
            return obj
    raise ValueError(f"{path}: 未找到 BaseModel 子类 (确认 class 继承 BaseModel)")
