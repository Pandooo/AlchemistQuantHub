import argparse
import json
import math
import re
import sqlite3
from collections import Counter, deque
from functools import lru_cache
from pathlib import Path

from build_index import ROOT, norm, tokens


MAX_EXPLORED_STATES = 10000
INDUSTRY_SUFFIXES = ("_sw", "_citic", "_cicc", "_gics")
CORE_BASE_PREFIXES = ("1、", "2、", "3、")


@lru_cache(maxsize=4)
def _load_search_config(path_str):
    return json.loads(Path(path_str).read_text(encoding="utf-8"))


def connect(path):
    if not path.is_file():
        raise ValueError("索引不存在；先运行 build_index.py")
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def manifest(db):
    return json.loads(db.execute("SELECT value FROM meta WHERE key='manifest'").fetchone()[0])


def resolve(db, name):
    result = db.execute("SELECT name FROM cards WHERE name=?", (name.lower(),)).fetchone()
    if not result:
        raise ValueError("表不在当前附件覆盖范围: " + name + "；先 search，不自动纠正拼写")
    return result[0]


def variants(db, name):
    return json.loads(db.execute("SELECT payload FROM cards WHERE name=?", (resolve(db, name),)).fetchone()[0])


def _expand_query(query):
    config = _load_search_config(str(ROOT / "references/search_terms.json"))
    expanded = query.lower()
    expansion = []
    for key, values in config["aliases"].items():
        matched = (
            re.search(r"(?<![a-z0-9_])" + re.escape(key.lower()) + r"(?![a-z0-9_])", expanded)
            if re.fullmatch(r"[A-Za-z]+", key)
            else key.lower() in expanded
        )
        if matched:
            expansion.extend(v.lower() for v in values)
    expansion = list(dict.fromkeys(expansion))
    query_terms = set(tokens(expanded))
    extra_terms = set(tokens(" ".join(expansion))) - query_terms
    return config, expanded, expansion, query_terms, extra_terms


def _fetch_df(db, terms):
    placeholders = ",".join("?" for _ in terms)
    has_terms = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='terms'").fetchone() is not None
    if has_terms:
        return dict(db.execute("SELECT term,df FROM terms WHERE term IN ({})".format(placeholders), terms).fetchall())
    return dict(db.execute("SELECT term,COUNT(*) FROM postings WHERE term IN ({}) GROUP BY term".format(placeholders), terms).fetchall())


def _batch_docs(db, doc_ids):
    result = {}
    ids = list(doc_ids)
    for start in range(0, len(ids), 900):
        chunk = ids[start:start + 900]
        placeholders = ",".join("?" for _ in chunk)
        for row in db.execute(
            "SELECT id,name,label,category,nonstandard,unique_key,source FROM docs WHERE id IN ({})".format(placeholders),
            chunk,
        ):
            result[row["id"]] = row
    return result


def _table_priority(name, category, nonstandard):
    is_base = category.startswith(CORE_BASE_PREFIXES)
    is_stk = name.endswith("_stk") or name in ("bas_stk_information", "fin_main_indicators", "qt_stk_daily")
    is_industry = name.endswith(INDUSTRY_SUFFIXES)
    return (
        0 if not nonstandard else 1,
        0 if is_base else 1,
        0 if is_stk else (2 if is_industry else 1),
        name,
    )


