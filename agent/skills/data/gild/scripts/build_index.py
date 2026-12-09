"""Build a lossless, source-cited index of the supplied Juyuan export."""

import argparse
import hashlib
import json
import os
import posixpath
import re
import sqlite3
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from xlsx_reader import NS, REL_ID

ROOT = Path(__file__).resolve().parents[1]
IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SQL_TYPE = re.compile(
    r"^(?:bigint|int|integer|smallint|tinyint|bit|decimal|numeric|money|smallmoney|"
    r"float|real|date|datetime|datetime2|smalldatetime|datetimeoffset|time|char|"
    r"varchar|nchar|nvarchar|text|ntext|binary|varbinary|image|timestamp|rowversion|"
    r"uniqueidentifier|xml|sql_variant)(?:\s*\([^\r\n]*\))?$", re.I
)
HELP_FILE = "juyuan-help.json"
HELP_SHEET = "公共表和字段约定"
CATEGORY_BASIS = "仅按表英文名的前缀派生检索分类，不代表实际数据库或库授权"
EXPORTED_BASIS = "用户导出字典的主表字段段；与从表描述同名时实际存储位置存在冲突，未验证实库结构"
DERIVED_BASIS = "官方从表通用约定推导，非独立导出的实库表结构"
SCOPE = "用户账号离线导出；非聚源全部产品，授权及实库版本另核对"


def norm(text):
    return re.sub(r"\s+", "", text).lower()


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
    return {"file": file, "sheet": sheet, "row_start": start,
            "row_end": start if end is None else end}


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def category_for(name):
    prefix, separator, _ = name.partition("_")
    if not separator:
        return "无前缀（不推断业务分类）"
    labels = {"MF": "基金", "HK": "港股", "NQ": "三板", "QT": "行情",
              "US": "美股", "Bond": "债券", "Index": "指数", "Fut": "期货",
              "Opt": "期权", "LC": "上市公司", "DZ": "大主板/含科创板",
              "MT": "融资融券", "CT": "系统常量", "PIT": "点时财务"}
    label = next((v for k, v in labels.items() if k.lower() == prefix.lower()), None)
    return prefix + ("（" + label + "）" if label else "系列")


def identifier(raw_name, kind, location, issues):
    lookup = re.sub(r"\s+", "", raw_name)
    if not IDENTIFIER.fullmatch(lookup):
        raise ValueError("无法识别{}标识符：{} / 第{}行".format(
            kind, location["sheet"], location["row_start"]))
    if raw_name != lookup:
        issues.append({"kind": "table_name_normalized" if kind == "表" else "field_name_normalized",
                       "raw_name": raw_name, "lookup_name": lookup.lower() if kind == "表" else lookup,
                       "source": location,
                       "status": "空白仅为检索规范化；原拼写已保留，执行SQL前核对，不自动修复实库标识符"})
    return lookup.lower() if kind == "表" else lookup


