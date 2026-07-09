#!/usr/bin/env python3
"""matrix 存储迁移: 单文件 <name>.parquet → 目录式 <name>/<YYYY-MM-DD>.parquet。

2026-07 存储改造 (plan: matrix 目录式单日存储)。单 matrix 原子流程:
  1. 读旧单文件 → store.write_full (内部 __building__ 原子替换, 按 ann_date
     切日文件 + 落 _consolidated 读缓存)
  2. store.read_all 读回 ↔ 原 df 位级校验 (assert_frame_equal check_exact)
  3. 校验通过 → 删旧单文件; 失败 → 删目录, 旧文件原样保留, 记入失败清单

断点续传三态 (无状态文件):
  - 有目录无单文件 → done, skip
  - 两者并存 (删除前中断) → 重校验后删单文件; 校验不过 → 删目录重迁
  - 只有单文件 → 正常迁移

用法:
  .venv/bin/python3 bin/migrate_matrix_to_daily_dirs.py --dry-run
  .venv/bin/python3 bin/migrate_matrix_to_daily_dirs.py --workers 4
  .venv/bin/python3 bin/migrate_matrix_to_daily_dirs.py --only <name>
  .venv/bin/python3 bin/migrate_matrix_to_daily_dirs.py --rollback <name|all>

迁移前务必备份:
  rsync -a .data/matrix /Volumes/panyue_ssd/.backup/matrix_pre_migration_<date>/
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd  # noqa: E402

from quant_core.matrix import store  # noqa: E402


def _normalize(df: pd.DataFrame) -> pd.DataFrame:
    out = df.sort_index()
    try:
        if not out.columns.is_monotonic_increasing:
            out = out.sort_index(axis=1)
    except TypeError:
        pass
    return out


def _verify(dir_path: Path, legacy_df: pd.DataFrame) -> None:
    back = store.read_all(dir_path)
    pd.testing.assert_frame_equal(back, _normalize(legacy_df), check_exact=True)


def migrate_one(root: str, name: str, *, delete_legacy: bool = True) -> tuple[str, str, str]:
    """迁移单个 matrix。返回 (name, status, message)。"""
    root_p = Path(root)
    legacy = root_p / f"{name}.parquet"
    target = root_p / name
    migrating_residue = root_p / f"{name}.__migrating__"

    try:
        if migrating_residue.exists():
            shutil.rmtree(migrating_residue)

        has_dir = store.exists(target)
        has_legacy = legacy.exists()

        if has_dir and not has_legacy:
            return (name, "done", "已迁移 (skip)")

        if not has_legacy:
            return (name, "missing", "单文件与目录均不存在")

        legacy_df = pd.read_parquet(legacy)

        # 旧 matrix 可能有字符串日期 index level (如 '20200102'), 转为 datetime
        if isinstance(legacy_df.index, pd.MultiIndex):
            new_levels = []
            converted = False
            for i in range(legacy_df.index.nlevels):
                lv = legacy_df.index.get_level_values(i)
                if not isinstance(lv, pd.DatetimeIndex):
                    try:
                        lv = pd.to_datetime(lv)
                        converted = True
                    except (ValueError, TypeError):
                        pass
                new_levels.append(lv)
            if converted:
                legacy_df.index = pd.MultiIndex.from_arrays(
                    new_levels, names=legacy_df.index.names
                )
        elif not isinstance(legacy_df.index, pd.DatetimeIndex):
            try:
                legacy_df.index = pd.to_datetime(legacy_df.index)
            except (ValueError, TypeError):
                pass

        if has_dir:
            # 态 2: 并存 (上次删除前中断) → 重校验
            try:
                _verify(target, legacy_df)
                if delete_legacy:
                    legacy.unlink()
                return (name, "resumed", "并存态重校验通过, 已删单文件")
            except AssertionError:
                shutil.rmtree(target)  # 目录不可信, 重迁

        if legacy_df.empty:
            return (name, "skipped_empty", "空 matrix, 保留单文件不迁移")

        # OV 快照 (无日期轴): 快照日沿用旧 mtime 语义
        snapshot_day = pd.Timestamp.fromtimestamp(legacy.stat().st_mtime).normalize()

        t0 = time.time()
        store.write_full(target, legacy_df, snapshot_day=snapshot_day)
        _verify(target, legacy_df)
        if delete_legacy:
            legacy.unlink()
        n_files = len(store.list_data_files(target))
        return (name, "migrated", f"{n_files} 数据文件, {time.time() - t0:.0f}s, 位级校验通过")
    except Exception as exc:  # noqa: BLE001
        # 失败: 清目录, 旧文件保留
        if legacy.exists() and target.exists():
            shutil.rmtree(target, ignore_errors=True)
        return (name, "failed", f"{type(exc).__name__}: {exc}")


def rollback_one(root: str, name: str) -> tuple[str, str, str]:
    """回滚: read_all(dir) → 重写单文件 → 删目录。"""
    root_p = Path(root)
    target = root_p / name
    legacy = root_p / f"{name}.parquet"
    try:
        if not store.exists(target):
            if legacy.exists():
                return (name, "done", "已是单文件 (skip)")
            return (name, "missing", "目录不存在")
        df = store.read_all(target)
        df.to_parquet(legacy)
        back = pd.read_parquet(legacy)
        pd.testing.assert_frame_equal(_normalize(back), _normalize(df), check_exact=True)
        shutil.rmtree(target)
        return (name, "rolled_back", f"{df.shape}")
    except Exception as exc:  # noqa: BLE001
        return (name, "failed", f"{type(exc).__name__}: {exc}")


def discover_legacy(root: Path) -> list[str]:
    """待迁移的旧单文件 matrix 名, 按文件大小升序 (小的先行验证)。"""
    files = [p for p in root.glob("*.parquet") if p.is_file()]
    files.sort(key=lambda p: p.stat().st_size)
    return [p.stem for p in files]


def main() -> int:
    ap = argparse.ArgumentParser(description="matrix 单文件 → 目录式单日存储迁移")
    ap.add_argument("--root", default=".data/matrix")
    ap.add_argument("--only", action="append", help="只迁移指定 matrix (可重复)")
    ap.add_argument("--limit", type=int, default=0, help="最多迁移 N 个 (0=全部)")
    ap.add_argument("--workers", type=int, default=1, help="matrix 级并行进程数")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-delete", action="store_true", help="校验通过后保留旧单文件")
    ap.add_argument("--rollback", help="回滚指定 matrix ('all' = 全部目录式)")
    args = ap.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        print(f"❌ root 不存在: {root}")
        return 1

    if args.rollback:
        names = store.list_matrices(root) if args.rollback == "all" else [args.rollback]
        results = [rollback_one(str(root), n) for n in names]
        for name, status, msg in results:
            print(f"  [{status}] {name}: {msg}")
        return 1 if any(s == "failed" for _, s, _ in results) else 0

    names = args.only or discover_legacy(root)
    if args.limit:
        names = names[: args.limit]

    if args.dry_run:
        total = sum((root / f"{n}.parquet").stat().st_size for n in names if (root / f"{n}.parquet").exists())
        print(f"计划迁移 {len(names)} 个 matrix, 合计 {total / 1024 / 1024 / 1024:.1f} GB (dry-run)")
        for n in names[:20]:
            sz = (root / f"{n}.parquet").stat().st_size / 1024 / 1024 if (root / f"{n}.parquet").exists() else 0
            print(f"  {n} ({sz:.0f} MB)")
        if len(names) > 20:
            print(f"  ... 还有 {len(names) - 20} 个")
        return 0

    print(f"迁移 {len(names)} 个 matrix (root={root}, workers={args.workers}, delete_legacy={not args.no_delete})")
    t0 = time.time()
    counts: dict[str, int] = {}
    failed: list[tuple[str, str]] = []

    def _consume(res: tuple[str, str, str], i: int) -> None:
        name, status, msg = res
        counts[status] = counts.get(status, 0) + 1
        tag = "OK  " if status in ("migrated", "done", "resumed") else ("SKIP" if status.startswith("skipped") else "FAIL")
        print(f"[{i}/{len(names)}] {tag} [{status}] {name}: {msg}", flush=True)
        if status == "failed":
            failed.append((name, msg))

    if args.workers > 1:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futures = {
                pool.submit(migrate_one, str(root), n, delete_legacy=not args.no_delete): n
                for n in names
            }
            for i, fut in enumerate(as_completed(futures), 1):
                _consume(fut.result(), i)
    else:
        for i, n in enumerate(names, 1):
            _consume(migrate_one(str(root), n, delete_legacy=not args.no_delete), i)

    print(f"\n===== 迁移完成 ({time.time() - t0:.0f}s): {counts} =====")
    for name, msg in failed:
        print(f"  FAIL {name}: {msg}")
    if not failed:
        print(
            "\n收尾 checklist:\n"
            "  .venv/bin/python3 -m quant_core.matrix catalog-rebuild\n"
            "  .venv/bin/python3 -m quant_core.state_index rebuild\n"
            "  .venv/bin/python3 -m quant_core.matrix audit"
        )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