def search(db, query, limit, offset, category=None):
    config, expanded, expansion, query_terms, extra_terms = _expand_query(query)
    terms = sorted(query_terms | extra_terms)
    if not terms:
        return {"ok": True, "query": query, "total": 0, "offset": offset, "next_offset": None, "results": [], "coverage": "当前附件", "status": "未命中；不表示供应商不存在此数据"}
    placeholders = ",".join("?" for _ in terms)
    frequencies = _fetch_df(db, terms)
    total_docs = db.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
    scores, matched, matched_query = Counter(), {}, {}
    for row in db.execute("SELECT term,doc_id,weight FROM postings WHERE term IN ({})".format(placeholders), terms):
        term = row["term"]
        df = frequencies.get(term, 1)
        in_query = term in query_terms
        factor = 1.0 if in_query else 0.55
        scores[row["doc_id"]] += row["weight"] * factor * (1.0 + math.log((total_docs + 1.0) / (df + 1.0)))
        matched.setdefault(row["doc_id"], set()).add(term)
        if in_query:
            matched_query.setdefault(row["doc_id"], set()).add(term)
    routed = {}
    route_query = expanded + " " + " ".join(expansion)
    for route in config["routes"]:
        if all(word in route_query for word in route["when"]) and not any(word in expanded for word in route.get("unless", [])):
            for table in route["tables"]:
                routed[table] = max(routed.get(table, 0), 150 * len(route["when"]))
    explicit_entity = any(w in route_query for w in ("申万", "中信", "中金", "gics", "行业", "指数", "研究员", "分析师", "机构", "券商"))
    query_stripped = query.strip().lower()
    phrase_parts = [p for p in re.findall(r"[\u3400-\u9fff]{2,}|[a-z0-9_]{2,}", expanded)]
    docs_map = _batch_docs(db, scores.keys())
    rows = []
    q_len = max(len(query_terms), 1)
    for doc_id, base_score in scores.items():
        doc = docs_map.get(doc_id)
        if doc is None:
            continue
        if category and category not in doc["category"]:
            continue
        name = doc["name"]
        label_lower = doc["label"].lower()
        coverage_ratio = len(matched_query.get(doc_id, ())) / q_len
        score = base_score * (0.55 + 0.45 * coverage_ratio)
        if name == query_stripped:
            score += 10000
        if query_stripped and len(query_stripped) >= 2 and query_stripped in label_lower:
            score += 120
        else:
            phrase_hits = sum(1 for p in phrase_parts if p in label_lower)
            if phrase_hits:
                score += 25 * phrase_hits
        score += routed.get(name, 0)
        if doc["nonstandard"] and "非标准" not in query and "优秀分析师" not in query:
            score *= 0.65
        for scope in ("申万", "中信", "中金", "gics", "指数", "个股", "滚动"):
            if scope in route_query and scope not in label_lower:
                score *= 0.7
        if not explicit_entity:
            if name.endswith("_stk") or name in ("bas_stk_information", "fin_main_indicators", "qt_stk_daily"):
                score *= 1.18
            elif name.endswith(INDUSTRY_SUFFIXES) or name.endswith("_idx"):
                score *= 0.85
            if doc["category"].startswith(CORE_BASE_PREFIXES):
                score *= 1.08
        rows.append({
            "_doc_id": doc_id,
            "_priority": _table_priority(name, doc["category"], doc["nonstandard"]),
            "table": name, "label": doc["label"], "category": doc["category"],
            "score": round(score, 2), "nonstandard": bool(doc["nonstandard"]),
            "unique_key": doc["unique_key"],
            "matched_terms": sorted(matched[doc_id])[:16], "business_route": name in routed,
            "source": doc["source"],
        })
    rows.sort(key=lambda x: (-x["score"], x["_priority"]))
    selected = rows[offset:offset + limit]
    field_terms = query_terms | extra_terms

    def field_score(f):
        fname = f["name"].lower()
        exact = 50 if fname == query_stripped or fname in query_terms else 0
        return exact + len(set(tokens(fname + " " + f["label"])) & field_terms) * 2 + len(set(tokens(f["comment"], include_trigrams=False)) & field_terms)

    for row in selected:
        row.pop("_priority")
        fields = json.loads(db.execute("SELECT fields FROM docs WHERE id=?", (row.pop("_doc_id"),)).fetchone()[0])
        best = sorted(((f, field_score(f)) for f in fields), key=lambda item: (-item[1], item[0]["name"]))
        row["fields"] = [
            {
                "name": f["name"], "label": f["label"], "type": f.get("type", ""),
                "comment_preview": f.get("comment", "")[:90], "source": f["source"],
            }
            for f, fscore in best[:4] if fscore > 0
        ]
        row["source"] = json.loads(row["source"])
    return {
        "ok": True, "query": query, "aliases": expansion, "total": len(rows), "offset": offset,
        "next_offset": offset + limit if len(rows) > offset + limit else None,
        "results": selected,
        "status": "候选表，须 describe 核对口径" if rows else "未命中；当前附件未覆盖不等于供应商没有",
    }


