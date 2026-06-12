import json
import uuid
from pathlib import Path
from typing import Any

from quant_core.runtime.paths import data_root

PROJECT_ROOT = Path(__file__).resolve().parents[3]
WEB_CACHE_BASE = data_root() / "web_cache"


def cache(path: str) -> Path:
    return WEB_CACHE_BASE / path


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def new_id() -> str:
    return str(uuid.uuid4())


def list_ids(subdir: str) -> list[str]:
    base = cache(subdir)
    if not base.exists():
        return []
    return [d.name for d in base.iterdir() if d.is_dir()]
