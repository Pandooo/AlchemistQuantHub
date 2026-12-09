import argparse
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from xlsx_reader import read_workbook

ROOT = Path(__file__).resolve().parents[1]
IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
NOTE = re.compile(r"^说明\s*[:：]?\s*(\d+)\s*[:：]?\s*(?:返回顶部)?\s*$")


def norm(text):
    return re.sub(r"\s+", "", text).lower()


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def tokens(text, include_trigrams=True):
    result = []
    sizes = (2, 3) if include_trigrams else (2,)
    for part in re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]+", text.lower()):
        if re.search(r"[\u3400-\u9fff]", part):
            if len(part) == 1:
                result.append(part)
            for size in sizes:
                result.extend(part[i:i + size] for i in range(len(part) - size + 1))
        else:
            result.append(part)
    return result


def source(file, sheet, start, end=None):
    return {"file": file, "sheet": sheet, "row_start": start, "row_end": end or start}


def parse_sheet(file, sheet):
    rows = sheet["rows"]
    title_row = next((r for r in rows[:8] if r["cells"].get("C") == "英文名称"), rows[0])
    first = title_row["cells"]
    raw_name = first.get("D", "")
    name = norm(raw_name)
    if not IDENTIFIER.fullmatch(name):
        raise ValueError("无法识别正文表名: {} / {}".format(file, sheet["name"]))
    header = next((r for r in rows if r["cells"].get("B") in ("字段名", "新字段名")), None)
    if header is None:
        raise ValueError("缺少字段表头: {} / {}".format(file, sheet["name"]))
    metadata = {}
    for row in rows:
        if row["row"] >= header["row"]:
            break
        key = norm(row["cells"].get("A", ""))
        if key in ("主键", "唯一索引", "说明", "表类型"):
            metadata[key] = {"text": row["cells"].get("B", ""), "source": source(file, sheet["name"], row["row"])}
    fields, notes = [], []
    in_fields, current_note = True, None
    for row in rows:
        if row["row"] <= header["row"]:
            continue
        cells = row["cells"]
        field = cells.get("B", "")
        lookup_field = re.sub(r"\s+", "", field)
        if in_fields and IDENTIFIER.fullmatch(lookup_field) and cells.get("D"):
            fields.append({
                "name": lookup_field, "raw_name": field, "label": cells.get("C", ""), "type": cells.get("D", ""),
                "length": cells.get("E", ""), "comment": cells.get("F", ""),
                "explanation_ref": cells.get("G", ""), "remark": cells.get("H", ""),
                "source": source(file, sheet["name"], row["row"]),
            })
        elif in_fields and "A" not in cells and "B" not in cells and fields:
            for col, key in (("C", "label"), ("F", "comment"), ("G", "explanation_ref"), ("H", "remark")):
                if cells.get(col):
                    fields[-1][key] += "\n" + cells[col]
            fields[-1]["source"]["row_end"] = row["row"]
        else:
            in_fields = False
            match = NOTE.fullmatch(cells.get("A", ""))
            if match:
                current_note = {"id": match.group(1), "rows": [], "source": source(file, sheet["name"], row["row"])}
                notes.append(current_note)
            elif current_note is None:
                current_note = {"id": "unlabelled", "rows": [], "source": source(file, sheet["name"], row["row"])}
                notes.append(current_note)
            if not match:
                current_note["rows"].append(row)
            current_note["source"]["row_end"] = row["row"]
    note_ids = {n["id"] for n in notes}
    issues = []
    if raw_name != name:
        issues.append({"kind": "table_name_normalized", "raw_name": raw_name, "lookup_name": name, "status": "只用于索引查找；执行SQL前核对实际表名", "source": source(file, sheet["name"], title_row["row"])})
    for f in fields:
        if f["name"] != f["raw_name"]:
            issues.append({"kind": "field_name_normalized", "raw_name": f["raw_name"], "lookup_name": f["name"], "source": f["source"], "status": "只用于索引查找；执行SQL前核对实际字段名"})
        f["note_ids"] = re.findall(r"说明\s*[:：]?\s*(\d+)", f["explanation_ref"])
        for note_id in f["note_ids"]:
            if note_id not in note_ids:
                issues.append({"kind": "missing_note", "field": f["name"], "note_id": note_id, "source": f["source"]})
    key = metadata.get("唯一索引", {}).get("text", "")
    names = {f["name"].lower() for f in fields}
    if key and not any(t in key for t in ("无", "NULL", "null")):
        key_fields = re.sub(r"[（(][^）)]*[）)]", "", key)
        missing = [k for k in re.split(r"[,，、\s]+", key_fields.strip()) if k and k.lower() not in names]
        if missing:
            issues.append({"kind": "index_field_missing", "fields": missing, "source": metadata["唯一索引"]["source"]})
    primary = metadata.get("主键", {}).get("text", "")
    primary_fields = re.split(r"[,，、\s]+", primary)
    if primary and all(IDENTIFIER.fullmatch(k) for k in primary_fields):
        missing_primary = [k for k in primary_fields if k.lower() not in names]
        if missing_primary:
            issues.append({"kind": "primary_key_field_missing", "fields": missing_primary, "source": metadata["主键"]["source"]})
    duplicate_notes = [n for n, count in Counter(n["id"] for n in notes).items() if count > 1]
    if duplicate_notes:
        issues.append({"kind": "duplicate_note_ids", "note_ids": duplicate_notes, "status": "原文编号重复，不自动重新编号"})
    duplicates = [n for n, count in Counter(f["name"].lower() for f in fields).items() if count > 1]
    if duplicates:
        issues.append({"kind": "duplicate_field_names", "fields": duplicates})
    return {
        "name": name, "raw_name": raw_name, "label": first.get("B", sheet["name"]), "category": file.split("_")[0],
        "metadata": metadata, "fields": fields, "notes": notes, "issues": issues,
        "source": source(file, sheet["name"], title_row["row"]),
        "nonstandard": "非标准服务" in first.get("B", "") or "非标准服务" in sheet["name"],
    }


