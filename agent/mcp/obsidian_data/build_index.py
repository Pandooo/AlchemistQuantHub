#!/usr/bin/env python3
"""构建 .data Obsidian vault 语义索引.

用法:
  .venv/bin/python3 agent/mcp/obsidian_data/build_index.py [--full] [--download]

- 默认增量: 按 manifest 指纹 (mtime+size) 只重编变化文件, 索引整体重写
- --full: 忽略缓存全量重编
- --download: 只预下载 embedding 模型 (HF 缓存) 后退出
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_ROOT = SCRIPT_DIR.parents[2] / ".data"

try:
    from .chunking import chunk_markdown, should_index
    from .embedder import MODEL_ID, encode_docs, load_model
    from .store import IndexStore, chunk_meta
except ImportError:  # 直跑脚本形态
    sys.path.insert(0, str(SCRIPT_DIR))
    from chunking import chunk_markdown, should_index
    from embedder import MODEL_ID, encode_docs, load_model
    from store import IndexStore, chunk_meta


def fingerprint(path: Path) -> dict:
    st = path.stat()
    return {"mtime": st.st_mtime, "size": st.st_size}


_PRUNE_DIRS = {".obsidian", ".index", ".git", "__pycache__", "node_modules", "site-packages"}


def load_gangtise_date_hints(data_root: Path) -> dict[str, str]:
    """literature/catalog/gangtise/*.parquet → {report_id: YYYY-MM-DD} (report 发布日)."""
    hints: dict[str, str] = {}
    for pq in sorted((data_root / "literature/catalog/gangtise").glob("*.parquet")):
        try:
            import pandas as pd

            df = pd.read_parquet(pq, columns=["report_id", "publish_date"])
        except Exception:  # noqa: BLE001 — catalog 缺失/损坏不阻断构建
            continue
        for rid, pub in zip(df["report_id"], df["publish_date"], strict=True):
            s = str(pub)
            if len(s) == 8 and s.isdigit():
                hints[str(rid)] = f"{s[:4]}-{s[4:6]}-{s[6:]}"
    return hints


def iter_md_files(data_root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(data_root, topdown=True):
        dirnames[:] = [
            d for d in dirnames
            if d not in _PRUNE_DIRS and not d.endswith(".dist-info")
        ]
        for fn in filenames:
            if not fn.endswith(".md"):
                continue
            p = Path(dirpath) / fn
            if should_index(str(p.relative_to(data_root))):
                yield p


def build(data_root: Path, full: bool = False, log=print) -> dict:
    store = IndexStore(data_root)
    old_fingerprints = {} if full else store.load_manifest().get("files", {})
    date_hints = load_gangtise_date_hints(data_root)

    md_files = sorted(iter_md_files(data_root))
    live_paths = {str(p.relative_to(data_root)) for p in md_files}

    all_vectors: list[np.ndarray] = []
    all_metas: list[dict] = []
    new_fingerprints: dict[str, dict] = {}
    n_reused = n_encoded = 0

    todo: list[tuple[str, Path, dict]] = []
    for p in md_files:
        rel = str(p.relative_to(data_root))
        fp = fingerprint(p)
        new_fingerprints[rel] = fp
        cached = None
        if not full and old_fingerprints.get(rel) == fp:
            cached = store.load_file_cache(rel)
        if cached is not None:
            vectors, metas = cached
            all_vectors.append(vectors)
            all_metas.extend(metas)
            n_reused += 1
        else:
            todo.append((rel, p, fp))

    for i in range(0, len(todo), 64):
        batch = todo[i : i + 64]
        batch_chunks = []
        for rel, p, _fp in batch:
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError as e:
                log(f"  ⚠ 读取失败 {rel}: {e}")
                continue
            chunks = chunk_markdown(rel, text, date_hints)
            batch_chunks.append((rel, chunks))
        texts = [c.text for _rel, chunks in batch_chunks for c in chunks]
        if not texts:
            continue
        vecs = encode_docs(texts)
        offset = 0
        for rel, chunks in batch_chunks:
            n = len(chunks)
            file_vecs = vecs[offset : offset + n]
            offset += n
            store.save_file_cache(rel, file_vecs, chunks)
            all_vectors.append(file_vecs)
            all_metas.extend(chunk_meta(c) for c in chunks)
            n_encoded += 1
        log(f"  编码 {min(i + 64, len(todo))}/{len(todo)} 文件")

    pruned = store.prune_file_cache(live_paths)
    if all_vectors:
        vectors = np.vstack(all_vectors).astype(np.float32)
    else:
        vectors = np.zeros((0, 1024), dtype=np.float32)
    store.save(vectors, all_metas, new_fingerprints, MODEL_ID)
    summary = {
        "files": len(md_files),
        "encoded": n_encoded,
        "reused": n_reused,
        "pruned_cache": pruned,
        "chunks": int(vectors.shape[0]),
    }
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="忽略缓存全量重编")
    ap.add_argument("--download", action="store_true", help="只预下载模型后退出")
    ap.add_argument("--data-root", default=str(DATA_ROOT))
    args = ap.parse_args()

    data_root = Path(args.data_root).resolve()
    if args.download:
        load_model()
        print(f"模型已就绪: {MODEL_ID}")
        return

    t0 = time.time()
    summary = build(data_root, full=args.full)
    summary["elapsed_s"] = round(time.time() - t0, 1)
    print(f"索引完成: {summary} → {IndexStore(data_root).dir}")


if __name__ == "__main__":
    main()
