#!/usr/bin/env python3
"""Estimate GPU memory for a resident training pack and how many cards a feature cube needs.

Usage: python gpu_budget.py <pack/meta.json> [--gpu-mib 73415] [--headroom-gib 10] [--features feat_raw.npy]
Reads only the header of the .npy file, not the data. float32 assumed (the project standard; no precision reduction).
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path


def npy_header(path: Path) -> tuple[tuple[int, ...], int]:
    import struct
    with path.open("rb") as f:
        magic = f.read(6)
        if magic != b"\x93NUMPY":
            raise SystemExit(f"not a .npy file: {path}")
        major = f.read(1)[0]
        size = struct.unpack("<H" if major == 1 else "<I", f.read(2 if major == 1 else 4))[0]
        header = f.read(size).decode("latin1")
    shape = tuple(int(x) for x in re.search(r"\(([^)]*)\)", header).group(1).replace("L", "").split(",") if x.strip())
    dtype = re.search(r"'<f(\d+)|'<f(\d+)", header)
    itemsize = int(dtype.group(1) or dtype.group(2))
    return shape, itemsize


def gib(n: float) -> float:
    return n / 1024 ** 3


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("meta", type=Path)
    ap.add_argument("--features", default="feat_raw.npy")
    ap.add_argument("--gpu-mib", type=int, default=73415)
    ap.add_argument("--headroom-gib", type=float, default=10.0, help="model, activations, optimizer state and allocator slack on the main card")
    ap.add_argument("--usable", type=float, default=0.9, help="share of a card the resident data may take")
    a = ap.parse_args()
    meta = json.loads(a.meta.read_text(encoding="utf-8"))
    pack = a.meta.parent
    shape, itemsize = npy_header(pack / a.features)
    days, stocks, n_feat = shape
    labels = [days, stocks, meta.get("n_labels", 20)]
    cube = math.prod(shape) * itemsize
    lab = math.prod(labels) * itemsize
    total = cube + lab
    budget = (a.gpu_mib / 1024 - a.headroom_gib) * a.usable
    print(f"pack {meta.get('round', pack.parent.parent.name)}: {days} 日 x {stocks} 只 x {n_feat} 特征, 每项 {itemsize} 字节")
    print(f"特征立方体 {gib(cube):.2f} GiB; 标签 {gib(lab):.2f} GiB; 常驻合计 {gib(total):.2f} GiB")
    print(f"单卡预算 {budget:.2f} GiB (显存 {a.gpu_mib / 1024:.1f} GiB - 余量 {a.headroom_gib} GiB, 可占 {a.usable:.0%})")
    shards = max(1, math.ceil(gib(total) / budget))
    if shards == 1:
        print(f"结论: 单卡放得下, 余 {budget - gib(total):.2f} GiB")
    else:
        print(f"结论: 单卡放不下, 按时间行分片至少 {shards} 张卡 (每片约 {gib(total) / shards:.2f} GiB 常驻)")
    print("说明: 分钟线特征按不重叠时间行常驻到多张卡、只把当前窗口搬到主卡; 不降低精度、样本或回看窗口")
    return 0


if __name__ == "__main__":
    sys.exit(main())