def search_fields(db, query, limit, offset, category=None):
    _, expanded, expansion, query_terms, extra_terms = _expand_query(query)
    terms = sorted(query_terms | extra_terms)
    if not terms:
        return {"ok": True, "query": query, "total": 0, "offset": offset, "next_offset": None, "results": []}
    placeholders = ",".join("?" for _ in terms)
    frequencies = _fetch_df(db, terms)
    total_docs = db.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
    doc_scores = Counter()
    for row in db.execute("SELECT term,doc_id,weight FROM postings WHERE term IN ({})".format(placeholders), terms):
        factor = 1.0 if row["term"] in query_terms else 0.55
        doc_scores[row["doc_id"]] += row["weight"] * factor * (1.0 + math.log((total_docs + 1.0) / (frequencies.get(row["term"], 1) + 1.0)))
    top_ids = [doc_id for doc_id, _ in doc_scores.most_common(40)]
    if not top_ids:
        return {"ok": True, "query": query, "total": 0, "offset": offset, "next_offset": None, "results": []}
    p2 = ",".join("?" for _ in top_ids)
    query_stripped = query.strip().lower()
    exact_targets = [query_stripped] + [e for e in expansion if len(e) >= 2]
    quick_parts = [p for p in re.findall(r"[\u3400-\u9fff]{2,}|[a-z0-9_]{2,}", expanded + " " + " ".join(expansion))]
    if not quick_parts and query_stripped:
        quick_parts = [query_stripped]
    field_terms = query_terms | extra_terms
    hits = []
    for doc in db.execute("SELECT id,name,label,category,nonstandard,fields FROM docs WHERE id IN ({})".format(p2), top_ids):
        if category and category not in doc["category"]:
            continue
        prio = _table_priority(doc["name"], doc["category"], doc["nonstandard"])
        for f in json.loads(doc["fields"]):
            fname = f["name"].lower()
            flabel = f["label"].lower()
            fcomment = f.get("comment", "").lower()
            hay = fname + " " + flabel + " " + fcomment
            if not any(p in hay for p in quick_parts):
                continue
            score = 0.0
            if fname == query_stripped:
                score += 1000
            elif query_stripped and query_stripped in fname:
                score += 140
            clean_label = re.sub(r"[（(][^）)]*[）)]", "", flabel).strip()
            if clean_label in exact_targets or flabel in exact_targets:
                score += 550
            elif any(len(t) >= 2 and t in flabel for t in exact_targets):
                score += 240
            name_hits = len(set(tokens(fname, include_trigrams=False)) & field_terms)
            label_hits = len(set(tokens(flabel, include_trigrams=False)) & field_terms)
            comment_hits = len(set(tokens(fcomment, include_trigrams=False)) & field_terms)
            score += name_hits * 20 + label_hits * 12 + comment_hits * 2
            if score <= 0:
                continue
            if doc["nonstandard"] and "非标准" not in query:
                score *= 0.7
            if doc["name"].endswith("_stk"):
                score *= 1.15
            hits.append({
                "_prio": prio,
                "table": doc["name"], "table_label": doc["label"], "category": doc["category"],
                "field": f["name"], "label": f["label"], "type": f.get("type", ""),
                "comment_preview": f.get("comment", "")[:120],
                "score": round(score, 2), "source": f["source"],
            })
    hits.sort(key=lambda x: (-x["score"], x["_prio"], x["field"]))
    selected = [{k: v for k, v in h.items() if k != "_prio"} for h in hits[offset:offset + limit]]
    return {
        "ok": True, "query": query, "aliases": expansion, "total": len(hits), "offset": offset,
        "next_offset": offset + limit if len(hits) > offset + limit else None,
        "results": selected,
    }


