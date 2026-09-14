#!/usr/bin/env python3
"""为按聚源原表存放的 raw 生成 harness 文档 —— 字典融合进数据目录。

    .venv/bin/python3 agent/skills/data/gild/scripts/build_raw_harness.py --dry-run
    .venv/bin/python3 agent/skills/data/gild/scripts/build_raw_harness.py --root .data/raw/gild

产出 (对齐 CLAUDE.md 的 raw 层规范与 Obsidian wiki-link 硬约束):

    <root>/README.md                 数据源总览 + 全表索引 (按业务域分组)
    <root>/FIELD_INDEX.md            全字段索引 —— "某源有没有 X 字段" 必须 grep 这里
    <root>/<Table>/README.md         每表一份: matrix_schema 头 + 4 节 + 字段全表

为什么要把字典写进数据目录, 而不是只留在 skill 里:
  消费端 (matrix 构建 / 因子取数) 看到的是 `.data/raw/gild/LC_Dividend/`, 不会
  去翻 agent/skills 下的字典 JSON。字段中文名、口径、主键这些信息不在数据旁边,
  就等于不存在 —— 历史上就因为只读单表 README 外推而误判过"某源没有 X 字段"。

matrix_schema 头是硬要求 (CLAUDE.md 双 index 架构): 声明哪列是 ann_date (可见日)、
哪列是 biz_date (业务日)、哪列是 symbol。消费端 MatrixAdapter 按它做 PIT 切片。
推断不出来的表会在 README 里显式标注待人工确认, 不静默留空。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from collections import defaultdict

import pyarrow.parquet as pq

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[4]
DICT_DIR = HERE.parents[1] / "gild_db/references/_raw/dict/tables"

#: 日期列优先级 —— 越靠前越可能是"可见日"(公告/交易), 靠后的是业务日(报告期)
ANN_HINTS = ("INFOPUBLDATE", "PUBLDATE", "ANNDATE", "TRADINGDAY", "TRADEDATE",
             "ACTPUBLTIME", "DECLAREDATE", "LISTEDDATE", "INDATE")
BIZ_HINTS = ("ENDDATE", "REPORTPERIOD", "REPORTDATE", "TRADINGDAY", "TRADEDATE",
             "EFFECTIVEDATE", "STATDATE", "INDATE")
SYMBOL_HINTS = ("SECUCODE", "INNERCODE", "COMPANYCODE", "SECUMARKET",
                "CONTRACTCODE", "INDEXCODE", "STOCKCODE")

#: 业务域划分 (按表名前缀) —— 只用于 README 分组, 不影响数据
DOMAINS = [
    ("LC_", "上市公司基本面"), ("PIT_", "财报 PIT 快照"), ("FIN_", "财务衍生"),
    ("QT_", "行情"), ("Bond_", "债券"), ("MF_", "基金"), ("Fut_", "期货"),
    ("Opt_", "期权"), ("HK_", "港股"), ("US_", "美股"), ("FS_US", "美股财务"),
    ("C_EX", "一致预期"), ("C_ED", "宏观"), ("ED_", "宏观"), ("CT_", "常量/字典"),
    ("SecuMain", "证券主表"), ("DZ_", "大宗/其他"),
]


def load_dict() -> dict:
    out = {}
    for f in DICT_DIR.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        meta = d.get("meta") or {}
        name = meta.get("tableName")
        if not name:
            continue
        out[name.upper()] = {
            "table_id": meta.get("id"),
            "cn": meta.get("tableChiName") or "",
            "desc": (meta.get("description") or "").strip(),
            "update": meta.get("tableUpdateTime") or "",
            "cols": [
                {"name": c.get("columnName"), "cn": c.get("columnChiName") or "",
                 "type": c.get("columnType") or "", "nullable": c.get("isNullable"),
                 "rate": c.get("valueRate")}
                for c in (d.get("columns") or []) if c.get("columnName")
            ],
        }
    return out


def domain_of(table: str) -> str:
    for pfx, dom in DOMAINS:
        if table.upper().startswith(pfx.upper()):
            return dom
    return "其他"


def pick_role(cols: list[str], hints: tuple[str, ...]) -> str | None:
    up = {c.upper(): c for c in cols}
    for h in hints:
        if h in up:
            return up[h]
    return None


def scan_table(d: pathlib.Path) -> dict:
    """读该表目录: 列名 / 行数 / 年份覆盖。按 num_rows 取最大的文件推断 schema ——
    每个目录都有 {当年+1}.parquet 这种零行空壳, 取错就把列类型推成 null。"""
    files = sorted(d.glob("*.parquet"))
    if not files:
        return {}
    best, best_n, total, years = None, -1, 0, []
    for f in files:
        try:
            n = pq.ParquetFile(f).metadata.num_rows
        except Exception:  # noqa: BLE001
            continue
        total += n
        if n > best_n:
            best, best_n = f, n
        m = re.match(r"^(\d{4})\.parquet$", f.name)
        if m and n:
            years.append(int(m.group(1)))
    if best is None:
        return {}
    return {"cols": list(pq.read_schema(best).names), "rows": total,
            "files": len(files), "years": sorted(years),
            "null_slice": [f.name for f in files if f.name.startswith("_null_")]}


def table_readme(table: str, info: dict, dct: dict | None, all_tables: list[str]) -> str:
    cols = info["cols"]
    ann = pick_role(cols, ANN_HINTS)
    biz = pick_role(cols, BIZ_HINTS) or ann
    sym = pick_role(cols, SYMBOL_HINTS)
    yrs = info["years"]
    span = f"{yrs[0]}–{yrs[-1]}" if yrs else "快照 (无年份分片)"
    dom = domain_of(table)
    # 同域的邻居做 wiki-link, 避免文档成孤岛
    peers = [t for t in all_tables if t != table and domain_of(t) == dom][:3]

    head = ["---", "matrix_schema:"]
    if ann and biz and sym:
        head += [f"  ann_date_col: {ann.lower()}", f"  biz_date_col: {biz.lower()}",
                 f"  symbol_col: {sym.lower()}",
                 f"  form: {'OTV' if yrs else 'OV'}", "  field_roles:",
                 f"    ann_date: {ann.lower()}", f"    biz_date: {biz.lower()}",
                 f"    symbol: {sym.lower()}"]
    else:
        miss = [n for n, v in (("ann_date", ann), ("biz_date", biz), ("symbol", sym)) if not v]
        head += ["  # ★ 待人工确认: 从列名推断不出 " + "/".join(miss),
                 "  # 不留空猜测 —— 角色列错了, 消费端 PIT 切片会静默取错数据",
                 f"  ann_date_col: {(ann or '').lower()}",
                 f"  biz_date_col: {(biz or '').lower()}",
                 f"  symbol_col: {(sym or '').lower()}"]
    head.append("---")

    cn = dct["cn"] if dct else ""
    title = f"# {table}" + (f" — {cn}" if cn else "")
    nav = ("> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]"
           + "".join(f" · [[raw/gild/{p}/README|{p}]]" for p in peers))

    body = [title, "", nav, ""]
    if dct and dct["desc"]:
        body += [dct["desc"], ""]

    body += ["## 1. 数据来源", "",
             "| 项 | 值 |", "|---|---|",
             "| 数据库 | 聚源 JYDB |",
             f"| 聚源表 | `{table}`" + (f" (table_id={dct['table_id']})" if dct and dct.get("table_id") else "") + " |",
             f"| 中文名 | {cn or '—'} |",
             f"| 更新频率 | {dct['update'] if dct and dct.get('update') else '—'} |",
             "| 导出脚本 | `gild_export.py` (按原表整表导出, 无 JOIN 无裁剪) |", ""]

    body += ["## 2. 覆盖范围", "",
             "| 项 | 值 |", "|---|---|",
             f"| 年份 | {span} |", f"| 文件 | {info['files']} 个 parquet |",
             f"| 行数 | {info['rows']:,} |",
             f"| 列数 | {len(cols)}" + (f" (字典声明 {len(dct['cols'])})" if dct else "") + " |", ""]
    if info.get("null_slice"):
        body += [f"> 含 `{info['null_slice'][0]}` —— 日期列为 NULL 的行单独成片。",
                 "> 按年分片的 `WHERE col >= :y0 AND col < :y1` 对 NULL 恒为假, 不单独导就会静默丢行。", ""]

    body += ["## 3. 数据组织形式", "",
             "- 按聚源**原表**存放: 目录名 = 表名, 列名 = 字典原名, 不含任何 JOIN 带出的列",
             "- 需要证券代码 / 枚举中文名时, 在查询层 JOIN `SecuMain` / `CT_SystemConst`",
             f"- {'按年份分片 (`<year>.parquet`)' if yrs else '整表单片 (`all.parquet`)'}", ""]

    body += ["## 4. 字段", ""]
    if dct:
        dmap = {c["name"].upper(): c for c in dct["cols"]}
        body += ["| 列 | 中文 | 类型 | 非空率 |", "|---|---|---|---|"]
        for c in cols:
            m = dmap.get(c.upper())
            body.append(f"| `{c}` | {m['cn'] if m else '—'} | "
                        f"{m['type'] if m else '—'} | {m['rate'] if m and m.get('rate') else '—'} |")
        extra = [c["name"] for c in dct["cols"] if c["name"].upper() not in {x.upper() for x in cols}]
        if extra:
            body += ["", f"> 字典里还有 {len(extra)} 个列本地没有: "
                     + ", ".join(f"`{e}`" for e in extra[:12])
                     + ("…" if len(extra) > 12 else ""),
                     "> 多为该实例未部署的字段, 或导出时表结构版本不同。"]
    else:
        body += ["> ★ 聚源数据字典未收录此表, 以下仅为本地 parquet 的实际列。", "",
                 "| 列 |", "|---|"] + [f"| `{c}` |" for c in cols]
    body.append("")
    return "\n".join(head + [""] + body)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".data/raw/gild")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 张表 (试跑)")
    a = ap.parse_args()

    root = (ROOT / a.root) if not pathlib.Path(a.root).is_absolute() else pathlib.Path(a.root)
    if not root.is_dir():
        sys.exit(f"目录不存在: {root}")
    dct = load_dict()
    tables = sorted(d.name for d in root.iterdir()
                    if d.is_dir() and not d.name.startswith((".", "_")))
    if a.limit:
        tables = tables[:a.limit]
    print(f"字典 {len(dct)} 张表 / 目标 {len(tables)} 张")

    infos, unresolved, no_dict = {}, [], []
    for t in tables:
        info = scan_table(root / t)
        if not info:
            continue
        infos[t] = info
        d = dct.get(t.upper())
        if not d:
            no_dict.append(t)
        if not (pick_role(info["cols"], ANN_HINTS) and pick_role(info["cols"], SYMBOL_HINTS)):
            unresolved.append(t)
        if not a.dry_run:
            (root / t / "README.md").write_text(
                table_readme(t, info, d, tables), encoding="utf-8")

    print(f"  ✓ 生成 {len(infos)} 份表 README" + (" (dry-run 未写)" if a.dry_run else ""))
    print(f"  ★ matrix_schema 推断不全, 需人工确认: {len(unresolved)} 张")
    if unresolved:
        print(f"     {unresolved[:10]}")
    if no_dict:
        print(f"  ? 字典未收录: {no_dict}")

    if not a.dry_run:
        _write_index(root, infos, dct, tables)
        _write_field_index(root, infos, dct, tables)
        print(f"  ✓ README.md + FIELD_INDEX.md")
    return 0


def _write_index(root, infos, dct, tables):
    by_dom = defaultdict(list)
    for t in tables:
        if t in infos:
            by_dom[domain_of(t)].append(t)
    rows = sum(i["rows"] for i in infos.values())
    L = ["# gild (聚源 JYDB) — 原表镜像", "",
         "> 导航: [[raw/README|← raw]] · [[raw/gild/FIELD_INDEX|字段索引]] · "
         "[[agent/skills/data/gild/SKILL|gild skill]]", "",
         f"按聚源**原表**存放: {len(infos)} 张表 / {rows:,} 行。",
         "目录名 = 聚源表名, 列名 = 数据字典原名, **不含任何 JOIN 带出的列** —— ",
         "需要证券代码或枚举中文名时在查询层 JOIN `SecuMain` / `CT_SystemConst`。", "",
         "## 为什么是原表而不是业务宽表", "",
         "上一代 raw 存的是 JOIN 后的业务宽表, 2026-09-09 对账发现两类问题:",
         "",
         "- **行数被 JOIN 放大**: 25 张表行数多于库, 最高 67 倍 (一个 CompanyCode 对应多个证券)",
         "- **933 个字段当初没 SELECT**, 缺列涉及 89 张表",
         "",
         "从宽表反解回原表试过按 ID 去重和全列去重, 都有损 —— 列不全就无法确定行身份。",
         "所以改为原样搬运, 消费端自行 JOIN。旧数据归档在 NAS `market/gild_legacy/`。", "",
         "## 表索引", ""]
    for dom in sorted(by_dom):
        L += [f"### {dom}", "", "| 表 | 中文 | 行数 | 年份 |", "|---|---|---|---|"]
        for t in sorted(by_dom[dom]):
            i, d = infos[t], dct.get(t.upper())
            yrs = i["years"]
            L.append(f"| [[raw/gild/{t}/README\\|{t}]] | {d['cn'] if d else '—'} | "
                     f"{i['rows']:,} | {f'{yrs[0]}–{yrs[-1]}' if yrs else '快照'} |")
        L.append("")
    (root / "README.md").write_text("\n".join(L), encoding="utf-8")


def _write_field_index(root, infos, dct, tables):
    L = ["# gild 字段索引", "",
         "> 导航: [[raw/gild/README|← 聚源]]", "",
         "**判断「聚源有没有 X 字段」必须 grep 本文件** —— 不允许只读单表 README 外推",
         "(历史教训: 曾因只读单表 README 误判某源无 EPS 标准差, 实际在衍生表里)。", ""]
    for t in tables:
        if t not in infos:
            continue
        i, d = infos[t], dct.get(t.upper())
        L += [f"## [[raw/gild/{t}/README|{t}]]" + (f" — {d['cn']}" if d else ""), ""]
        if d:
            dmap = {c["name"].upper(): c["cn"] for c in d["cols"]}
            L.append(" · ".join(f"`{c}`({dmap.get(c.upper()) or '?'})" for c in i["cols"]))
        else:
            L.append(" · ".join(f"`{c}`" for c in i["cols"]))
        L.append("")
    (root / "FIELD_INDEX.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
