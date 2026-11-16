#!/usr/bin/env python3
"""把 **Oracle 导出源** 的 parquet 列名统一成小写 (用户 2026-09-15 裁定)。

    .venv/bin/python3 bin/normalize_raw_column_case.py --dry-run
    .venv/bin/python3 bin/normalize_raw_column_case.py
    .venv/bin/python3 bin/normalize_raw_column_case.py --source gild ricequant

适用范围只有 gild / wind / gogoal / mkt 这四个走 *_export.py 从内部 Oracle 导出的源。
理由: Oracle 本来就以小写输出 (SQLAlchemy 把全大写标识符折成小写), 各源之间的差异
纯粹来自导出脚本各自加的重命名 —— 聚源映射成驼峰 (InfoPublDate)、wind 保留全大写
下划线 (S_INFO_WINDCODE)。统一回小写等于回到 Oracle 的原样, 跨源消费不必再记大小写。

★ 其它来源一律不动 (用户 2026-09-15 明确): fmp 的 camelCase (adjClose / marketCap) 是
  FMP API 的原生字段名、ricequant 的 ADX / AMV10 是米筐官方因子代码、1Y / ON 是期限标签、
  ...TTM 是口径后缀 —— 这些带特殊语义, 小写化会把信息压掉。它们的"原始标签形式"就是规范。

★ 硬性排除: **用证券代码当列名的宽表**。
  remote_factor/df 这类表的列是 `000001.SZ` / `110067.XSHG`, 那不是"列名"而是数据本身 ——
  小写化会把 `000001.SZ` 变成 `000001.sz`, 下游所有按代码 join / 取列的地方全部失配,
  是毁数据而不是改格式。判据: 非小写列里超过一半长得像证券代码就整表跳过。

只改列名, 不动列顺序、不动列数量、不动任何值。写入先落 `.__writing__` 再原子改名,
中断不会留下半截文件。已全小写的文件直接跳过, 可重复执行。
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

import pyarrow.parquet as pq

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / ".data" / "raw"
WRITING = ".__writing__"

#: 只对这四个源生效 —— 它们走 *_export.py 从内部 Oracle 导出, 列名本来就该是小写。
#: 其它源 (fmp / ricequant / ifind / remote_factor / mac / mysteel …) 的列名带各自的
#: 原生语义, 保留原始标签形式。
ORACLE_SOURCES = {"gild", "wind", "gogoal", "mkt"}

#: 证券代码形态 —— 交易所后缀是关键特征
CODE_RE = re.compile(
    r"^[A-Za-z0-9]{1,10}\.(SZ|SH|BJ|XSHE|XSHG|XBSE|WI|CSI|CNI|OF|HK|IB)$", re.I)


def looks_like_code_axis(names: list[str]) -> bool:
    bad = [c for c in names if c != c.lower()]
    if not bad:
        return False
    return sum(1 for c in bad if CODE_RE.match(c)) > len(bad) / 2


def normalize_file(f: pathlib.Path) -> tuple[bool, str]:
    """返回 (是否改写, 说明)。行数对不上就抛错, 不静默。"""
    t = pq.read_table(f)
    names = list(t.schema.names)
    if all(c == c.lower() for c in names):
        return False, "已是小写"
    lowered = [c.lower() for c in names]
    if len(set(lowered)) != len(lowered):
        dup = [c for c in set(lowered) if lowered.count(c) > 1]
        raise RuntimeError(f"{f}: 小写后列名撞车 {dup} —— 不能改, 需人工处理")
    out = t.rename_columns(lowered)
    tmp = f.with_name(f.name + WRITING)
    try:
        pq.write_table(out, tmp, compression="zstd")
        if pq.ParquetFile(tmp).metadata.num_rows != t.num_rows:
            raise RuntimeError(f"{f}: 改写后行数对不上")
        tmp.replace(f)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return True, "已小写化"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", nargs="*", help="只处理指定源 (默认全部)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    sources = [d for d in sorted(RAW.iterdir())
               if d.is_dir() and not d.is_symlink() and not d.name.startswith((".", "_"))
               and d.name in ORACLE_SOURCES]
    if a.source:
        want = {s.lower() for s in a.source}
        sources = [d for d in sources if d.name.lower() in want]

    n_done = n_skip_code = n_files = 0
    for src in sources:
        tabs = [d for d in sorted(src.iterdir())
                if d.is_dir() and not d.name.startswith((".", "_"))]
        touched = skipped = 0
        for d in tabs:
            files = sorted(d.rglob("*.parquet"))
            if not files:
                continue
            try:
                names = pq.ParquetFile(max(files, key=lambda f: f.stat().st_size)).schema_arrow.names
            except Exception as e:                      # noqa: BLE001
                print(f"  ⚠ {src.name}/{d.name}: 读不出 schema, 跳过 ({e})")
                continue
            if all(c == c.lower() for c in names):
                continue
            if looks_like_code_axis(list(names)):
                bad = [c for c in names if c != c.lower()]
                print(f"  · {src.name}/{d.name}: 列是证券代码 (如 {bad[:2]}), **整表跳过** "
                      f"—— 小写化会毁掉代码")
                skipped += 1
                n_skip_code += 1
                continue
            if a.dry_run:
                print(f"  [DRY] {src.name}/{d.name}: {len(files)} 片待小写化")
                touched += 1
                n_files += len(files)
                continue
            for f in files:
                ok, _ = normalize_file(f)
                if ok:
                    n_files += 1
            touched += 1
            print(f"  ✓ {src.name}/{d.name}: {len(files)} 片", flush=True)
        if touched or skipped:
            print(f"{src.name}: 处理 {touched} 张 / 因代码轴跳过 {skipped} 张")
            n_done += touched

    print(f"\n{'[DRY-RUN] ' if a.dry_run else ''}共处理 {n_done} 张表 / {n_files:,} 个 parquet; "
          f"因列是证券代码而跳过 {n_skip_code} 张")
    return 0


if __name__ == "__main__":
    sys.exit(main())
