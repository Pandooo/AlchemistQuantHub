"""
统一配置管理。

加载优先级（高 -> 低）：
  1. 环境变量（KEY 格式：AQH__SECTION__KEY，双下划线分隔层级）
  2. config/settings.yaml（实际配置，被 .gitignore 忽略）
  3. config/settings.example.yaml（默认值兜底）
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


_PROJECT_ROOT = Path(__file__).parent.parent
_CONFIG_DIR = _PROJECT_ROOT / "config"


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _deep_merge(base: dict, override: dict) -> dict:
    """递归合并两个字典，override 的值优先。"""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _apply_env_overrides(config: dict[str, Any]) -> dict[str, Any]:
    """
    将 AQH__SECTION__KEY=value 形式的环境变量写入配置。
    例如 AQH__DATABASE__DEFAULT=sqlite:///data/test.db
    """
    prefix = "AQH__"
    for raw_key, value in os.environ.items():
        if not raw_key.startswith(prefix):
            continue
        parts = raw_key[len(prefix):].lower().split("__")
        target = config
        for part in parts[:-1]:
            target = target.setdefault(part, {})
        target[parts[-1]] = value
    return config


class AppConfig:
    """应用配置对象，提供点访问方式读取各节配置。"""

    def __init__(self) -> None:
        example = _load_yaml(_CONFIG_DIR / "settings.example.yaml")
        actual = _load_yaml(_CONFIG_DIR / "settings.yaml")
        merged = _deep_merge(example, actual)
        self._data: dict[str, Any] = _apply_env_overrides(merged)

    # ── 便捷属性 ──────────────────────────────────────────────────

    @property
    def database(self) -> dict[str, Any]:
        return self._data.get("database", {})

    @property
    def db_url(self) -> str:
        return self.database.get("default", "sqlite:///data/mymcp.db")

    @property
    def storage(self) -> dict[str, Any]:
        return self._data.get("storage", {})

    @property
    def storage_backend(self) -> str:
        return self.storage.get("backend", "local")

    @property
    def local_storage_path(self) -> Path:
        base = self.storage.get("local", {}).get("base_path", "data")
        return _PROJECT_ROOT / base

    @property
    def logging(self) -> dict[str, Any]:
        return self._data.get("logging", {})

    @property
    def ai(self) -> dict[str, Any]:
        return self._data.get("ai", {})

    def get(self, *keys: str, default: Any = None) -> Any:
        """通用键路径访问，例如 config.get('database', 'pool_size')。"""
        node: Any = self._data
        for key in keys:
            if not isinstance(node, dict):
                return default
            node = node.get(key, default)
        return node

    @property
    def project_root(self) -> Path:
        return _PROJECT_ROOT


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    """返回全局单例配置对象。"""
    return AppConfig()
