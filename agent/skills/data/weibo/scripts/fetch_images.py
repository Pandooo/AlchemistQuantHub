#!/usr/bin/env python3
"""微博帖子图片落地: posts.jsonl 中的图片 URL → .data/static/weibo/<uid>/<pid>.<ext>.

用法 (项目根目录):
    .venv/bin/python3 agent/skills/data/weibo/scripts/fetch_images.py \
        --dataset-dir .data/weibo_cache/波浪理论学习 --uid 1644724561

- 范围: 本人帖 pics + 转发原帖 rt.pics (role=own|rt); 视频卡片 (无 pid) 跳过
- 图片 CDN (sinaimg) 不需要 Cookie, 只带 weibo Referer; 失败回退 large(960 宽)
- 幂等可续跑: 目标文件已存在且非空即跳过下载 (仍记 sha256)
- 写入: 同目录 .tmp → os.replace 原子替换, 中断不留半截文件
- 清单: <dataset-dir>/images.jsonl, 每行一个 (post_id, pid), 含相对 static 根的路径
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
CT_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp"}

_local = threading.local()


def _session() -> requests.Session:
    s = getattr(_local, "s", None)
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": UA, "Referer": "https://weibo.com/", "Accept": "image/*,*/*"})
        _local.s = s
    return s


def collect(posts_path: Path) -> list[dict]:
    """(post_id, pid) 级清单; 同一 pid 只下一次文件."""
    rows = []
    for line in posts_path.open(encoding="utf-8"):
        d = json.loads(line)
        for role, src in (("own", d), ("rt", d.get("rt") or {})):
            for i, p in enumerate(src.get("pics") or []):
                if not p.get("pid"):
                    continue
                rows.append({
                    "post_id": d["id"], "mblogid": d.get("mblogid"), "created_at": d.get("created_at"),
                    "role": role, "rt_post_id": src.get("id") if role == "rt" else None,
                    "idx": i, "pid": p["pid"], "pic_type": p.get("type"),
                    "url": p.get("largest") or p.get("large"), "url_fallback": p.get("large"),
                    "w": p.get("w"), "h": p.get("h"),
                })
    return rows


def _ext_from(url: str, ctype: str | None) -> str:
    if ctype and ctype.split(";")[0].strip() in CT_EXT:
        return CT_EXT[ctype.split(";")[0].strip()]
    tail = url.rsplit("/", 1)[-1].lower()
    for e in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
        if tail.endswith(e):
            return ".jpg" if e == ".jpeg" else e
    return ".jpg"


def _find_existing(out_dir: Path, pid: str) -> Path | None:
    for e in (".jpg", ".png", ".gif", ".webp"):
        f = out_dir / f"{pid}{e}"
        if f.exists() and f.stat().st_size > 0:
            return f
    return None


def fetch_one(item: dict, out_dir: Path, jitter: tuple[float, float]) -> dict:
    pid = item["pid"]
    hit = _find_existing(out_dir, pid)
    if hit is not None:
        data = hit.read_bytes()
        return {"pid": pid, "file": hit.name, "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(), "status": "exists", "error": None}
    last_err = None
    # sinaimg 的 wx1..wx4 是同内容 CDN 镜像; 单节点偶发 SSL EOF 时轮换节点
    cands = []
    for u in (item["url"], item["url_fallback"]):
        if not u:
            continue
        cands.append(u)
        m = re.match(r"https://wx(\d)\.sinaimg\.cn/(.*)", u)
        if m:
            cands += [f"https://wx{h}.sinaimg.cn/{m.group(2)}" for h in "1234" if h != m.group(1)]
    for url in cands:
        for attempt in range(3):
            time.sleep(random.uniform(*jitter))
            try:
                r = _session().get(url, timeout=30)
            except requests.RequestException as e:  # noqa: PERF203
                last_err = f"{type(e).__name__}: {e}"
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 200 and r.content and r.headers.get("Content-Type", "").startswith("image"):
                ext = _ext_from(url, r.headers.get("Content-Type"))
                dst = out_dir / f"{pid}{ext}"
                tmp = out_dir / f".{pid}{ext}.tmp"
                tmp.write_bytes(r.content)
                os.replace(tmp, dst)
                return {"pid": pid, "file": dst.name, "bytes": len(r.content),
                        "sha256": hashlib.sha256(r.content).hexdigest(),
                        "status": "done" if url == item["url"] else "done_fallback", "error": None,
                        "url_used": url}
            last_err = f"HTTP {r.status_code} ct={r.headers.get('Content-Type')}"
            if r.status_code in (403, 404):
                break
            time.sleep(2 ** attempt)
        if last_err and last_err.startswith("SSLError"):
            continue  # 换下一个镜像节点
    return {"pid": pid, "file": None, "bytes": 0, "sha256": None, "status": "failed", "error": last_err}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset-dir", required=True, type=Path)
    ap.add_argument("--uid", required=True)
    ap.add_argument("--static-root", default=Path(".data/static"), type=Path)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 个 pid (试跑)")
    args = ap.parse_args()

    if not args.static_root.exists():
        sys.exit(f"static 根不可用 ({args.static_root}); NAS 未挂载? 先跑 ugreen_nas.py connect")
    out_dir = args.static_root / "weibo" / args.uid
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = collect(args.dataset_dir / "posts.jsonl")
    uniq: dict[str, dict] = {}
    for r in rows:
        uniq.setdefault(r["pid"], r)
    todo = list(uniq.values())[: args.limit or None]
    print(f"清单 {len(rows)} 行 / 去重 pid {len(uniq)} / 本次处理 {len(todo)} → {out_dir}", flush=True)

    res: dict[str, dict] = {}
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(fetch_one, it, out_dir, (0.1, 0.4)): it["pid"] for it in todo}
        for n, f in enumerate(as_completed(futs), 1):
            r = f.result()
            res[r["pid"]] = r
            if n % 100 == 0 or n == len(todo):
                st = {}
                for v in res.values():
                    st[v["status"]] = st.get(v["status"], 0) + 1
                mb = sum(v["bytes"] for v in res.values()) / 1e6
                print(f"[{n}/{len(todo)}] {st} {mb:.0f}MB {time.time() - t0:.0f}s", flush=True)

    rel_base = f"weibo/{args.uid}"
    manifest = args.dataset_dir / "images.jsonl"
    tmp = manifest.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for r in rows:
            x = res.get(r["pid"])
            if x is None:  # --limit 试跑未覆盖
                continue
            out = {**r, "status": x["status"], "rel_path": f"{rel_base}/{x['file']}" if x["file"] else None,
                   "bytes": x["bytes"], "sha256": x["sha256"], "error": x["error"]}
            fh.write(json.dumps(out, ensure_ascii=False) + "\n")
    os.replace(tmp, manifest)
    failed = [v for v in res.values() if v["status"] == "failed"]
    print(f"完成: 清单 {manifest} ; 失败 {len(failed)}", flush=True)
    for v in failed[:20]:
        print("  FAIL", v["pid"], v["error"])


if __name__ == "__main__":
    main()
