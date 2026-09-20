"""Shared config helpers for AQH cloud compute skills."""

from __future__ import annotations

from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
AUTO_COMPUTE_CONFIG = ROOT / "config" / "auto_compute.yaml"


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    import yaml

    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data if isinstance(data, dict) else {}


def _dump_yaml(path: Path, data: dict[str, Any]) -> None:
    import yaml

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def load_auto_compute_config() -> dict[str, Any]:
    """Load the unified auto_compute config (the single source; no per-platform fallbacks)."""
    return _load_yaml(AUTO_COMPUTE_CONFIG)


def get_platform_config(platform: str) -> dict[str, Any]:
    data = load_auto_compute_config().get(platform, {})
    return data if isinstance(data, dict) else {}


def save_platform_config(platform: str, platform_config: dict[str, Any]) -> None:
    config = load_auto_compute_config()
    config[platform] = platform_config
    _dump_yaml(AUTO_COMPUTE_CONFIG, config)


def update_platform_config(platform: str, updates: dict[str, Any]) -> dict[str, Any]:
    data = get_platform_config(platform)
    data.update(updates)
    save_platform_config(platform, data)
    return data
