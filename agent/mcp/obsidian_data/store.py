"""索引读写与 numpy 检索.

布局 (.data/.index/obsidian/):
  vectors.npy      全量 chunk 向量 (N×1024 float32, L2 归一)
  meta.jsonl       每行一 chunk 元数据 (与 vectors 行对齐)
  manifest.json    model_id/dim/build_ts + files 指纹 {relpath: {mtime, size}}
  file_cache/      单文件编码缓存 <sha1(relpath)>.{npy,json} — 增量重建只重编变化文件
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

try:
    from .chunking import Chunk
except ImportError:  # 直跑脚本形态
    from chunking import Chunk

INDEX_DIRNAME = ".index/obsidian"


def index_dir(data_root: Path) -> Path:
    return data_root / INDEX_DIRNAME


def _cache_key(rel_path: str) -> str:
    return hashlib.sha1(rel_path.encode("utf-8")).hexdigest()


class IndexStore:
    def __init__(self, data_root: Path):
        self.dir = index_dir(data_root)
        self.vectors_path = self.dir / "vectors.npy"
        self.meta_path = self.dir / "meta.jsonl"
        self.manifest_path = self.dir / "manifest.json"
        self.cache_dir = self.dir / "file_cache"
        self._vectors: np.ndarray | None = None
        self._meta: list[dict] | None = None

    def exists(self) -> bool:
        return self.vectors_path.exists() and self.meta_path.exists()

    def load(self) -> tuple[np.ndarray, list[dict]]:
        if self._vectors is None:
            self._vectors = np.load(self.vectors_path)
            self._meta = [
                json.loads(line)
                for line in self.meta_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        return self._vectors, self._meta

    def load_manifest(self) -> dict:
        if not self.manifest_path.exists():
            return {}
        return json.loads(self.manifest_path.read_text(encoding="utf-8"))

    def save(self, vectors: np.ndarray, metas: list[dict], fingerprints: dict, model_id: str) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        np.save(self.dir / "vectors.tmp.npy", vectors)
        (self.dir / "vectors.tmp.npy").replace(self.vectors_path)
        with self.meta_path.open("w", encoding="utf-8") as fh:
            for m in metas:
                fh.write(json.dumps(m, ensure_ascii=False) + "\n")
        manifest = {
            "model_id": model_id,
            "dim": int(vectors.shape[1]) if vectors.size else 0,
            "chunks": int(vectors.shape[0]),
            "files": fingerprints,
            "build_ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        self.manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        self._vectors = None
        self._meta = None

    def load_file_cache(self, rel_path: str) -> tuple[np.ndarray, list[dict]] | None:
        key = _cache_key(rel_path)
        npy, js = self.cache_dir / f"{key}.npy", self.cache_dir / f"{key}.json"
        if not npy.exists() or not js.exists():
            return None
        vectors = np.load(npy)
        metas = json.loads(js.read_text(encoding="utf-8"))
        return vectors, metas

    def save_file_cache(self, rel_path: str, vectors: np.ndarray, chunks: list[Chunk]) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        key = _cache_key(rel_path)
        np.save(self.cache_dir / f"{key}.npy", vectors)
        metas = [chunk_meta(c) for c in chunks]
        (self.cache_dir / f"{key}.json").write_text(
            json.dumps(metas, ensure_ascii=False), encoding="utf-8"
        )

    def prune_file_cache(self, live_paths: set[str]) -> int:
        if not self.cache_dir.exists():
            return 0
        live_keys = {_cache_key(p) for p in live_paths}
        removed = 0
        for f in self.cache_dir.iterdir():
            if f.stem not in live_keys:
                f.unlink()
                removed += 1
        return removed


def chunk_meta(c: Chunk) -> dict:
    return asdict(c)


def search(
    query_vec: np.ndarray,
    vectors: np.ndarray,
    metas: list[dict],
    top_k: int = 10,
    start_date: str | None = None,
    end_date: str | None = None,
    path_prefix: str | None = None,
) -> list[dict]:
    if start_date and end_date and start_date > end_date:
        raise ValueError(f"start_date ({start_date}) 晚于 end_date ({end_date})")
    scores = vectors @ query_vec
    order = np.argpartition(-scores, min(len(scores) - 1, max(top_k * 4, 50)))[: max(top_k * 4, 50)]
    order = order[np.argsort(-scores[order])]

    out = []
    for idx in order:
        m = metas[int(idx)]
        if path_prefix and not m["path"].startswith(path_prefix):
            continue
        date = m.get("date")
        if date:
            if start_date and date < start_date:
                continue
            if end_date and date > end_date:
                continue
        # date 为 null 的语料 (纯数据描述等) 恒通过日期过滤
        out.append(
            {
                "path": m["path"],
                "chunk_id": m["chunk_id"],
                "title": m["title"],
                "date": date,
                "source_type": m["source_type"],
                "score": round(float(scores[int(idx)]), 4),
                "snippet": m.get("text", "")[:300],
            }
        )
        if len(out) >= top_k:
            break
    return out
