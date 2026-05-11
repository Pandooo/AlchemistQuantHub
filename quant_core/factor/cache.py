"""ReplayCache — 因子值 / 计算结果缓存

key = sha256(factor_path + factor_source + pool + start_date + end_date + horizon + data_source)
落 .data/cache/_replay/<key>.parquet + <key>.json (meta)

P3: 任何 cache 写盘必须用 parquet, 不再用 pickle。
接口保持兼容: FactorValueCache / FactorValueCacheEntry 别名仍可用。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.runtime.cache_dir import replay_cache_dir


def _normalize_data_source_spec(spec: str | Path | dict | None) -> dict[str, Any]:
    if isinstance(spec, (str, Path)):
        return {"config_mode": "local", "data_root": str(spec)}
    payload = dict(spec or {})
    config_mode_raw = payload.get("config_mode") or (
        "local" if payload.get("data_root") else "remote" if payload.get("host") else "local"
    )
    config_mode = str(config_mode_raw).strip()
    return {
        "config_mode": config_mode if config_mode in {"local", "remote"} else "local",
        "data_root": str(payload.get("data_root", "") or "").strip(),
        "host": str(payload.get("host", "") or "").strip(),
        "port": int(payload.get("port") or 0),
        "username": str(payload.get("username", "") or "").strip(),
        "remote_root": str(payload.get("remote_root", "") or "").strip(),
    }


def _normalize_frame(frame: pd.DataFrame) -> pd.DataFrame:
    normalized = frame.copy()
    normalized.index = pd.Index([str(value) for value in normalized.index], name="date")
    normalized.columns = pd.Index([str(value) for value in normalized.columns], name="symbol")
    return normalized.sort_index().sort_index(axis=1)


@dataclass(frozen=True)
class ReplayCacheEntry:
    key: str
    path: Path
    meta_path: Path


class ReplayCache:
    """因子值 / 计算结果缓存 — 默认 root = .data/cache/_replay/，落 parquet。"""

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root).resolve() if root else replay_cache_dir().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve_entry(
        self,
        *,
        factor_path: str,
        factor_source: str,
        pool: str,
        start_date: str,
        end_date: str,
        horizon: int,
        data_source: str | dict | None = None,
    ) -> ReplayCacheEntry:
        payload = {
            "factor_path": str(factor_path),
            "factor_source_sha256": hashlib.sha256(factor_source.encode("utf-8")).hexdigest(),
            "pool": str(pool),
            "start_date": str(start_date),
            "end_date": str(end_date),
            "horizon": int(horizon),
            "data_source": _normalize_data_source_spec(data_source),
        }
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        key = hashlib.sha256(encoded).hexdigest()
        return ReplayCacheEntry(
            key=key,
            path=self.root / f"{key}.parquet",
            meta_path=self.root / f"{key}.json",
        )

    def load(
        self,
        entry: ReplayCacheEntry,
        *,
        expected_dates: tuple[str, ...] | None = None,
        expected_symbols: tuple[str, ...] | None = None,
    ) -> pd.DataFrame | None:
        if not entry.path.exists():
            return None
        frame = _normalize_frame(pd.read_parquet(entry.path))
        if expected_dates is not None:
            if tuple(str(value) for value in frame.index) != tuple(expected_dates):
                return None
        if expected_symbols is not None:
            if tuple(str(value) for value in frame.columns) != tuple(expected_symbols):
                return None
        return frame

    def save(
        self,
        entry: ReplayCacheEntry,
        frame: pd.DataFrame,
        *,
        factor_path: str,
        pool: str,
        start_date: str,
        end_date: str,
        horizon: int,
    ) -> None:
        normalized = _normalize_frame(frame)
        normalized.to_parquet(entry.path)
        entry.meta_path.write_text(
            json.dumps(
                {
                    "factor_path": str(factor_path),
                    "pool": str(pool),
                    "start_date": str(start_date),
                    "end_date": str(end_date),
                    "horizon": int(horizon),
                    "rows": int(normalized.shape[0]),
                    "columns": int(normalized.shape[1]),
                    "saved_at": datetime.now().isoformat(timespec="seconds"),
                    "format": "parquet",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )


FactorValueCache = ReplayCache
FactorValueCacheEntry = ReplayCacheEntry