def _inline_note_text(db, note, max_chars=600):
    ref = note["source"]
    rows = db.execute(
        "SELECT row,cells FROM raw WHERE file=? AND sheet=? AND row>=? AND row<=? ORDER BY row",
        (ref["file"], ref["sheet"], ref["row_start"], ref["row_end"]),
    ).fetchall()
    parts = []
    for r in rows:
        cells = json.loads(r["cells"])
        line = " ".join(v for v in cells.values() if v)
        if line:
            parts.append(line)
    full = "\n".join(parts)
    return full[:max_chars], len(full) > max_chars, len(full)


def describe(db, table, requested, offset, limit, variant=0, match=None, with_notes=False):
    cards = variants(db, table)
    if variant >= len(cards):
        raise ValueError("variant 超出范围")
    card = cards[variant]
    names = [n.lower().strip() for n in requested.split(",") if n.strip()] if requested else []
    fields = [f for f in card["fields"] if not names or f["name"].lower() in names]
    missing = sorted(set(names) - {f["name"].lower() for f in fields})
    if match:
        needle = match.lower().strip()
        match_terms = set(tokens(needle, include_trigrams=False))

        def match_score(f):
            fname = f["name"].lower()
            flabel = f["label"].lower()
            fcomment = (f["comment"] + " " + f.get("remark", "")).lower()
            s = 0.0
            if fname == needle:
                s += 1000
            elif needle in fname:
                s += 300
            if needle in flabel:
                s += 250
            elif needle in fcomment:
                s += 60
            elif match_terms:
                lh = len(match_terms & set(tokens(fname + " " + flabel, include_trigrams=False)))
                ch = len(match_terms & set(tokens(fcomment, include_trigrams=False)))
                s += lh * 15 + ch * 3
            return s

        fields = [f for f, s in sorted(((f, match_score(f)) for f in fields), key=lambda item: -item[1]) if s > 0]
    selected = fields[offset:offset + limit]
    result = {k: card[k] for k in ("name", "raw_name", "label", "category", "metadata", "nonstandard", "source", "issues")}
    result.update({
        "ok": not missing, "missing_fields": missing, "variant": variant,
        "variants": [c["source"] for c in cards], "field_total": len(fields), "offset": offset,
        "next_offset": offset + limit if len(fields) > offset + limit else None, "fields": selected,
    })
    needed = set(n for f in selected for n in f["note_ids"])
    notes_out = []
    for n in card["notes"]:
        if n["id"] not in needed:
            continue
        if "preview" in n:
            item = {"id": n["id"], "source": n["source"], "row_count": n["row_count"], "preview": n["preview"]}
        else:
            item = {
                "id": n["id"], "source": n["source"], "row_count": len(n["rows"]),
                "preview": " ".join(n["rows"][0]["cells"].values())[:180] if n["rows"] else "",
            }
        if with_notes:
            text, truncated, total_len = _inline_note_text(db, n)
            item["text"] = text
            item["truncated"] = truncated
            item["total_chars"] = total_len
        notes_out.append(item)
    result["notes"] = notes_out
    result["time_fields"] = [
        {"name": f["name"], "label": f["label"]}
        for f in card["fields"]
        if any(t in f["type"].lower() for t in ("date", "time"))
        or any(t in f["label"] for t in ("年度", "报表期", "日期", "年份"))
        or any(t in f["name"].lower() for t in ("_date", "_year", "_quarter", "y1", "m1", "y2", "m2"))
    ]
    result["warning"] = "唯一索引按原文保留，不等于实库已验证；跨表不能连接各表流水号 id；金额币种和时间可获得性需核对字段说明。"
    return result


