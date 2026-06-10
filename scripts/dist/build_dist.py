#!/usr/bin/env python3
"""build_dist — 按 dist.manifest.yaml 在目标目录生成 aqh-dist 工作树。

用法 (由 bin/release.sh 编排, 也可独立 dry-run):
    .venv/bin/python scripts/dist/build_dist.py --out /tmp/aqh-dist-tree [--list]

行为: include glob 拷贝 + exclude 过滤 + transform 渲染。
manifest 是一行行可审计的清单 — 本脚本不做任何 AST 拆解。
"""
from __future__ import annotations

import argparse
import fnmatch
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def _load_manifest() -> dict:
    return yaml.safe_load((ROOT / "dist.manifest.yaml").read_text(encoding="utf-8"))


def _iter_include(patterns: list[str], excludes: list[str]) -> list[Path]:
    """解析 include glob → 相对 ROOT 的文件列表 (去重排序)。"""
    files: set[Path] = set()
    for pattern in patterns:
        if pattern.endswith("/**"):
            base = ROOT / pattern[:-3]
            if base.is_dir():
                files.update(p.relative_to(ROOT) for p in base.rglob("*") if p.is_file())
        else:
            for p in ROOT.glob(pattern):
                if p.is_file():
                    files.add(p.relative_to(ROOT))

    def excluded(rel: Path) -> bool:
        s = str(rel)
        return any(fnmatch.fnmatch(s, pat) or fnmatch.fnmatch("/" + s, pat) for pat in excludes)

    return sorted(f for f in files if not excluded(f))


def build(out: Path, *, list_only: bool = False) -> int:
    manifest = _load_manifest()
    files = _iter_include(manifest.get("include", []), manifest.get("exclude", []))
    transforms: dict[str, str] = manifest.get("transform", {}) or {}

    if list_only:
        for f in files:
            print(f)
        for target in transforms:
            print(f"{target}  (transform)")
        print(f"-- {len(files)} files + {len(transforms)} transforms", file=sys.stderr)
        return 0

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    for rel in files:
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dst)

    # transform: 渲染脚本约定 — argv[1] = 输出文件绝对路径; 源文件由脚本自取
    for target, script in transforms.items():
        dst = out / target
        dst.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [sys.executable, str(ROOT / script), str(dst)],
            check=True,
            cwd=str(ROOT),
        )

    print(f"[build_dist] {len(files)} files + {len(transforms)} transforms → {out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, help="dist 工作树输出目录")
    ap.add_argument("--list", action="store_true", help="只列出清单不拷贝")
    args = ap.parse_args()
    if not args.list and not args.out:
        ap.error("--out 必填 (或用 --list)")
    return build(args.out or Path("/dev/null"), list_only=args.list)


if __name__ == "__main__":
    sys.exit(main())
