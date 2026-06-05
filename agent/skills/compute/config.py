"""Shared config helpers for AQH cloud compute skills."""

from __future__ import annotations

from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
AUTO_COMPUTE_CONFIG = ROOT / "config" / "auto_compute.yaml"
LEGACY_CONFIGS = {
    "featurize": ROOT / "config" / "featurize.yaml",
    "autodl": ROOT / "config" / "autodl.yaml",
}
LEGACY_FEATURIZE_SSH = ROOT / "config" / "featurize_ssh.yaml"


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


def _legacy_featurize_ssh() -> dict[str, Any]:
    data = _load_yaml(LEGACY_FEATURIZE_SSH)
    if not data:
        return {}
    return {
        "ssh": {
            "host": data.get("host", ""),
            "port": data.get("port", 22),
            "user": data.get("user", "root"),
            "password": data.get("password", ""),
        }
    }


def load_auto_compute_config() -> dict[str, Any]:
    """Load unified config and merge legacy per-platform files as read-only fallback."""
    config = _load_yaml(AUTO_COMPUTE_CONFIG)

    for platform, legacy_path in LEGACY_CONFIGS.items():
        if config.get(platform):
            continue
        legacy = _load_yaml(legacy_path)
        if legacy:
            config[platform] = legacy

    if not config.get("featurize"):
        legacy_ssh = _legacy_featurize_ssh()
        if legacy_ssh:
            config["featurize"] = legacy_ssh

    return config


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
