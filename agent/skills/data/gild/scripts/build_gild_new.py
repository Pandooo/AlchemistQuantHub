#!/usr/bin/env python3
"""把 .data/raw/gild/ 的「JOIN 后宽表」重建成「聚源原表镜像」→ .data/raw/gild_new/

    .venv/bin/python3 agent/skills/data/gild/scripts/build_gild_new.py --dry-run
    .venv/bin/python3 agent/skills/data/gild/scripts/build_gild_new.py

用户裁定 (2026-09-09): gild raw 严格按聚源数据字典存储。
  - 目录  = 聚源表名   `LC_BalanceSheetPSCN/2024.parquet`
  - 列名  = 字典原名   `EndDate` / `ItemCode` (不是 end_date)
  - JOIN 带出来的列 (secu_code / *_name / CASE 计算列) 全部丢弃, 用时在 DuckDB 里 JOIN

为什么不能只靠当前 SQL 反推列:
  parquet 是**历史多个版本 SQL 累积**的产物 —— `cn_eq_stock_dividinfo` 有 52 列,
  而当前 SQL 只 SELECT 了 35 个主表列, 多出的 id/inserttime/jsid 是旧版 SQL 导的、
  没重导的年份留下来的。所以判断某列是否属于原表, **以字典为第一依据**, SQL 只作补充。

列归属判定 (按优先级):
  ① 归一化后命中主表字典列        → 保留, 重命名为字典原名 (大小写按字典)
  ② SQL 里追溯到 `<主表别名>.<X>` → 保留, 用 X 作列名 (实例有、字典没收录)
  ③ 追溯到其他别名 / CASE 计算列  → 丢弃 (JOIN 产物)
  ④ 三者都不是                    → 保留但记入 `unknown_origin`, 由人复核
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gild_export as G  # noqa: E402

ROOT = HERE.parents[4]
SRC = ROOT / ".data/raw/gild"
DST = ROOT / ".data/raw/gild_new"
DICT_DIR = HERE.parents[1] / "gild_db/references/_raw/dict/tables"
REMOTE_DDL = HERE.parent / "references/remote_ddl.json"

_NOT_ALIAS = {"ON", "WHERE", "GROUP", "ORDER", "UNION", "LEFT", "INNER",
              "JOIN", "AS", "AND", "OR", "HAVING", "SELECT"}


def norm(s: str) -> str:
    return s.replace("_", "").upper()


def load_dict() -> dict[str, list[str]]:
    out = {}
    for f in DICT_DIR.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        name = (d.get("meta") or {}).get("tableName")
        cols = [c["columnName"] for c in (d.get("columns") or []) if c.get("columnName")]
        if name and cols:
            out[name.upper()] = cols
    return out


def load_remote() -> dict[str, list[str]]:
    if not REMOTE_DDL.exists():
        return {}
    d = json.loads(REMOTE_DDL.read_text(encoding="utf-8"))
    return {t: [c[0] for c in r["cols"]] for t, r in d.items() if r.get("cols")}


def depth_map(sql: str) -> list[int]:
    out, d = [], 0
    for ch in sql:
        if ch == "(":
            out.append(d); d += 1
        elif ch == ")":
            d -= 1; out.append(d)
        else:
            out.append(d)
    return out


def union_branches(sql: str, depth: list[int]) -> tuple[list[tuple[int, int]], int]:
    """按最外层 UNION ALL 切分, 返回 ([(起,止)], 该层深度)。"""
    ms = list(re.finditer(r"(?i)\bUNION ALL\b", sql))
    if not ms:
        return [(0, len(sql))], 0
    lvl = min(depth[m.start()] for m in ms)
    cuts = [m.span() for m in ms if depth[m.start()] == lvl]
    out, prev = [], 0
    for a, b in cuts:
        out.append((prev, a)); prev = b
    out.append((prev, len(sql)))
    return out, lvl


def main_table(sql: str, span: tuple[int, int], depth: list[int], lvl: int):
    """该分支中深度 == lvl 的第一个 FROM = 主表。返回 (表名, 别名)。"""
    a, b = span
    for m in re.finditer(r"(?i)\bFROM\s+([A-Za-z_]\w*)(?:\s+(\w+))?", sql[a:b]):
        if depth[a + m.start()] != lvl:
            continue
        tbl, alias = m.group(1), m.group(2)
        if alias and alias.upper() in _NOT_ALIAS:
            alias = None
        return tbl, alias
    return None, None


def column_owners(sql: str, span: tuple[int, int]) -> tuple[dict[str, str], dict[str, str]]:
    """扫该分支的 SELECT, 返回 ({落地列名: 来源别名}, {落地列名: 来源原列名})。

    两种形态都要认:
      `d.EndDate`                → 落地名 enddate,  来源别名 d, 原列 EndDate
      `sm.SecuCode AS secu_code` → 落地名 secucode, 来源别名 sm, 原列 SecuCode
    `CASE ... AS exchange` 这类计算列追溯不到别名, 由调用方按"不在 owner 里"判为丢弃。
    """
    owner, orig = {}, {}
    a, b = span
    for m in re.finditer(r"\b(\w+)\.(\w+)\b(?:\s+AS\s+(\w+))?", sql[a:b], re.I):
        al, col, as_ = m.group(1), m.group(2), m.group(3)
        if al.upper() in _NOT_ALIAS:
            continue
        key = norm(as_ or col)
        owner.setdefault(key, al)
        orig.setdefault(key, col)
    return owner, orig


def as_named(sql: str, span: tuple[int, int]) -> set[str]:
    """所有显式 `AS <name>` 的落地名 —— 显式命名过的列一定不是 t.* 展开出来的。"""
    a, b = span
    return {norm(m.group(1)) for m in re.finditer(r"(?i)\bAS\s+(\w+)", sql[a:b])}


def has_star(sql: str, span: tuple[int, int], alias: str) -> bool:
    """该分支的主表列是否整份展开 —— 两种写法都算:

      `SELECT sm.SecuCode, t.*, ...`   有别名的星号
      `SELECT * FROM US_ItemCode`      **裸星号且无 JOIN** (dim_* 数据集全是这个形态)

    2026-09-09: 第二种最初漏了 —— alias 为 None 时直接返回 False, 于是
    `SELECT * FROM US_ItemCode` 的所有列都追溯不到主表, 被判为 JOIN 列全部丢弃,
    US_ItemCode 产出 0 行。只有当表也不在字典里时才会暴露 (在字典里的靠列名匹配救回来了),
    所以它藏在 dim_* 里没被发现。
    """
    seg = sql[span[0]:span[1]]
    if alias and re.search(rf"\b{re.escape(alias)}\.\*", seg):
        return True
    # 裸 `SELECT *`: 只有在该分支不含 JOIN 时才能断定所有列都属于主表
    return bool(re.search(r"(?i)\bSELECT\s+\*\s+FROM\b", seg)) and \
        not re.search(r"(?i)\bJOIN\b", seg)


def dataset_files(ds) -> list[str]:
    base = str(SRC / ds["path"].split("/{year}")[0].replace("/all", ""))
    if os.path.isdir(base):
        return sorted(glob.glob(base + "/*.parquet"))
    return [base + ".parquet"] if os.path.exists(base + ".parquet") else []


def dataset_cols(ds) -> list[str]:
    fs = dataset_files(ds)
    if not fs:
        return []
    best = max(fs, key=lambda f: pq.ParquetFile(f).metadata.num_rows)
    return pq.read_schema(best).names


def plan_dataset(key, ds, dicts, remote):
    """返回 [(主表名, 别名, {parquet列: 目标列名}, 丢弃列, 未知列)] —— 每个 UNION 分支一条。"""
    sql = re.sub(r"--[^\n]*", "", ds["sql_fn"]())
    depth = depth_map(sql)
    spans, lvl = union_branches(sql, depth)
    fs = dataset_files(ds)
    if not fs:
        return []
    best = max(fs, key=lambda f: pq.ParquetFile(f).metadata.num_rows)
    pcols = pq.read_schema(best).names

    out = []
    for span in spans:
        tbl, alias = main_table(sql, span, depth, lvl)
        if not tbl:
            continue
        dcols = dicts.get(tbl.upper()) or remote.get(tbl.upper()) or []
        dmap = {norm(c): c for c in dcols}
        owner, orig = column_owners(sql, span)
        named = as_named(sql, span)
        star = has_star(sql, span, alias)
        al = (alias or "").upper()

        # 该分支里被写成 CAST(NULL AS ...) AS x 的列: 这些列在**本分支恒为 NULL**,
        # 而在另一分支有值 —— UNION 后就靠它把行分回各自的源表。
        nulls = {norm(m.group(1)) for m in re.finditer(
            r"(?is)CAST\s*\(\s*NULL\s+AS\s+.+?\)\s+AS\s+(\w+)",   # .+? 才能跨过 NUMBER(10) 的内层括号
            sql[span[0]:span[1]])}

        keep, drop, unknown = {}, [], []
        for c in pcols:
            n = norm(c)
            src = owner.get(n)
            if src is not None and src.upper() != al:
                drop.append(c)                       # ③ 追溯到别的表 = JOIN 列
                continue
            if src is None and n in named:
                drop.append(c)                       # ③ CASE 等计算列, 有 AS 无来源表
                continue
            # 到这里: 要么来自主表别名, 要么是 t.* 展开的
            if n in dmap:
                keep[c] = dmap[n]                    # ① 字典有 → 用字典原名
            elif src is not None:
                keep[c] = orig[n]                    # ② 实例有、字典没收录 → 用 SQL 里的原名
            elif star:
                # 整份展开且字典/远端都没收录这张表 → 只能原样保留 parquet 的列名
                # (pandas 读 Oracle 会小写化, 所以这里是小写)。等库快照回来后
                # 可以用 ALL_TAB_COLUMNS 的真实列名做一次规范化。
                keep[c] = c
                unknown.append(c)
            else:
                drop.append(c)
        out.append((tbl, alias, keep, drop, unknown, nulls))
    return out


# 同一张聚源表被多个数据集写入时, 谁说了算。
# dim_* 是 `SELECT * FROM <表>` 的原表直取, 一定最全, 有它就只用它;
# 其余情况按行 UNION 后去重 (各数据集导的是同一张表的不同子集, 如
# C_ED_MacroIndicatorData 被 macro_key_series / social_financing / usd_index 各导一部分)。
def split_marks(plans, pcols):
    """给两个 UNION 分支推行归属判据, 返回 [(列, 要求为空?), ...]。

    两个分支必须**共用同一列** X 做二分, 否则条件不互补:
      2026-09-09 第一版让各分支各找各的 —— 主板用 `if_adjusted IS NULL`, STIB 却选中了
      `info_source IS NULL` (STIB 侧把它写成 CAST(NULL)), 而 info_source 在主板本身就有
      空值, 于是主板的一部分行被同时算进两张表, notes_bs 拆完多出 16 行。

    选法: 找一列 X 满足「在分支 i 是 CAST(NULL) 而在分支 j 是真实列」, 则
      分支 i → X IS NULL, 分支 j → X IS NOT NULL。互斥且完备, 行数必然守恒。

    残留误差: 若 X 在分支 j 本身也有空值, 那些行会被误分到分支 i (只会错分, 不会重复)。
    所以优先选在 j 侧当判别用的列 (如 IfAdjusted), 它们通常非空。
    """
    if len(plans) != 2:
        return [None] * len(plans)
    n0, n1 = plans[0][5], plans[1][5]
    for i, j in ((0, 1), (1, 0)):
        ni, nj = (n0, n1) if i == 0 else (n1, n0)
        cand = [c for c in pcols if norm(c) in ni and norm(c) not in nj]
        if not cand:
            continue
        x = cand[0]
        out = [None, None]
        out[i] = (x, True)       # 该分支把 X 写成 CAST(NULL) → X 为空的行归它
        out[j] = (x, False)      # 另一分支 X 是真实列 → X 非空的行归它
        return out
    return [None, None]


def pick_sources(plans_by_table):
    chosen = {}
    for tbl, entries in plans_by_table.items():
        dims = [e for e in entries if e["dataset"].startswith("dim_")]
        chosen[tbl] = dims if dims else entries
    return chosen


def convert_file(src_path, keep: dict[str, str], out_path: Path, mark=None):
    """按 keep 选列 + 重命名, 写出。mark=(列, 要求为空?) 时先按它筛出属于本表的行。"""
    have = pq.read_schema(src_path).names
    cols = [c for c in keep if c in have]
    if mark and mark[0] in have and mark[0] not in cols:
        cols.append(mark[0])
    t = pq.read_table(src_path, columns=cols)
    if t.num_columns == 0:
        return 0
    if mark and mark[0] in t.column_names:
        col = t.column(mark[0])
        t = t.filter(pc.is_null(col) if mark[1] else pc.is_valid(col))
        if mark[0] not in keep:
            t = t.drop([mark[0]])
    t = t.rename_columns([keep[c] for c in t.column_names])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(t, out_path, compression="snappy")
    return t.num_rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--clean", action="store_true", help="先清空 gild_new")
    args = ap.parse_args()

    dicts, remote = load_dict(), load_remote()
    print(f"字典 {len(dicts)} 张表 / 远端实测 {len(remote)} 张表")

    if args.clean and DST.exists() and not args.dry_run:
        shutil.rmtree(DST)

    # ── 1. 生成计划 ────────────────────────────────────────────────
    plans_by_table = defaultdict(list)
    report = {}
    for key, ds in G.DATASETS.items():
        if not ds.get("sql_fn") or key in G.UNAVAILABLE_TABLES:
            continue
        if args.only and key not in args.only:
            continue
        try:
            plans = plan_dataset(key, ds, dicts, remote)
        except Exception as e:  # noqa: BLE001
            report[key] = {"error": f"{type(e).__name__}: {e}"}
            continue
        # 多分支写**不同**表时必须能把行分开, 否则每张表都会拿到整份数据
        # (2026-09-09: notes_bs 的两张源表一度各拿到 1528 万行, 完全相同)。
        tbls = [p[0] for p in plans]
        need_split = len(plans) > 1 and len(set(tbls)) > 1
        marks = split_marks(plans, dataset_cols(ds)) if need_split else [None] * len(plans)
        if need_split and any(m is None for m in marks):
            report[key] = {"error": "多分支写不同表, 但无法从数据推导行归属 "
                                    f"(分支表: {tbls}) —— 需人工指定判别列"}
            continue

        branches = []
        for (tbl, alias, keep, drop, unknown, nulls), mark in zip(plans, marks):
            plans_by_table[tbl].append(
                {"dataset": key, "keep": keep, "files": dataset_files(ds),
                 "mark": mark})
            branches.append({"table": tbl, "alias": alias, "keep": len(keep),
                             "drop": drop, "unknown": unknown, "mark": mark,
                             "in_dict": tbl.upper() in dicts})
        if branches:
            report[key] = {"branches": branches}

    chosen = pick_sources(plans_by_table)
    n_multi = sum(1 for v in plans_by_table.values() if len(v) > 1)
    print(f"数据集 {len(report)} 个 → 聚源表 {len(plans_by_table)} 张 "
          f"(其中 {n_multi} 张有多个来源)")

    # --only 只跑局部时不要覆盖全量计划 —— 验收脚本按计划逐数据集核对行数守恒,
    # 被覆盖成只剩一个数据集后, 验收会"全绿"但其实只验了一张表。
    plan_out = ROOT / (".data/raw/gild_new_plan.json" if not args.only
                       else ".data/raw/gild_new_plan.partial.json")
    plan_out.write_text(json.dumps(
        {"tables": {t: [e["dataset"] for e in v] for t, v in chosen.items()},
         "datasets": report}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"→ 计划 {plan_out}")

    if args.dry_run:
        return 0

    # ── 2. 执行转换 ────────────────────────────────────────────────
    DST.mkdir(parents=True, exist_ok=True)
    stat = {"tables": 0, "files": 0, "rows": 0, "skipped": []}
    for tbl, entries in sorted(chosen.items()):
        n_f = n_r = 0
        for e in entries:
            for f in e["files"]:
                name = Path(f).name
                # 多来源写同一张表时, 文件名加数据集前缀避免互相覆盖
                if len(entries) > 1:
                    name = f"{e['dataset']}__{name}"
                try:
                    r = convert_file(f, e["keep"], DST / tbl / name, e.get("mark"))
                except Exception as ex:  # noqa: BLE001
                    stat["skipped"].append([tbl, f, f"{type(ex).__name__}: {ex}"])
                    continue
                if r or True:
                    n_f += 1; n_r += r
        if n_f:
            stat["tables"] += 1; stat["files"] += n_f; stat["rows"] += n_r
            print(f"  {tbl:34s} {n_f:>4d} 文件 {n_r:>14,} 行")
    print(f"\n[完成] {stat['tables']} 张表 / {stat['files']} 个文件 / {stat['rows']:,} 行")
    if stat["skipped"]:
        print(f"⚠ 跳过 {len(stat['skipped'])} 个文件:")
        for t, f, e in stat["skipped"][:10]:
            print(f"   {t} ← {Path(f).name}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