def read_source(db, file, sheet, start, limit, column=None, char_offset=0, max_chars=2000):
    rows = db.execute("SELECT row,cells FROM raw WHERE file=? AND sheet=? AND row>=? ORDER BY row LIMIT ?", (file, sheet, start, limit + 1)).fetchall()
    if not rows:
        raise ValueError("未找到来源位置；使用 describe 返回的精确文件名、工作表和行号")
    result = []
    for row in rows[:limit]:
        cells = json.loads(row["cells"])
        if column:
            cells = {column.upper(): cells.get(column.upper(), "")}
        values = {}
        for col, text in cells.items():
            values[col] = {"text": text[char_offset:char_offset + max_chars], "length": len(text), "next_char_offset": char_offset + max_chars if len(text) > char_offset + max_chars else None}
        result.append({"row": row["row"], "cells": values})
    return {"ok": True, "file": file, "sheet": sheet, "rows": result, "next_row": rows[limit]["row"] if len(rows) > limit else None}


def relations(db, table, target, candidates, limit, offset, max_hops):
    table = resolve(db, table)
    target = resolve(db, target) if target else None
    allowed = ("documented", "candidate") if candidates else ("documented",)
    placeholders = ",".join("?" for _ in allowed)
    adjacency_cache = {}

    def adjacent(name):
        if name not in adjacency_cache:
            adjacency_cache[name] = [
                json.loads(r[0])
                for r in db.execute(
                    "SELECT payload FROM relations WHERE (left_table=? OR right_table=?) AND status IN ({}) ORDER BY status,id".format(placeholders),
                    [name, name] + list(allowed),
                )
            ]
        return adjacency_cache[name]

    if not target:
        entries = adjacent(table)
        return {"ok": True, "table": table, "total": len(entries), "next_offset": offset + limit if len(entries) > offset + limit else None, "relations": entries[offset:offset + limit], "database_verified": False}
    if table == target:
        return {
            "ok": True, "table": table, "target": target, "max_hops": max_hops,
            "paths": [{"tables": [table], "edges": [], "status": "same_table", "database_verified": False}],
            "next_offset": None, "search_limited": False, "explored_states": 1,
            "status": "起终点为同一表，返回零边路径，无需推断关联",
            "warning": "图可达不保证组合后满足业务粒度；documented 只表示文档支持，不是实库验证。",
        }
    queue = deque([(table, [], {table})])
    paths = []
    explored_states = 1
    search_limited = False
    path_limit = offset + limit + 1
    while queue and len(paths) < path_limit and not search_limited:
        name, edges, seen = queue.popleft()
        if len(edges) >= max_hops:
            continue
        for edge in adjacent(name):
            if not edge.get("path_eligible", True):
                continue
            other = edge["right"]["table"] if edge["left"]["table"] == name else edge["left"]["table"]
            if other in seen:
                continue
            if explored_states >= MAX_EXPLORED_STATES:
                search_limited = True
                break
            explored_states += 1
            extended = edges + [edge]
            if other == target:
                names = [table]
                for item in extended:
                    names.append(item["right"]["table"] if item["left"]["table"] == names[-1] else item["left"]["table"])
                paths.append({
                    "tables": names, "edges": extended,
                    "status": "candidate" if any(e["status"] == "candidate" for e in extended) else "documented",
                    "database_verified": False,
                })
                if len(paths) >= path_limit:
                    break
            elif len(extended) < max_hops:
                queue.append((other, extended, seen | {other}))
    status = "找到文档支持或候选路径，逐条核对条件" if paths else ("搜索达到状态上限，尚未找到路径；不表示不存在路径" if search_limited else "当前索引无符合证据等级的路径；不编造关联，可用 --include-candidates 查看待验证路径")
    return {
        "ok": True, "table": table, "target": target, "max_hops": max_hops,
        "paths": paths[offset:offset + limit], "next_offset": offset + limit if len(paths) > offset + limit else None,
        "search_limited": search_limited, "explored_states": explored_states,
        "status": status, "warning": "图可达不保证组合后满足业务粒度；documented 只表示文档支持，不是实库验证。",
    }


