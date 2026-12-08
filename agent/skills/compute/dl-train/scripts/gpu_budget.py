#!/usr/bin/env python3
"""Estimate GPU memory budget for a resident feature/label training pack.

Reads only the .npy headers (instant, zero data load) and calculates whether
the dataset fits on a single GPU or requires multi-GPU time-sharding.

Usage:
    python gpu_budget.py <pack_dir/meta.json>
        [--features feat.npy] [--labels labels.npy]
        [--gpu-mib 73415] [--headroom-gib 10.0] [--usable 0.9]
"""
import argparse
import json
import math
import re
import struct
import sys
from pathlib import Path


def npy_header(path: Path) -> tuple[tuple[int, ...], int]:
    with path.open("rb") as f:
        magic = f.read(6)
        if magic != b"\x93NUMPY":
            raise SystemExit(f"不是有效的 .npy 文件: {path}")
        major = f.read(1)[0]
        header_len = struct.unpack("<H" if major == 1 else "<I", f.read(2 if major == 1 else 4))[0]
        header = f.read(header_len).decode("latin1")
    shape_match = re.search(r"'shape'\s*:\s*\(([^)]*)\)", header)
    if not shape_match:
        raise SystemExit(f"无法解析 .npy shape: {path}")
    shape = tuple(int(x) for x in shape_match.group(1).replace("L", "").split(",") if x.strip())
    descr_match = re.search(r"'descr'\s*:\s*'([<>|=]?[a-zA-Z])(\d+)'", header)
    itemsize = int(descr_match.group(2)) if descr_match else 4
    return shape, itemsize


def gib(n_bytes: float) -> float:
    return n_bytes / (1024 ** 3)


def main() -> int:
    ap = argparse.ArgumentParser(description="离线训练包 GPU 显存与分片预算估算工具")
    ap.add_argument("meta", type=Path, help="离线数据包目录中的 meta.json 路径")
    ap.add_argument("--features", default=None, help="特征数组文件名（默认自动探测 feat.npy / feat_raw.npy / feat_bars.npy）")
    ap.add_argument("--labels", default="labels.npy", help="标签数组文件名（不存在时按 meta.n_labels 或 0 估算）")
    ap.add_argument("--gpu-mib", type=int, default=73415, help="单卡物理显存 MiB（例如 RTX PRO 5000 72G 约 73415）")
    ap.add_argument("--headroom-gib", type=float, default=10.0, help="主卡预留给模型参数、反向传播激活、优化器与分配器碎片的显存 GiB")
    ap.add_argument("--usable", type=float, default=0.9, help="扣除余量后允许用于静态数据常驻的比例")
    args = ap.parse_args()

    pack_dir = args.meta.parent
    meta = json.loads(args.meta.read_text(encoding="utf-8"))

    feat_name = args.features
    if feat_name is None:
        for candidate in ("feat.npy", "feat_raw.npy", "feat_bars.npy"):
            if (pack_dir / candidate).is_file():
                feat_name = candidate
                break
        if feat_name is None:
            raise SystemExit(f"未在 {pack_dir} 找到默认特征文件，请通过 --features 显式指定")

    feat_path = pack_dir / feat_name
    feat_shape, feat_item = npy_header(feat_path)
    feat_bytes = math.prod(feat_shape) * feat_item

    label_path = pack_dir / args.labels
    if label_path.is_file():
        lab_shape, lab_item = npy_header(label_path)
        lab_bytes = math.prod(lab_shape) * lab_item
    else:
        n_labels = int(meta.get("n_labels", len(meta.get("label_horizons", []))))
        lab_shape = (*feat_shape[:2], n_labels) if len(feat_shape) >= 2 and n_labels > 0 else ()
        lab_bytes = math.prod(lab_shape) * 4 if lab_shape else 0

    total_bytes = feat_bytes + lab_bytes
    single_budget = (args.gpu_mib / 1024.0 - args.headroom_gib) * args.usable
    if single_budget <= 0:
        raise SystemExit("单卡可用预算 <= 0，请检查 --gpu-mib 与 --headroom-gib 参数")

    print(f"数据包: {pack_dir}")
    print(f"特征数组 ({feat_name}): shape={feat_shape}, 每元素 {feat_item} 字节 -> {gib(feat_bytes):.2f} GiB")
    if lab_bytes:
        print(f"标签数组 ({args.labels}): shape={lab_shape} -> {gib(lab_bytes):.2f} GiB")
    print(f"常驻合计: {gib(total_bytes):.2f} GiB")
    print(f"单卡静态预算: {single_budget:.2f} GiB (物理 {args.gpu_mib / 1024:.1f} GiB - 预留 {args.headroom_gib} GiB, 上限比例 {args.usable:.0%})")

    shards = max(1, math.ceil(gib(total_bytes) / single_budget))
    if shards == 1:
        print(f"结论: 单卡可常驻，静态余量 {single_budget - gib(total_bytes):.2f} GiB")
    else:
        per_shard = gib(total_bytes) / shards
        print(f"结论: 单卡放不下，若采用多卡时间分片显存池至少需要 {shards} 张卡（每卡常驻约 {per_shard:.2f} GiB）")
        print("建议: 截面联合模型可走多卡时间分片（须整卡独占申报）；若节点主机内存充足，亦可对照测试锁页内存+异步预取以节省卡数")
    return 0


if __name__ == "__main__":
    sys.exit(main())