def parse_sheet(file, sheet):
    """Return the GoGoal card interface, plus explicitly separated slave descriptors."""
    rows = sorted(sheet["rows"], key=lambda r: r["row"])
    title = next((r for r in rows if r["cells"].get("C", "").strip() == "表英文名"), None)
    header = next((r for r in rows if r["cells"].get("B", "").strip() == "列名"
                   and r["cells"].get("D", "").strip() == "类型"), None)
    if title is None or header is None:
        raise ValueError("缺少聚源表名称或物理字段表头：" + sheet["name"])
    issues = []
    location = source(file, sheet["name"], title["row"])
    first = title["cells"]
    raw_name = first.get("D", "")
    name = identifier(raw_name, "表", location, issues)
    metadata = {}
    allowed = {"版本号", "表类型", "销售状态", "数据条数", "表数据更新频率",
               "占用空间(MB)", "业务唯一性", "最后修改日期", "说明"}
    for row in rows:
        if row["row"] >= header["row"]:
            break
        cells = row["cells"]
        for key_col, value_col in (("A", "B"), ("C", "D"), ("E", "F"), ("G", "H")):
            key = cells.get(key_col, "").strip()
            if key in allowed:
                metadata[key] = {"text": cells.get(value_col, ""),
                                 "source": source(file, sheet["name"], row["row"])}
    fields, slave_fields, notes, slave_headers = [], [], [], []
    mode = "physical"
    for row in rows:
        if row["row"] <= header["row"]:
            continue
        cells = row["cells"]
        raw_field = cells.get("B", "")
        column_type = cells.get("D", "")
        if raw_field.strip() == "列名":
            if column_type.strip() == "类别":
                mode = "slave"
                slave_headers.append(source(file, sheet["name"], row["row"]))
            elif column_type.strip() != "类型":
                issues.append({"kind": "unrecognized_field_header",
                               "source": source(file, sheet["name"], row["row"])})
            continue
        if not raw_field.strip():
            if column_type.strip() and SQL_TYPE.fullmatch(column_type.strip()):
                issues.append({"kind": "typed_row_missing_identifier",
                               "source": source(file, sheet["name"], row["row"])})
            continue
        if not column_type.strip() and mode == "physical":
            continue
        field_source = source(file, sheet["name"], row["row"])
        field_name = identifier(raw_field, "字段", field_source, issues)
        remark = cells.get("G", "")
        field = {"name": field_name, "raw_name": raw_field, "label": cells.get("C", ""),
                 "type": column_type if mode == "physical" else "", "length": "",
                 "nullable": cells.get("E", ""), "value_rate": cells.get("F", ""),
                 "comment": remark, "explanation_ref": "",
                 "field_status": cells.get("H", ""), "source": field_source, "note_ids": []}
        if remark:
            note_id = field_name + ":" + str(row["row"])
            field["note_ids"].append(note_id)
            notes.append({"id": note_id, "source": dict(field_source),
                          "row_count": 1, "preview": remark[:180]})
        if mode == "physical":
            fields.append(field)
        else:
            raw_type_code = cells.get("A", "")
            match = re.fullmatch(r"([0-9]+)(?:\.0+)?", raw_type_code.strip())
            type_code = int(match.group(1)) if match else None
            raw_category = column_type
            missing_category = not raw_category.strip() or bool(SQL_TYPE.fullmatch(raw_category.strip()))
            field.update({"storage": "slave", "type_code": type_code,
                          "raw_type_code": raw_type_code, "raw_category": raw_category,
                          "category": None if missing_category else raw_category,
                          "category_available": not missing_category,
                          "export_type": raw_category if SQL_TYPE.fullmatch(raw_category.strip()) else "",
                          "actual_type": None})
            if missing_category:
                issues.append({"kind": "missing_slave_category", "field": field_name,
                               "type_code": type_code, "raw_category": raw_category,
                               "source": field_source,
                               "status": "类别列导出为SQL类型或空白，实际关联类别缺失；不可据此推断关联"})
            if type_code is None:
                issues.append({"kind": "invalid_slave_type_code", "field": field_name,
                               "raw_type_code": raw_type_code, "source": field_source})
            slave_fields.append(field)
    if slave_headers and not slave_fields:
        issues.append({"kind": "empty_slave_header", "source": slave_headers[0], "status": "存在从表表头但未导出字段映射，不能推断TypeCode含义"})
    physical_names = {f["name"].lower() for f in fields}
    for field in slave_fields:
        if field["name"].lower() in physical_names:
            issues.append({"kind": "slave_physical_name_conflict", "field": field["name"],
                           "source": field["source"],
                           "physical_sources": [f["source"] for f in fields
                                                if f["name"].lower() == field["name"].lower()],
                           "status": "主表物理列表与从表逻辑描述同名；两者分别保留，实际存储位置须核对"})
    for collection, kind in ((fields, "duplicate_field_names"),
                             (slave_fields, "duplicate_slave_field_names")):
        duplicates = [n for n, count in Counter(f["name"].lower() for f in collection).items() if count > 1]
        if duplicates:
            issues.append({"kind": kind, "fields": duplicates, "source": location})
    if not fields:
        raise ValueError("物理字段为空：" + sheet["name"])
    return {"name": name, "raw_name": raw_name, "label": first.get("B", sheet["name"]),
            "category": category_for(re.sub(r"\s+", "", raw_name)),
            "category_basis": CATEGORY_BASIS, "metadata": metadata,
            "fields": fields, "slave_fields": slave_fields, "slave_headers": slave_headers,
            "notes": notes, "issues": issues, "source": location,
            "nonstandard": "定制表" in metadata.get("表类型", {}).get("text", ""),
            "derived": False, "schema_basis": EXPORTED_BASIS, "database_verified": False}


