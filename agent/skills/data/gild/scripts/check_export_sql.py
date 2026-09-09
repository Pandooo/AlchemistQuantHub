#!/usr/bin/env python3
"""gild_export.py SQL 静态校验 — 改完 SQL 必跑。

    .venv/bin/python3 agent/skills/data/gild/scripts/check_export_sql.py

每一条检查都对应一次真实事故 (2026-09-04/05/06)，不是假想的防御:

  ① 悬空 AND / 空 WHERE / WHERE AND / 括号不平衡
     —— 删裁剪条件时的文本损伤

  ② 分片/水位条件必须在 WHERE 内, 且 FROM/JOIN 后不得直接跟 AND
     —— 2026-09-05: 删口径裁剪时把 WHERE 关键字一并删掉, 年份条件挂到上一个 LEFT JOIN 的 ON 上。
        LEFT JOIN 的 ON 不过滤左表 → 年份过滤静默失效, 每年导出整张表
        (PIT bs 1990 年: 正常 46 行 → 事故版 1,323,102 行)。影响 27 个数据集。

  ③ SELECT 尾部多余逗号 → ORA-00936
  ④ 聚合查询里非聚合列不在 GROUP BY → ORA-00979
     —— 2026-09-05: margin_stat_1d 补判别列时把 SecuMarket 加进 SELECT 却没进 GROUP BY。
        该 SQL 本就是按日跨市场求和, 市场维度已被 SUM 吸收, 加它既破坏语义又报错。

  ⑤ 外层 SELECT 引用子查询内部的表别名 → ORA-00904
     —— 2026-09-05: stock_capflow_1d 把 cf.QuoteType 加在外层 SELECT,
        但 cf 是 FROM (...) p 子查询内部的别名, 外层根本引用不到。
        ①-④ 全都抓不到这类错, 它只在远端实跑时才炸。

  ⑥ year_start 配置项残留
     —— 2026-09-06 用户裁定: 起点只能来自 _probe_min_year 库实测, 配置项一律不得存在。

  ⑦ UNION ALL 两侧列数/列名逐位不一致 → ORA-01789 / ORA-01790
     —— 2026-09-08: notes_bs 主板侧用 `t.*` (物理序 InfoSource/InfoSourceCode/IfMerged),
        STIB 侧却按 IfMerged/InfoSource/InfoSourceCode 顺序写 → 第 5 位 VARCHAR2 撞 NUMBER。
        stock_basic 同类: 批量补判别列时锚点只命中主板分支, 只有一侧加了列。
        `alias.*` 让列数与列序取决于**远端物理表结构**, 本地看不出来, 只在实跑时炸。

  ⑧ 外层 ORDER BY 引用了非显式别名的列 → ORA-00904
     —— 2026-09-08: notes_bs/notes_is 外层写 `ORDER BY secu_code, end_date, item_code`,
        但 end_date/item_code 来自 `t.*`, 展开的是 Oracle 原生列名 ENDDATE/ITEMCODE
        (无下划线); 只有 secu_code 有显式 AS。两个数据集 × 31 年全军覆没。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gild_export as G  # noqa: E402


# Oracle 内置包名, 不是表别名
_ORACLE_PKGS = {"dbms_lob", "dbms_output", "dbms_random", "utl_raw", "sys"}


def _depth_map(sql: str) -> list[int]:
    """每个字符位置的括号深度。"""
    out, d = [], 0
    for ch in sql:
        if ch == "(":
            out.append(d)
            d += 1
        elif ch == ")":
            d -= 1
            out.append(d)
        else:
            out.append(d)
    return out


def _outer_aliases(sql: str, depth: list[int]) -> set[str]:
    """深度 0 的 FROM/JOIN 别名 = 外层 SELECT 可见的别名。"""
    al = set()
    for m in re.finditer(r"(?:FROM|JOIN)\s+(?:\{T\('[\w.]+'\)\}|[\w.]+)\s+(\w+)", sql, re.I):
        if depth[m.start()] == 0:
            al.add(m.group(1).lower())
    # FROM ( ... ) p / JOIN ( ... ) sm ON ... 形态的外层别名
    for m in re.finditer(r"\)\s*(\w+)\s*(?:\bON\b|\n|,|$)", sql, re.I):
        if depth[m.start()] == 0:
            al.add(m.group(1).lower())
    return al


def check(name: str, sql: str) -> list[str]:
    issues = []

    # ① 文本损伤
    if re.search(r"\n\s*AND\s*\n", sql, re.I):
        issues.append("悬空空 AND")
    if re.search(r"\bWHERE\s*\n\s*(ORDER|GROUP|\Z)", sql, re.I):
        issues.append("空 WHERE")
    if re.search(r"\bWHERE\s+AND\b|\bAND\s+AND\b", sql, re.I):
        issues.append("WHERE AND / AND AND")
    if sql.count("(") != sql.count(")"):
        issues.append(f"括号不平衡 {sql.count('(')}/{sql.count(')')}")

    # ② 分片/水位条件位置
    if ":year" in sql or "SYSDATE" in sql:
        w = re.search(r"(?mi)^\s*WHERE\b", sql)
        if w is None:
            issues.append("★分片/水位条件无 WHERE (挂到 JOIN ON → 过滤静默失效)")
        else:
            y = re.search(r"EXTRACT\(YEAR|SYSDATE", sql)
            if y and y.start() < w.start():
                issues.append("★分片/水位条件出现在 WHERE 之前")
    if re.search(r"(?mi)^\s*(?:FROM|JOIN)\s+\S+\s*\S*\n\s*AND\b", sql):
        issues.append("★FROM/JOIN 后直接跟 AND (语法错误)")

    # ③ SELECT 尾部多余逗号
    if re.search(r",\s*\n\s*FROM\b", sql, re.I):
        issues.append("★SELECT 尾部多余逗号 → ORA-00936")

    depth = _depth_map(sql)
    head = sql[: sql.upper().find("\nFROM")] if "\nFROM" in sql.upper() else ""

    # ④ 聚合查询 GROUP BY 完整性 (只查同深度)
    for gm in re.finditer(r"(?mi)^\s*GROUP BY\s+(.+?)(?=\n\s*(?:ORDER BY|HAVING|\)|$))", sql, re.S):
        if depth[gm.start()] != 0:
            continue
        gcols = {c.strip().lower() for c in gm.group(1).split(",")}
        for m in re.finditer(r"(?m)^\s+(\w+\.\w+)\s+AS\s+\w+,?\s*$", head):
            col = m.group(1).lower()
            if col not in gcols:
                issues.append(f"★非聚合列 {m.group(1)} 不在 GROUP BY → ORA-00979")
                break

    # ⑤ 外层 SELECT 引用子查询内部别名
    if head and "FROM (" in sql:
        visible = _outer_aliases(sql, depth)
        # \b 阻止 \w+ 回溯 (否则 DBMS_LOB.SUBSTR( 会被回退成 SUBST 而绕过前瞻)
        for m in re.finditer(r"(?m)^\s+(\w+)\.(\w+)\b(?!\s*\()", head):
            a = m.group(1).lower()
            if a in _ORACLE_PKGS or a in {"case", "when", "then", "else", "end"}:
                continue
            if a not in visible:
                issues.append(f"★外层引用了子查询内部别名 {m.group(1)} → ORA-00904")
                break

    # ⑦ UNION ALL 两侧列数/列名逐位一致
    if re.search(r"(?i)\bUNION ALL\b", sql):
        brs, lvl = _union_branches(sql, depth)
        if len(brs) >= 2:
            base = _select_cols(sql, brs[0], depth, lvl)
            for i, b in enumerate(brs[1:], 2):
                other = _select_cols(sql, b, depth, lvl)
                if not base or not other:
                    continue
                if len(base) != len(other):
                    issues.append(
                        f"★UNION ALL 第1/{i} 分支列数不等 ({len(base)} vs {len(other)}) → ORA-01789")
                    break
                diff = next((j for j, (x, y) in enumerate(zip(base, other), 1) if x != y), None)
                if diff:
                    issues.append(
                        f"★UNION ALL 第1/{i} 分支第 {diff} 位列名不同 "
                        f"({base[diff-1]} vs {other[diff-1]}) → 列序错位, 类型不同即 ORA-01790")
                    break

    # ⑧ 外层 ORDER BY 的列必须是显式别名 (内层用 alias.* 时尤其致命)
    om = re.search(r"(?is)\)\s*ORDER BY\s+([^)]+)$", sql.strip())
    if om and re.search(r"\b\w+\.\*", sql):
        brs8, lvl8 = _union_branches(sql, depth)
        aliases = set(_select_cols(sql, brs8[0], depth, lvl8)) if brs8 else set()
        for c in om.group(1).split(","):
            c = c.strip().split()[0].strip().lower()
            if re.fullmatch(r"\w+", c) and c not in aliases:
                issues.append(
                    f"★外层 ORDER BY 的 {c} 不是显式别名, 而内层用了 alias.* "
                    f"(展开的是 Oracle 原生列名) → ORA-00904")
                break

    return issues


def _union_branches(sql: str, depth: list[int]) -> tuple[list[tuple[int, int]], int]:
    """按最外层 UNION ALL 切分, 返回 ([(起, 止)], 该 UNION 所在深度)。

    深度必须取 UNION ALL 自己的深度而非固定 0 —— stock_basic 的 UNION 在
    `WITH base AS (` 里 (深度 1), hk_index_basic 的在 SecuMain 子查询里。
    只切最浅的那一层, 更深的 UNION 是分支内部的事。
    """
    ms = list(re.finditer(r"(?i)\bUNION ALL\b", sql))
    if not ms:
        return [(0, len(sql))], 0
    lvl = min(depth[m.start()] for m in ms)
    cuts = [m.span() for m in ms if depth[m.start()] == lvl]
    out, prev = [], 0
    for a, b in cuts:
        out.append((prev, a))
        prev = b
    out.append((prev, len(sql)))
    return out, lvl


def _select_cols(sql: str, span: tuple[int, int], depth: list[int], lvl: int) -> list[str]:
    """取该分支中**深度 == lvl** 的那个 SELECT 的输出列名。

    深度锚定是必须的: 分支文本会连带上外层的 `) SELECT ... FROM base` 尾巴 (深度更浅)
    和自己的子查询 SELECT (深度更深), 取错任何一个列数都对不上。
    显式 AS 优先, 否则取末段标识符 (`t.EndDate` → enddate, 正是 alias.* 展开后的形态)。
    """
    a, b = span
    sel = next((m for m in re.finditer(r"(?i)\bSELECT\b", sql[a:b])
                if depth[a + m.start()] == lvl), None)
    if sel is None:
        return []
    fm = next((f for f in re.finditer(r"(?i)\bFROM\b", sql[a:b])
               if f.start() > sel.end() and depth[a + f.start()] == lvl), None)
    if fm is None:
        return []
    body = re.sub(r"--[^\n]*", "", sql[a + sel.end():a + fm.start()])
    if body.strip() == "*":
        return []
    dep, cur, out = 0, [], []
    for ch in body:
        if ch == "(":
            dep += 1
        elif ch == ")":
            dep -= 1
        if ch == "," and dep == 0:
            out.append("".join(cur)); cur = []
        else:
            cur.append(ch)
    if cur:
        out.append("".join(cur))
    names = []
    for c in out:
        c = c.strip()
        if not c:
            continue
        m = re.search(r"(?i)\bAS\s+(\w+)\s*$", c)
        if m:
            names.append(m.group(1).lower())
            continue
        tail = re.search(r"(\w+)\s*$", c)
        names.append(tail.group(1).lower() if tail else f"<expr#{len(names)+1}>")
    return names


def main() -> int:
    bad, ok = [], 0
    for key, ds in G.DATASETS.items():
        fn = ds.get("sql_fn")
        if not fn:
            continue
        try:
            sql = fn()
        except Exception as e:  # noqa: BLE001
            bad.append((key, f"生成异常 {type(e).__name__}: {e}"))
            continue
        ok += 1
        if issues := check(key, sql):
            bad.append((key, "; ".join(issues)))

    # ⑥ year_start 配置项残留
    src = Path(__file__).with_name("gild_export.py").read_text(encoding="utf-8")
    n_cfg = len(re.findall(r'^\s*"year_start":\s*\d+|,\s*"year_start":\s*\d+|^YEAR_START\s*=', src, re.M))
    n_cli = src.count('"--year-start"')

    print(f"生成成功 {ok} 个 SQL")
    if n_cfg or n_cli:
        print(f"❌ year_start 配置项残留: DATASETS/全局 {n_cfg} 处, CLI {n_cli} 处 (起点只能来自库实测)")
    if bad:
        print(f"\n❌ 结构问题 {len(bad)} 个:")
        for k, v in bad:
            print(f"  {k:32s} {v}")
        return 1
    if n_cfg or n_cli:
        return 1
    print("✓ 全部通过 (文本结构 / 分片条件位置 / 聚合语义 / 子查询别名 / year_start 残留)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
