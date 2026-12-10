#!/usr/bin/env python3
"""aliyun-data-ops 云上全域数据盘点索引工具。

通过 aliyun-access (aqh_bastion.py) 在 quant02 一次性只读扫描：
  1. /lakebase/public/ (DATA_RELEASE.json, matrix, factors, ext_factor, features, strategies, data, raw)
  2. /lakebase/panyue/private/ (matrix, pools, features)
生成本地缓存索引：
  - .platform/lakebase_catalog.json
  - .platform/lakebase_catalog.md

用法：
  .venv/bin/python3 agent/skills/aliyun/aliyun-data-ops/scripts/inventory_cloud.py refresh
  .venv/bin/python3 agent/skills/aliyun/aliyun-data-ops/scripts/inventory_cloud.py search close totalmv minData
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]
BASTION_SCRIPT = ROOT / "agent/skills/aliyun/aliyun-access/scripts/aqh_bastion.py"
CATALOG_JSON = ROOT / ".platform/lakebase_catalog.json"
CATALOG_MD = ROOT / ".platform/lakebase_catalog.md"

_REMOTE_PROBE_PY = r"""
import json, os, re
from datetime import datetime
from pathlib import Path

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$|^\d{8}$|^\d{4}$")

def scan_std_dir(base: Path):
    items = []
    if not base.is_dir():
        return items
    seen = set()
    for p in sorted(base.iterdir()):
        if p.name.startswith((".", "_")) or p.name in {"CATALOG.md", "README.md", "AGENTS.md", "CLAUDE.md"}:
            continue
        if p.is_dir():
            name = p.name
            if name in seen:
                continue
            seen.add(name)
            pqs = sorted(f.stem for f in p.glob("*.parquet") if not f.name.startswith(("_", ".")))
            wm = pqs[-1] if pqs else ""
            items.append({
                "name": name,
                "layout": "dir",
                "files": len(pqs),
                "watermark": wm,
                "has_md": (base / f"{name}.md").is_file() or (p / "README.md").is_file() or (p / "meta.json").is_file(),
            })
        elif p.suffix == ".parquet":
            name = p.stem
            if name in seen:
                continue
            seen.add(name)
            items.append({
                "name": name,
                "layout": "single_file",
                "bytes": p.stat().st_size,
                "has_md": (base / f"{name}.md").is_file(),
            })
    return items

def scan_public_data(base: Path):
    out = []
    if not base.is_dir():
        return out
    for p in sorted(base.iterdir()):
        if p.name.startswith("."):
            continue
        if p.is_dir():
            subs = sorted(c.name for c in p.iterdir() if not c.name.startswith("."))
            dated = [s for s in subs if DATE_RE.match(s)]
            out.append({
                "name": p.name,
                "path": str(p),
                "entries": len(subs),
                "date_min": dated[0] if dated else "",
                "date_max": dated[-1] if dated else "",
                "sample": subs[:3],
            })
        else:
            out.append({"name": p.name, "path": str(p), "bytes": p.stat().st_size})
    return out

def scan_public_raw(base: Path):
    out = []
    if not base.is_dir():
        return out
    for src in sorted(base.iterdir()):
        if not src.is_dir() or src.name.startswith("."):
            continue
        datasets = sorted(d.name for d in src.iterdir() if not d.name.startswith("."))
        out.append({"source": src.name, "datasets": datasets})
    return out

def scan_ext_factor(base: Path):
    out = []
    if not base.is_dir():
        return out
    for p in sorted(base.iterdir()):
        if p.name.startswith("."):
            continue
        children = sorted(c.name for c in p.iterdir() if not c.name.startswith("."))[:10] if p.is_dir() else []
        out.append({"name": p.name, "path": str(p), "sample_children": children})
    return out

pub = Path("/lakebase/public")
priv = Path("/lakebase/panyue/private")
rel_json = {}
rel_file = pub / "DATA_RELEASE.json"
if rel_file.is_file():
    try:
        rel_json = json.loads(rel_file.read_text(encoding="utf-8"))
    except Exception:
        rel_json = {}