def lossless_workbook(path):
    """Single-pass lossless reader preserving untrimmed text and empty XML cells for citations."""
    cell_digits = re.compile(r"\d+$")
    m_row = "{" + NS["m"] + "}row"
    m_c = "{" + NS["m"] + "}c"
    m_v = "{" + NS["m"] + "}v"
    m_t = "{" + NS["m"] + "}t"
    m_sheet_data = "{" + NS["m"] + "}sheetData"
    with zipfile.ZipFile(path) as archive:
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared = ["".join(t.text or "" for t in item.iter(m_t))
                      for item in ET.fromstring(archive.read("xl/sharedStrings.xml"))]
        targets = {item.attrib["Id"]: item.attrib["Target"]
                   for item in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))}
        workbook_sheets = ET.fromstring(archive.read("xl/workbook.xml")).findall("m:sheets/m:sheet", NS)
        for descriptor in workbook_sheets:
            target = targets[descriptor.attrib[REL_ID]]
            member = target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/" + target)
            tree = ET.fromstring(archive.read(member))
            sheet_data = tree.find(m_sheet_data)
            rows = []
            if sheet_data is not None:
                for row in sheet_data.findall(m_row):
                    cells = {}
                    for cell in row.findall(m_c):
                        ctype = cell.attrib.get("t")
                        if ctype == "inlineStr":
                            text = "".join(t.text or "" for t in cell.iter(m_t))
                        else:
                            value = cell.find(m_v)
                            text = (value.text or "") if value is not None else ""
                            if ctype == "s" and text:
                                text = shared[int(text)]
                        cells[cell_digits.sub("", cell.attrib["r"])] = text
                    if cells:
                        rows.append({"row": int(row.attrib["r"]), "cells": cells})
            yield {"name": descriptor.attrib["name"], "rows": rows}


def verify_physical_fields(sheet, card):
    """Independently compare every typed source row, including rows after groups."""
    main_header = next(r["row"] for r in sheet["rows"]
                       if r["cells"].get("B", "").strip() == "列名"
                       and r["cells"].get("D", "").strip() == "类型")
    slave_start = min((r["row"] for r in sheet["rows"]
                       if r["row"] > main_header and r["cells"].get("B", "").strip() == "列名"
                       and r["cells"].get("D", "").strip() == "类别"), default=float("inf"))
    expected = Counter((r["row"], r["cells"].get("B", ""), r["cells"].get("D", ""))
                       for r in sheet["rows"] if main_header < r["row"] < slave_start
                       and SQL_TYPE.fullmatch(r["cells"].get("D", "").strip()))
    actual = Counter((f["source"]["row_start"], f["raw_name"], f["type"]) for f in card["fields"])
    if actual != expected:
        raise ValueError("物理字段与类型源行不一致：{}（源{}，解析{}）".format(
            sheet["name"], sum(expected.values()), len(card["fields"])))
    card["physical_field_count"] = len(card["fields"])
    card["physical_field_count_verified"] = True
    return sum(expected.values())


def help_source(row):
    return source(HELP_FILE, HELP_SHEET, row)


def help_rows(help_doc):
    sections = help_doc.get("sections")
    if not isinstance(sections, list):
        raise ValueError("官方帮助缺少 sections 行列表")
    result = {}
    for section in sections:
        row, text = section.get("row"), section.get("text")
        if isinstance(row, bool) or not isinstance(row, int) or row < 1 or not isinstance(text, str) or row in result:
            raise ValueError("官方帮助行号或文本无效")
        result[row] = text
    return result