def compact_note(note):
    preview = " ".join(note["rows"][0]["cells"].values())[:180] if note["rows"] else ""
    return {"id": note["id"], "source": note["source"], "row_count": len(note["rows"]), "preview": preview}


def main():
    parser = argparse.ArgumentParser(description="从附件副本构建可追溯的朝阳永续离线索引")
    parser.add_argument("--sources", type=Path, default=ROOT / "assets/sources")
    parser.add_argument("--output", type=Path, default=ROOT / "assets/dictionary.sqlite")
    args = parser.parse_args()
    if not args.sources.is_dir() or not args.output.parent.is_dir():
        raise ValueError("输入或输出父目录不存在")
    if os.path.lexists(args.output):
        raise ValueError("输出已存在；使用 --output 指定新文件，避免覆盖索引")
    files, cards, raw, catalog, issues = [], {}, [], [], []
    for path in sorted(args.sources.glob("*.xlsx")):
        sheets = list(read_workbook(path))
        files.append({"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "sheets": len(sheets), "bytes": path.stat().st_size})
        for sheet in sheets:
            raw.extend((path.name, sheet["name"], r["row"], dumps(r["cells"])) for r in sheet["rows"])
        for row in sheets[0]["rows"][1:]:
            entries = [(c, value) for c, value in row["cells"].items() if re.fullmatch(r"[a-z]+\s*_[a-z0-9_]+", value)]
            for col, value in entries:
                catalog.append({"name": value, "source": source(path.name, sheets[0]["name"], row["row"])})
        for sheet in sheets[1:]:
            card = parse_sheet(path.name, sheet)
            cards.setdefault(card["name"].lower(), []).append(card)
            issues.extend(dict(i, table=card["name"]) for i in card["issues"])
    if not files:
        raise ValueError("输入目录没有 xlsx 文件")
    for entry in catalog:
        if entry["name"].lower() not in cards:
            issues.append({"kind": "catalog_name_mismatch", "raw_name": entry["name"], "source": entry["source"], "status": "必须核对正文或实库，不自动改名"})
    db, temp_path = None, None
    try:
        descriptor, temporary = tempfile.mkstemp(prefix=".goal-index-", suffix=".sqlite", dir=str(args.output.parent))
        temp_path = Path(temporary)
        os.close(descriptor)
        db = sqlite3.connect(str(temp_path))
        db.execute("PRAGMA journal_mode=MEMORY")
        db.executescript("""
            CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE cards(name TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE raw(file TEXT, sheet TEXT, row INTEGER, cells TEXT, PRIMARY KEY(file,sheet,row)) WITHOUT ROWID;
            CREATE TABLE docs(id INTEGER PRIMARY KEY, name TEXT, label TEXT, category TEXT, nonstandard INTEGER, unique_key TEXT, fields TEXT, source TEXT);
            CREATE TABLE terms(term TEXT PRIMARY KEY, df INTEGER NOT NULL) WITHOUT ROWID;
            CREATE TABLE postings(term TEXT, doc_id INTEGER, weight REAL, PRIMARY KEY(term,doc_id)) WITHOUT ROWID;
            CREATE TABLE relations(id TEXT PRIMARY KEY, left_table TEXT, right_table TEXT, status TEXT, payload TEXT);
            CREATE INDEX relations_left ON relations(left_table);
            CREATE INDEX relations_right ON relations(right_table);
        """)
        db.executemany("INSERT INTO raw VALUES (?,?,?,?)", raw)
        term_df = Counter()
        for doc_id, (name, variants) in enumerate(sorted(cards.items()), 1):
            card = variants[0]
            if len(variants) > 1:
                signatures = [dumps([{k: v for k, v in f.items() if k != "source"} for f in c["fields"]]) for c in variants]
                issues.append({"kind": "duplicate_table", "table": name, "same_fields": len(set(signatures)) == 1, "sources": [v["source"] for v in variants]})
            heading = name + " " + " ".join(v["raw_name"] + " " + v["label"] for v in variants)
            summary = " ".join(v["metadata"].get("说明", {}).get("text", "") for v in variants)
            field_names = " ".join(f["name"] for v in variants for f in v["fields"])
            field_labels = " ".join(f["label"] for v in variants for f in v["fields"])
            field_comments = " ".join(f["comment"] + " " + f["remark"] for v in variants for f in v["fields"])
            note_text = " ".join(" ".join(r["cells"].values()) for v in variants for n in v["notes"] for r in n["rows"])
            weights = Counter()
            for text, weight, trigrams in (
                (heading, 12.0, True),
                (summary, 3.5, True),
                (field_names, 4.0, False),
                (field_labels, 2.5, True),
                (field_comments, 1.0, False),
                (note_text, 0.2, False),
            ):
                for term in set(tokens(text, include_trigrams=trigrams)):
                    weights[term] += weight
            for t in weights:
                term_df[t] += 1
            db.executemany("INSERT INTO postings VALUES (?,?,?)", [(t, doc_id, w) for t, w in sorted(weights.items())])
            stored_variants = [dict(v, notes=[compact_note(n) for n in v["notes"]]) for v in variants]
            db.execute("INSERT INTO cards VALUES (?,?)", (name, dumps(stored_variants)))
            compact_fields = [{
                "name": f["name"], "label": f["label"], "type": f["type"],
                "comment": (f["comment"] + (" " + f["remark"] if f["remark"] else "")).strip()[:240],
                "source": f["source"],
            } for f in card["fields"]]
            unique_key = card["metadata"].get("唯一索引", {}).get("text", "")
            db.execute(
                "INSERT INTO docs VALUES (?,?,?,?,?,?,?,?)",
                (doc_id, name, card["label"], card["category"], int(card["nonstandard"]), unique_key, dumps(compact_fields), dumps(card["source"])),
            )
        db.executemany("INSERT INTO terms VALUES (?,?)", sorted(term_df.items()))
        relations_path = ROOT / "references/relations.json"
        relations = json.loads(relations_path.read_text(encoding="utf-8")) if relations_path.exists() else []
        for relation in relations:
            left, right = relation["left"], relation["right"]
            for side in (left, right):
                if side["table"] not in cards:
                    raise ValueError("关联表不存在: " + side["table"])
                for variant in cards[side["table"]]:
                    field_names_set = {f["name"].lower() for f in variant["fields"]}
                    if not all(f.lower() in field_names_set for f in side["fields"]):
                        raise ValueError("关联字段不存在: " + relation["id"])
            for evidence in relation["evidence"]:
                row = db.execute("SELECT cells FROM raw WHERE file=? AND sheet=? AND row=?", (evidence["file"], evidence["sheet"], evidence["row"])).fetchone()
                if row is None or evidence["quote"] not in " ".join(json.loads(row[0]).values()):
                    raise ValueError("关联证据不匹配原文: " + relation["id"])
            db.execute("INSERT INTO relations VALUES (?,?,?,?,?)", (relation["id"], left["table"], right["table"], relation["status"], dumps(relation)))
        manifest = {
            "schema_version": 2, "provider": "朝阳永续", "coverage": "附件：盈利预测数据库2.0标准版基础+；包含非标准服务说明不等于具备权限；不是全产品字典",
            "built_at": datetime.now(timezone.utc).isoformat(), "database_verified": False,
            "source_version": "原始文档未统一标版本日期；压缩包内文件时间约2019—2021，仅作线索，不能视为当前实库版本",
            "files": files, "table_count": len(cards), "table_variants": sum(len(v) for v in cards.values()),
            "field_count": sum(len(v[0]["fields"]) for v in cards.values()), "raw_rows": len(raw),
            "relation_count": len(relations),
            "relation_status_counts": dict(Counter(r["status"] for r in relations)),
            "issues": issues,
        }
        db.execute("INSERT INTO meta VALUES (?,?)", ("manifest", dumps(manifest)))
        db.commit()
        check = db.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise ValueError("SQLite完整性校验失败")
        db.close()
        db = None
        with temp_path.open("rb") as stream:
            os.fsync(stream.fileno())
        os.link(temp_path, args.output)
        print(dumps({"ok": True, "output": str(args.output), **{k: manifest[k] for k in ("table_count", "table_variants", "field_count", "raw_rows", "relation_count")}, "issues": len(issues)}))
    finally:
        try:
            if db is not None:
                db.close()
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, KeyError) as exc:
        print(dumps({"ok": False, "error": str(exc)}))
        raise SystemExit(1)