payload = {
    "scanned_at": datetime.now().isoformat(timespec="seconds"),
    "host": os.uname().nodename,
    "public": {
        "release": rel_json.get("release", ""),
        "target_date": rel_json.get("target_date", ""),
        "mode": rel_json.get("mode", ""),
        "factor_codes": rel_json.get("factor_codes", []),
        "matrix": scan_std_dir(pub / "matrix"),
        "ext_factor": scan_ext_factor(pub / "ext_factor"),
        "features": scan_std_dir(pub / "features"),
        "strategies": scan_std_dir(pub / "strategies"),
        "data": scan_public_data(pub / "data"),
        "raw": scan_public_raw(pub / "raw"),
    },
    "private": {
        "matrix": scan_std_dir(priv / "matrix"),
        "pools": scan_std_dir(priv / "pools"),
        "features": scan_std_dir(priv / "features"),
    },
}
print("__CATALOG_JSON_START__")
print(json.dumps(payload, ensure_ascii=False))
print("__CATALOG_JSON_END__")
"""


def _render_markdown(cat: dict[str, Any]) -> str:
    pub = cat.get("public") or {}
    priv = cat.get("private") or {}
    lines = [
        "# Lakebase 云上全域数据盘点缓存",
        "",
        f"> 扫描时间：`{cat.get('scanned_at', '')}` · 主机：`{cat.get('host', '')}`",
        f"> 公共快照：`{pub.get('release', '')}`（`target_date={pub.get('target_date', '')}`，`mode={pub.get('mode', '')}`）",
        "",
        "## 1. `/lakebase/public/` 公共只读区（优先消费）",
        "",
        f"- **公共 Matrix（{len(pub.get('matrix') or [])}）**："
        + (", ".join(f"`{x['name']}`" for x in (pub.get("matrix") or [])) or "（空）"),
        f"- **公共标准因子（{len(pub.get('factor_codes') or [])}）**："
        + (", ".join(f"`{x}`" for x in (pub.get("factor_codes") or [])) or "（空）"),
        f"- **外部因子视图 `ext_factor/`（{len(pub.get('ext_factor') or [])}）**："
        + (", ".join(f"`{x['name']}`" for x in (pub.get("ext_factor") or [])) or "（空）"),
        f"- **公共 Features / Strategies**：`features={len(pub.get('features') or [])}`，`strategies={len(pub.get('strategies') or [])}`",
        "",
        "### 公共原始文件区 `/lakebase/public/data/`",
        "",
        "| 目录 / 文件 | 条目数 | 最早日期 | 最新日期 |",
        "|---|---:|---|---|",
    ]
    for item in pub.get("data") or []:
        lines.append(
            f"| `{item.get('name')}` | {item.get('entries', item.get('bytes', '-'))} | "
            f"{item.get('date_min', '-')} | {item.get('date_max', '-')} |"
        )
    lines.extend([
        "",
        "## 2. `/lakebase/panyue/private/` 个人标准数据区",
        "",
        f"- **Private Matrix**：**{len(priv.get('matrix') or [])}** 套",
        f"- **Private Pools**：**{len(priv.get('pools') or [])}** 套 → "
        + (", ".join(f"`{x['name']}`" for x in (priv.get("pools") or [])) or "（空）"),
        f"- **Private Features**：**{len(priv.get('features') or [])}** 套 → "
        + (", ".join(f"`{x['name']}`" for x in (priv.get("features") or [])) or "（空）"),
        "",
        "### Private Matrix 清单（按名称）",
        "",
        "| Matrix 名称 | 形态 | 文件数 | 最新水位 | 有 `.md` |",
        "|---|---|---:|---|---|",
    ])
    for m in priv.get("matrix") or []:
        lines.append(
            f"| `{m['name']}` | {m.get('layout', '')} | {m.get('files', 1)} | "
            f"{m.get('watermark', '') or '-'} | {'✅' if m.get('has_md') else '❌'} |"
        )
    lines.append("")
    return "\n".join(lines)


def refresh_catalog(*, local_lakebase: bool = False) -> dict[str, Any]:
    if local_lakebase and Path("/lakebase/public").is_dir():
        proc = subprocess.run([sys.executable, "-c", _REMOTE_PROBE_PY], capture_output=True, text=True, check=True)
        out = proc.stdout
    else:
        b64 = base64.b64encode(_REMOTE_PROBE_PY.encode("utf-8")).decode("ascii")
        remote_cmd = f"python3 -c 'import base64; exec(base64.b64decode(\"{b64}\").decode())'"
        proc = subprocess.run(
            [sys.executable, str(BASTION_SCRIPT), "run", remote_cmd],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        out = proc.stdout

    m = re.search(r"__CATALOG_JSON_START__\s*(.*?)\s*__CATALOG_JSON_END__", out, flags=re.S)
    if not m:
        raise RuntimeError(f"未能解析云上盘点输出:\n{out[:1000]}")
    cat = json.loads(m.group(1))
    CATALOG_JSON.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_JSON.write_text(json.dumps(cat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    CATALOG_MD.write_text(_render_markdown(cat), encoding="utf-8")
    return cat


def search_catalog(keywords: list[str], *, catalog: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    if catalog is None:
        if not CATALOG_JSON.is_file():
            raise SystemExit(f"缓存索引不存在: {CATALOG_JSON}，请先运行 `inventory_cloud.py refresh`")
        catalog = json.loads(CATALOG_JSON.read_text(encoding="utf-8"))

    pub = catalog.get("public") or {}
    priv = catalog.get("private") or {}
    layers: list[tuple[str, list[dict[str, Any]]]] = [
        ("1.public.matrix", [{"name": x["name"], "meta": f"release={pub.get('release')}"} for x in pub.get("matrix") or []]),
        ("1.public.factors", [{"name": x, "meta": f"release={pub.get('release')}"} for x in pub.get("factor_codes") or []]),
        ("1.public.ext_factor", [{"name": x["name"], "meta": ",".join(x.get("sample_children") or [])} for x in pub.get("ext_factor") or []]),
        ("2.private.matrix", [{"name": x["name"], "meta": f"wm={x.get('watermark') or '-'},md={x.get('has_md')}"} for x in priv.get("matrix") or []]),
        ("2.private.pools", [{"name": x["name"], "meta": f"md={x.get('has_md')}"} for x in priv.get("pools") or []]),
        ("2.private.features", [{"name": x["name"], "meta": f"files={x.get('files', 1)},md={x.get('has_md')}"} for x in priv.get("features") or []]),
        ("3.public.data", [{"name": x["name"], "meta": f"{x.get('date_min', '')}..{x.get('date_max', '')}"} for x in pub.get("data") or []]),
        ("3.public.raw", [{"name": f"{x['source']}/{ds}", "meta": "raw"} for x in pub.get("raw") or [] for ds in x.get("datasets") or []]),
    ]

    results = []
    for kw in keywords:
        needle = kw.lower()
        hits = []
        for layer, entries in layers:
            for e in entries:
                if needle in e["name"].lower() or needle in e["meta"].lower():
                    hits.append({"layer": layer, "name": e["name"], "meta": e["meta"]})
        status = "HIT" if any(h["layer"].startswith(("1.", "2.")) for h in hits) else ("PARTIAL_RAW" if hits else "MISS")
        results.append({"query": kw, "status": status, "hits": hits[:12], "total_hits": len(hits)})
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="aliyun-data-ops 云上全域数据盘点索引工具")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_ref = sub.add_parser("refresh", help="连接 quant02 刷新本地缓存索引 (.platform/lakebase_catalog.{json,md})")
    p_ref.add_argument("--local", action="store_true", help="在云上 ECS 直接本地扫描 /lakebase")
    p_s = sub.add_parser("search", help="按优先级检索本地缓存索引并输出 HIT/PARTIAL/MISS")
    p_s.add_argument("keywords", nargs="+", help="检索关键词（可多个）")
    p_s.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    if args.cmd == "refresh":
        cat = refresh_catalog(local_lakebase=args.local)
        pub = cat["public"]
        priv = cat["private"]
        print(
            f"[OK] 云上索引已刷新 ({cat['scanned_at']} @ {cat['host']}): "
            f"public(matrix={len(pub['matrix'])}, factors={len(pub['factor_codes'])}, ext={len(pub['ext_factor'])}, data={len(pub['data'])}) | "
            f"private(matrix={len(priv['matrix'])}, pools={len(priv['pools'])}, features={len(priv['features'])})"
        )
        print(f"  JSON: {CATALOG_JSON}")
        print(f"  MD  : {CATALOG_MD}")
        return 0

    rows = search_catalog(args.keywords)
    if args.as_json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    print("| 需求关键词 | 状态 | 最高优先级命中 | 命中数 |")
    print("|---|---|---|---:|")
    for r in rows:
        top = f"`{r['hits'][0]['layer']}`: `{r['hits'][0]['name']}` ({r['hits'][0]['meta']})" if r["hits"] else "—（建议查 PolarDB 字典或 aliyun-data-build）"
        print(f"| `{r['query']}` | **{r['status']}** | {top} | {r['total_hits']} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