def derive_slave_card(card, help_doc):
    if not card["slave_headers"]:
        raise ValueError("没有从表表头，不能推导从表")
    rows = help_rows(help_doc)
    convention_row = next((r for r, text in rows.items()
                           if "主表名称" in text and "_SE" in text), None)
    unique_row = next((r for r, text in rows.items()
                      if "业务唯一性" in text and "TypeCode" in text and "Code" in text), None)
    mapping_row = next((r for r, text in rows.items()
                       if "从表序号(TypeCode)" in text and "类别" in text), None)
    if None in (convention_row, unique_row, mapping_row):
        raise ValueError("官方帮助缺少从表命名、唯一性或映射约定")
    fields = []
    for name in ("ID", "TypeCode", "Code"):
        candidates = []
        for row, text in rows.items():
            if row <= unique_row or not text.lstrip().startswith("|"):
                continue
            cells = [c.strip() for c in text.strip().strip("|").split("|")]
            if len(cells) == 4 and cells[0] == name and SQL_TYPE.fullmatch(cells[2]):
                candidates.append((row, cells))
        if len(candidates) != 1:
            raise ValueError("官方帮助从表字段类型不明确：" + name)
        row, cells = candidates[0]
        comment = {"ID": "主表ID；通过官方从表约定关联主表ID",
                   "TypeCode": "从表序号；逻辑字段映射见元数据从表字段映射",
                   "Code": "相关编码；实际类别关联信息缺失时不得推断目标表"}[name]
        fields.append({"name": name, "raw_name": name, "label": cells[1], "type": cells[2],
                       "length": "", "nullable": cells[3], "value_rate": "", "comment": comment,
                       "explanation_ref": "", "field_status": "", "source": help_source(row), "note_ids": [],
                       "derived": True, "actual_type": None,
                       "type_basis": "官方帮助通用约定；该从表实际字段类型未独立导出"})
    mappings = [{"type_code": f["type_code"], "raw_type_code": f["raw_type_code"],
                 "name": f["name"], "raw_name": f["raw_name"], "label": f["label"],
                 "category": f["category"], "raw_category": f["raw_category"],
                 "category_available": f["category_available"], "source": f["source"],
                 "convention_source": help_source(mapping_row)} for f in card["slave_fields"]]
    mapping_text = "\n".join("TypeCode={} → {}（{}）；{}".format(
        f["type_code"] if f["type_code"] is not None else f["raw_type_code"], f["raw_name"], f["label"],
        f["category"] if f["category_available"] else "实际类别未导出") for f in mappings)
    metadata = {"说明": {"text": DERIVED_BASIS + "。" + rows[convention_row],
                         "source": help_source(convention_row)},
                "业务唯一性": {"text": "ID,TypeCode,Code", "source": help_source(unique_row)},
                "从表字段映射": {"text": mapping_text, "source": card["slave_headers"][0],
                                 "mappings": mappings, "convention_source": help_source(mapping_row)}}
    for key in ("销售状态", "表类型", "版本号", "最后修改日期", "表数据更新频率"):
        if key in card["metadata"]:
            metadata[key] = dict(card["metadata"][key], inherited_from_main=True)
    return {"name": card["name"] + "_se", "raw_name": card["raw_name"] + "_SE",
            "label": card["label"] + "（从表，官方约定推导）", "category": card["category"],
            "category_basis": CATEGORY_BASIS, "metadata": metadata,
            "fields": fields, "slave_fields": [], "slave_headers": [], "type_code_mapping": mappings,
            "notes": [], "issues": [], "source": dict(card["slave_headers"][0]),
            "schema_sources": [help_source(convention_row), help_source(unique_row), help_source(mapping_row)],
            "main_table": card["name"], "nonstandard": card["nonstandard"], "derived": True,
            "schema_basis": DERIVED_BASIS, "database_verified": False}


SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE cards(name TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE raw(file TEXT, sheet TEXT, row INTEGER, cells TEXT, PRIMARY KEY(file,sheet,row)) WITHOUT ROWID;
CREATE TABLE docs(id INTEGER PRIMARY KEY, name TEXT, label TEXT, category TEXT, nonstandard INTEGER, table_type TEXT, sales_status TEXT, unique_key TEXT, fields TEXT, source TEXT);
CREATE TABLE terms(term TEXT PRIMARY KEY, df INTEGER NOT NULL) WITHOUT ROWID;
CREATE TABLE postings(term TEXT, doc_id INTEGER, weight REAL, PRIMARY KEY(term,doc_id)) WITHOUT ROWID;
CREATE TABLE relations(id TEXT PRIMARY KEY, left_table TEXT, right_table TEXT, status TEXT, payload TEXT);
CREATE INDEX relations_left ON relations(left_table);
CREATE INDEX relations_right ON relations(right_table);
"""


def validate_relations(db, cards, relations):
    seen = set()
    for relation in relations:
        relation_id = relation.get("id")
        if not isinstance(relation_id, str) or not relation_id or relation_id in seen:
            raise ValueError("关联ID缺失或重复")
        seen.add(relation_id)
        left, right = relation["left"], relation["right"]
        for side in (left, right):
            table = side["table"].lower()
            if table not in cards or not cards[table]:
                raise ValueError("关联表不存在：" + relation_id)
            requested = side["fields"]
            if not isinstance(requested, list) or not requested or not all(isinstance(f, str) and f for f in requested):
                raise ValueError("关联字段列表无效：" + relation_id)
            for variant in cards[table]:
                available = {f["name"].lower() for f in variant["fields"]}
                if not all(f.lower() in available for f in requested):
                    raise ValueError("关联字段并非存在于全部表版本：" + relation_id)
            side["table"] = table
        if len(left["fields"]) != len(right["fields"]):
            raise ValueError("关联左右字段数量不一致：" + relation_id)
        if not isinstance(relation.get("status"), str) or not relation["status"]:
            raise ValueError("关联证据状态缺失：" + relation_id)
        evidence_list = relation.get("evidence")
        if not isinstance(evidence_list, list) or not evidence_list:
            raise ValueError("关联证据缺失：" + relation_id)
        for evidence in evidence_list:
            quote = evidence.get("quote")
            if not isinstance(quote, str) or not quote.strip():
                raise ValueError("关联证据引文为空：" + relation_id)
            row_number = evidence.get("row")
            if isinstance(row_number, bool) or not isinstance(row_number, int) or row_number < 1:
                raise ValueError("关联证据行号无效：" + relation_id)
            row = db.execute("SELECT cells FROM raw WHERE file=? AND sheet=? AND row=?",
                             (evidence["file"], evidence["sheet"], row_number)).fetchone()
            if row is None or quote not in " ".join(json.loads(row[0]).values()):
                raise ValueError("关联证据不匹配完整原文：" + relation_id)


def write_cards(db, cards, issues):
    term_df = Counter()
    for doc_id, (name, variants) in enumerate(sorted(cards.items()), 1):
        card = variants[0]
        if len(variants) > 1:
            signatures = [dumps([{k: v for k, v in f.items() if k not in ("source", "note_ids")}
                                 for f in c["fields"]]) for c in variants]
            issues.append({"kind": "duplicate_table", "table": name,
                           "same_fields": len(set(signatures)) == 1,
                           "sources": [v["source"] for v in variants]})
        stored_variants = [dict(v, notes=[]) for v in variants]
        db.execute("INSERT INTO cards VALUES (?,?)", (name, dumps(stored_variants)))
        active_fields = [f for v in variants for f in v["fields"] if f.get("field_status") != "废弃"]
        deprecated_fields = [f for v in variants for f in v["fields"] if f.get("field_status") == "废弃"]
        virtual_descriptors = [{"name": f["name"], "label": f["label"], "type": f.get("export_type", ""),
                                "comment": f["comment"][:240], "source": f["source"],
                                "storage": "slave", "field_status": f.get("field_status", "")}
                               for v in variants for f in v["slave_fields"]]
        heading = " ".join([name] + [v["raw_name"] + " " + v["label"] for v in variants])
        summary = " ".join(v["metadata"].get("说明", {}).get("text", "") for v in variants)
        active_names = " ".join(f["name"] for f in active_fields)
        active_labels = " ".join(f["label"] for f in active_fields)
        active_comments = " ".join(f["comment"] for f in active_fields)
        virtual_text = " ".join(f["name"] + " " + f["label"] for f in virtual_descriptors)
        deprecated_text = " ".join(f["name"] + " " + f["label"] + " " + f["comment"] for f in deprecated_fields)
        weights = Counter()
        for text, weight, trigrams in (
            (heading, 12.0, True),
            (summary, 3.5, True),
            (active_names, 4.0, False),
            (active_labels, 2.5, True),
            (virtual_text, 2.0, False),
            (active_comments, 1.0, False),
            (deprecated_text, 0.25, False),
        ):
            if not text:
                continue
            for term in set(tokens(text, include_trigrams=trigrams)):
                weights[term] += weight
        for t in weights:
            term_df[t] += 1
        db.executemany("INSERT INTO postings VALUES (?,?,?)", [(t, doc_id, w) for t, w in sorted(weights.items())])
        compact_fields = [
            {
                "name": f["name"], "label": f["label"], "type": f.get("type", ""),
                "comment": f.get("comment", "")[:140], "source": f["source"],
                **({"field_status": f["field_status"]} if f.get("field_status") else {}),
            }
            for v in variants for f in v["fields"]
        ] + [
            {
                "name": f["name"], "label": f["label"], "type": f.get("type", ""),
                "comment": f.get("comment", "")[:140], "source": f["source"],
                "storage": "slave",
                **({"field_status": f["field_status"]} if f.get("field_status") else {}),
            }
            for f in virtual_descriptors
        ]
        table_type = card["metadata"].get("表类型", {}).get("text", "")
        sales_status = card["metadata"].get("销售状态", {}).get("text", "")
        unique_key = card["metadata"].get("业务唯一性", {}).get("text", "")
        db.execute(
            "INSERT INTO docs VALUES (?,?,?,?,?,?,?,?,?,?)",
            (doc_id, name, card["label"], card["category"], int(card["nonstandard"]),
             table_type, sales_status, unique_key, dumps(compact_fields), dumps(card["source"])),
        )
    db.executemany("INSERT INTO terms VALUES (?,?)", sorted(term_df.items()))


def file_info(path, sheets=None):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    result = {"file": path.name, "sha256": digest.hexdigest(), "bytes": path.stat().st_size}
    if sheets is not None:
        result["sheets"] = sheets
    return result


def build(sources, output, source_date="2026-12-08"):
    source_date = date.fromisoformat(source_date).isoformat()
    sources, output = Path(sources), Path(output)
    if not sources.is_dir() or not output.parent.is_dir():
        raise ValueError("输入目录或输出父目录不存在")
    if os.path.lexists(output):
        raise ValueError("输出已存在；使用 --output 指定新文件，绝不覆盖已有索引")
    workbook_path, help_path = sources / "DataDictionary.xlsx", sources / HELP_FILE
    if not workbook_path.is_file() or not help_path.is_file():
        raise ValueError("输入目录缺少 DataDictionary.xlsx 或 juyuan-help.json")
    help_doc = json.loads(help_path.read_text(encoding="utf-8"))
    sections = help_rows(help_doc)
    from relation_rules import build_relations

    cards, exported, derived, issues, raw = {}, [], [], [], []
    typed_source_count = 0
    for sheet in lossless_workbook(workbook_path):
        raw.extend((workbook_path.name, sheet["name"], r["row"], dumps(r["cells"])) for r in sheet["rows"])
        card = parse_sheet(workbook_path.name, sheet)
        typed_source_count += verify_physical_fields(sheet, card)
        exported.append(card)
        cards.setdefault(card["name"], []).append(card)
        issues.extend(dict(issue, table=card["name"]) for issue in card["issues"])
    if not exported:
        raise ValueError("导出文件没有可解析的表")
    for card in exported:
        if card["slave_headers"]:
            slave_card = derive_slave_card(card, help_doc)
            if slave_card["name"] in cards and any(not v["derived"] for v in cards[slave_card["name"]]):
                raise ValueError("推导从表与独立导出表冲突：" + slave_card["raw_name"])
            derived.append(slave_card)
            cards.setdefault(slave_card["name"], []).append(slave_card)
    physical_count = sum(len(c["fields"]) for c in exported)
    if physical_count != typed_source_count:
        raise ValueError("全量物理字段计数与类型源行不一致")
    raw.extend((HELP_FILE, HELP_SHEET, row, dumps({"A": text})) for row, text in sorted(sections.items()))
    files = [file_info(workbook_path, len(exported)), file_info(help_path)]
    relations = build_relations(cards, issues, help_doc)
    if not isinstance(relations, list):
        raise ValueError("关联构建器必须返回关联列表")
    db, temp_path = None, None
    try:
        descriptor, temporary = tempfile.mkstemp(prefix=".juyuan-index-", suffix=".sqlite", dir=str(output.parent))
        temp_path = Path(temporary)
        os.close(descriptor)
        db = sqlite3.connect(str(temp_path))
        db.execute("PRAGMA page_size=8192")
        db.execute("PRAGMA journal_mode=MEMORY")
        db.executescript(SCHEMA)
        db.executemany("INSERT INTO raw VALUES (?,?,?,?)", raw)
        validate_relations(db, cards, relations)
        write_cards(db, cards, issues)
        for relation in relations:
            db.execute("INSERT INTO relations VALUES (?,?,?,?,?)",
                       (relation["id"], relation["left"]["table"], relation["right"]["table"],
                        relation["status"], dumps(relation)))
        relation_status_counts = dict(Counter(r["status"] for r in relations))
        manifest = {"schema_version": 2, "provider": "聚源", "dialect": "SQL Server",
                    "source_date": source_date, "scope": SCOPE, "coverage": SCOPE,
                    "category_basis": CATEGORY_BASIS, "database_verified": False,
                    "built_at": datetime.now(timezone.utc).isoformat(),
                    "source_version": "各表导出版本及最后修改日期见元数据；不代表当前实库版本",
                    "files": files, "exported_table_count": len(exported), "derived_table_count": len(derived),
                    "table_count": len(cards), "table_variants": sum(len(v) for v in cards.values()),
                    "physical_field_count": physical_count,
                    "field_count": sum(len(c["fields"]) for c in exported + derived),
                    "derived_field_count": sum(len(c["fields"]) for c in derived),
                    "virtual_field_count": sum(len(c["slave_fields"]) for c in exported),
                    "typed_source_physical_field_count": typed_source_count,
                    "physical_field_count_verified": True,
                    "field_count_basis": "field_count为导出物理字段与推导从表字段之和；virtual_field_count单列不计入",
                    "raw_rows": len(raw), "relation_count": len(relations),
                    "status_counts": relation_status_counts, "relation_status_counts": relation_status_counts,
                    "sales_status_counts": dict(Counter(c["metadata"].get("销售状态", {}).get("text", "") for c in exported)),
                    "table_type_counts": dict(Counter(c["metadata"].get("表类型", {}).get("text", "") for c in exported)),
                    "field_status_counts": dict(Counter(f["field_status"] for c in exported for f in c["fields"] if f["field_status"])),
                    "nonstandard_table_count": sum(c["nonstandard"] for c in exported), "issues": issues}
        db.execute("INSERT INTO meta VALUES (?,?)", ("manifest", dumps(manifest)))
        db.commit()
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite完整性校验失败")
        db.close()
        db = None
        with temp_path.open("rb") as stream:
            os.fsync(stream.fileno())
        os.link(temp_path, output)
        return manifest
    finally:
        try:
            if db is not None:
                db.close()
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("命令行参数无效")


def main():
    parser = JsonArgumentParser(description="从聚源离线导出和官方公共约定构建可追溯索引")
    parser.add_argument("--sources", type=Path, default=ROOT / "assets/sources")
    parser.add_argument("--output", type=Path, default=ROOT / "assets/dictionary.sqlite")
    parser.add_argument("--source-date", default="2026-12-08")
    args = parser.parse_args()
    try:
        manifest = build(args.sources, args.output, args.source_date)
    except Exception as exc:
        error = str(exc) if isinstance(exc, ValueError) else "构建失败（{}）；检查源文件、输出权限和 relation_rules.py".format(type(exc).__name__)
        print(dumps({"ok": False, "error": error}))
        return 1
    print(dumps({"ok": True, "output": args.output.name,
                 **{k: manifest[k] for k in ("table_count", "exported_table_count", "derived_table_count",
                                             "table_variants", "physical_field_count", "field_count",
                                             "virtual_field_count", "raw_rows", "relation_count")},
                 "issues": len(manifest["issues"])}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(dumps({"ok": False, "error": "构建失败（{}）".format(type(exc).__name__)}))
        raise SystemExit(1)