def main():
    parser = argparse.ArgumentParser(description="按需检索朝阳永续附件字典，不读取完整原文到上下文")
    parser.add_argument("--db", type=Path, default=ROOT / "assets/dictionary.sqlite")
    parser.add_argument("--budget", type=int, default=14000)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("stats")
    p = sub.add_parser("issues"); p.add_argument("--table")
    p = sub.add_parser("search"); p.add_argument("query"); p.add_argument("--category")
    p = sub.add_parser("fields"); p.add_argument("query"); p.add_argument("--category")
    p = sub.add_parser("describe"); p.add_argument("table"); p.add_argument("--fields", default=""); p.add_argument("--match"); p.add_argument("--with-notes", action="store_true"); p.add_argument("--variant", type=int, default=0)
    p = sub.add_parser("source"); p.add_argument("--file", required=True); p.add_argument("--sheet", required=True); p.add_argument("--row", type=int, required=True); p.add_argument("--column"); p.add_argument("--char-offset", type=int, default=0); p.add_argument("--max-chars", type=int, default=2000)
    p = sub.add_parser("joins"); p.add_argument("table"); p.add_argument("--to"); p.add_argument("--include-candidates", action="store_true"); p.add_argument("--max-hops", type=int, default=3)
    for name, p in sub.choices.items():
        if name != "stats":
            p.add_argument("--limit", type=int, default=5 if name in ("search", "joins", "source") else 12)
            p.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    if not 1000 <= args.budget <= 30000:
        raise ValueError("budget 必须在 1000 到 30000 字符间")
    if args.command != "stats" and (not 1 <= args.limit <= 30 or args.offset < 0):
        raise ValueError("limit 必须在1到30，offset不得为负")
    if args.command == "describe" and args.variant < 0:
        raise ValueError("variant不得为负")
    if args.command == "source" and (args.row < 1 or args.char_offset < 0 or not 1 <= args.max_chars <= 4000):
        raise ValueError("来源行号、字符偏移或长度无效")
    if args.command == "joins" and not 1 <= args.max_hops <= 4:
        raise ValueError("max-hops 必须在1到4")
    with connect(args.db) as db:
        if args.command == "stats":
            m = manifest(db)
            result = {"ok": True, **{k: v for k, v in m.items() if k != "issues"}, "issue_counts": dict(Counter(i["kind"] for i in m["issues"])), "issues_preview": m["issues"][:8]}
        elif args.command == "issues":
            entries = manifest(db)["issues"]
            if args.table:
                table = resolve(db, args.table)
                entries = [i for i in entries if i.get("table") == table]
            result = {"ok": True, "total": len(entries), "issues": entries[args.offset:args.offset + args.limit], "next_offset": args.offset + args.limit if len(entries) > args.offset + args.limit else None}
        elif args.command == "search":
            if len(args.query) > 300:
                raise ValueError("请将业务问题缩短到300字符以内")
            result = search(db, args.query, args.limit, args.offset, args.category)
        elif args.command == "fields":
            if len(args.query) > 300:
                raise ValueError("请将业务问题缩短到300字符以内")
            result = search_fields(db, args.query, args.limit, args.offset, args.category)
        elif args.command == "describe":
            result = describe(db, args.table, args.fields, args.offset, args.limit, args.variant, args.match, args.with_notes)
        elif args.command == "source":
            result = read_source(db, args.file, args.sheet, args.row, args.limit, args.column, args.char_offset, args.max_chars)
        else:
            result = relations(db, args.table, args.to, args.include_candidates, args.limit, args.offset, args.max_hops)
    output = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    if len(output) > args.budget:
        result = {"ok": False, "error": "结果超过输出预算，未输出截断 JSON", "characters": len(output), "budget": args.budget, "retry": "减小 --limit，按 --offset 分页；source 指定 --column 并减小 --max-chars；describe 指定 --fields 或 --match；必要时将 --budget 调高但不超过30000"}
        output = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    print(output)
    if not result.get("ok", True):
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(1)
