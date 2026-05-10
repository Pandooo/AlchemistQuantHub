#!/usr/bin/env python3
"""Wind 数据字典浏览器 — 解析本地 PDF 数据字典文件。

从 .source/Wind数据字典/ 目录读取 PDF 文件，提取表结构信息。
每个 PDF 包含：标题、简介元数据、业务主键、字段列表。

用法:
    .venv/bin/python3 skills/wind/scripts/browse_winddict.py list
    .venv/bin/python3 skills/wind/scripts/browse_winddict.py overview --table AShareEODPrices
    .venv/bin/python3 skills/wind/scripts/browse_winddict.py columns --table AShareBalanceSheet
    .venv/bin/python3 skills/wind/scripts/browse_winddict.py search --keyword 净利润
    .venv/bin/python3 skills/wind/scripts/browse_winddict.py extract-all
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pdfplumber

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PDF_DIR = PROJECT_ROOT / ".source" / "Wind数据字典md-csv"
RAW_DIR = PROJECT_ROOT / "skills" / "wind" / "references" / "_raw"


def _ensure_dirs():
    RAW_DIR.mkdir(parents=True, exist_ok=True)


def _list_pdfs() -> list[Path]:
    """扫描 PDF_DIR，返回所有数据字典 PDF 文件。"""
    if not PDF_DIR.exists():
        print(f"[错误] PDF 目录不存在: {PDF_DIR}")
        sys.exit(1)
    return sorted(PDF_DIR.glob("*_数据字典.pdf"))


def _table_name_from_pdf(pdf_path: Path) -> str:
    """从文件名提取表名，如 AShareEODPrices_数据字典.pdf -> AShareEODPrices。"""
    return pdf_path.stem.replace("_数据字典", "")


def _find_pdf(table_name: str) -> Path:
    """根据表名查找 PDF 文件。"""
    pdf_path = PDF_DIR / f"{table_name}_数据字典.pdf"
    if not pdf_path.exists():
        print(f"[错误] 未找到 PDF: {pdf_path}")
        sys.exit(1)
    return pdf_path


def _parse_pdf(pdf_path: Path) -> dict:
    """解析单个 Wind 数据字典 PDF，返回结构化数据。"""
    table_name = _table_name_from_pdf(pdf_path)
    result = {
        "table_name": table_name,
        "title": "",
        "overview": {},
        "primary_key": [],
        "fields": [],
    }

    with pdfplumber.open(pdf_path) as pdf:
        all_text_lines = []
        all_tables = []

        for page in pdf.pages:
            text = page.extract_text() or ""
            all_text_lines.extend(text.split("\n"))
            tables = page.extract_tables() or []
            all_tables.extend(tables)

        # --- 提取标题 ---
        for line in all_text_lines:
            line = line.strip()
            # 标题格式: "中国A股日行情 - AShareEODPrices" 或含表名的行
            if table_name in line and "-" in line:
                result["title"] = line.split("-")[0].strip().lstrip("- ")
                break
            if table_name in line:
                result["title"] = line.replace(table_name, "").strip(" -—")
                break

        # --- 提取业务主键 ---
        for line in all_text_lines:
            line = line.strip()
            if "业务主键" in line:
                # "业务主键：Wind代码,交易日期" 或 "业务主键: ..."
                key_part = re.split(r"[：:]", line, maxsplit=1)
                if len(key_part) == 2:
                    keys = [k.strip() for k in key_part[1].split(",") if k.strip()]
                    if not keys:
                        keys = [k.strip() for k in key_part[1].split("，") if k.strip()]
                    result["primary_key"] = keys
                break

        # --- 提取简介表 (overview) ---
        # 简介表通常是第一个表，包含"所属数据库"等元数据键值对
        overview_keys = {
            "所属数据库", "所属模块", "历史长度", "数据披露频率",
            "年更新记录数", "数据包大小/年", "数据包大小/ 年",
            "数据起始时间", "更新频率",
        }
        for table in all_tables:
            if not table:
                continue
            is_overview = False
            for row in table:
                if not row:
                    continue
                cells = [str(c).strip() if c else "" for c in row]
                for cell in cells:
                    if any(k in cell for k in overview_keys):
                        is_overview = True
                        break
                if is_overview:
                    break

            if is_overview:
                # 解析键值对：行内可能是 [key, value] 或 [key1, value1, key2, value2]
                for row in table:
                    if not row:
                        continue
                    cells = [str(c).strip() if c else "" for c in row]
                    # 过滤空单元格后配对
                    i = 0
                    while i < len(cells) - 1:
                        key = cells[i]
                        val = cells[i + 1]
                        if key and any(k in key for k in overview_keys):
                            result["overview"][key] = val
                            i += 2
                        else:
                            i += 1
                break  # 只取第一个匹配的表

        # --- 提取字段表 (data dictionary) ---
        # 字段表的表头包含: 序号, 字段中文名, 字段名, 字段类型 等
        header_keywords = {"序号", "字段中文名", "字段名", "字段类型"}
        field_rows = []
        header_indices = {}
        found_header = False

        for table in all_tables:
            if not table:
                continue
            for row in table:
                if not row:
                    continue
                cells = [str(c).strip() if c else "" for c in row]

                # 检测表头行
                if not found_header:
                    cells_set = set(cells)
                    if header_keywords.issubset(cells_set):
                        found_header = True
                        for idx, cell in enumerate(cells):
                            header_indices[cell] = idx
                        continue

                # 已找到表头，收集数据行
                if found_header:
                    # 跳过空行或重复表头
                    if not any(cells):
                        continue
                    if "序号" in cells and "字段名" in cells:
                        continue
                    field_rows.append(cells)

        # 解析字段行
        seq_idx = header_indices.get("序号", 0)
        cn_idx = header_indices.get("字段中文名", 1)
        fn_idx = header_indices.get("字段名", 2)
        type_idx = header_indices.get("字段类型", 3)
        enum_idx = header_indices.get("枚举/外部引用", 4)
        fill_idx = header_indices.get("有值率", 5)
        desc_idx = header_indices.get("释义", 6)

        for row in field_rows:
            if len(row) <= fn_idx:
                continue
            seq_val = row[seq_idx] if seq_idx < len(row) else ""
            try:
                seq = int(seq_val)
            except (ValueError, TypeError):
                continue  # 跳过非数据行

            field = {
                "seq": seq,
                "chinese_name": row[cn_idx] if cn_idx < len(row) else "",
                "field_name": row[fn_idx] if fn_idx < len(row) else "",
                "type": row[type_idx] if type_idx < len(row) else "",
                "enum_ref": row[enum_idx] if enum_idx < len(row) else "",
                "fill_rate": row[fill_idx] if fill_idx < len(row) else "",
                "description": row[desc_idx] if desc_idx < len(row) else "",
            }
            # 清理 None 值
            field = {k: (v if v and v != "None" else "") for k, v in field.items()}
            if isinstance(field["seq"], str):
                continue
            result["fields"].append(field)

    return result


def _load_or_parse(table_name: str) -> dict:
    """优先从缓存加载，否则解析 PDF 并缓存。"""
    cache_path = RAW_DIR / f"{table_name}.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))

    pdf_path = _find_pdf(table_name)
    data = _parse_pdf(pdf_path)

    _ensure_dirs()
    cache_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[缓存] {cache_path}")
    return data


def cmd_list(args):
    """列出所有可用的表。"""
    pdfs = _list_pdfs()
    if not pdfs:
        print(f"[空] 未找到 PDF 文件: {PDF_DIR}")
        return

    print(f"\n=== Wind 数据字典 ({len(pdfs)} 张表) ===\n")
    for pdf_path in pdfs:
        table_name = _table_name_from_pdf(pdf_path)
        print(f"  {table_name}")


def cmd_overview(args):
    """展示表的简介信息。"""
    data = _load_or_parse(args.table)

    title = data.get("title", "")
    print(f"\n=== {data['table_name']} ({title}) ===\n")

    overview = data.get("overview", {})
    if overview:
        max_key_len = max(len(k) for k in overview)
        for k, v in overview.items():
            print(f"  {k:{max_key_len}s}  {v}")
    else:
        print("  (未解析到简介信息)")

    pk = data.get("primary_key", [])
    if pk:
        print(f"\n  业务主键: {', '.join(pk)}")

    fields = data.get("fields", [])
    print(f"\n  字段数量: {len(fields)}")


def cmd_columns(args):
    """展示表的完整字段列表。"""
    data = _load_or_parse(args.table)

    title = data.get("title", "")
    print(f"\n=== {data['table_name']} ({title}) ===")

    pk = data.get("primary_key", [])
    if pk:
        print(f"业务主键: {', '.join(pk)}")

    fields = data.get("fields", [])
    if not fields:
        print("\n  (未解析到字段信息)")
        return

    # 计算列宽
    fn_width = max(len(f["field_name"]) for f in fields) + 2
    cn_width = max(len(f["chinese_name"]) for f in fields) + 2
    type_width = max(len(f["type"]) for f in fields) + 2
    fn_width = max(fn_width, len("字段名") + 2)
    cn_width = max(cn_width, len("中文名") + 2)
    type_width = max(type_width, len("类型") + 2)

    print(f"\n  {'字段名':{fn_width}s} {'中文名':{cn_width}s} {'类型':{type_width}s} {'有值率'}")
    for f in fields:
        fill = f.get("fill_rate", "")
        print(f"  {f['field_name']:{fn_width}s} {f['chinese_name']:{cn_width}s} {f['type']:{type_width}s} {fill}")


def cmd_search(args):
    """在所有缓存 JSON 中搜索字段。"""
    _ensure_dirs()
    keyword = args.keyword.lower()
    json_files = list(RAW_DIR.glob("*.json"))

    if not json_files:
        print("[提示] 无缓存数据，先运行 extract-all 提取所有 PDF。")
        return

    found = []
    for jf in json_files:
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue

        table_name = data.get("table_name", jf.stem)
        title = data.get("title", "")

        for f in data.get("fields", []):
            fn = f.get("field_name", "")
            cn = f.get("chinese_name", "")
            desc = f.get("description", "")
            if (keyword in fn.lower()
                    or keyword in cn.lower()
                    or keyword in desc.lower()):
                found.append({
                    "table": table_name,
                    "title": title,
                    "field_name": fn,
                    "chinese_name": cn,
                    "type": f.get("type", ""),
                    "fill_rate": f.get("fill_rate", ""),
                    "description": desc,
                })

    if not found:
        print(f"\n未找到匹配 '{args.keyword}' 的字段。")
        return

    print(f"\n=== 搜索 '{args.keyword}' — {len(found)} 条匹配 ===\n")

    # 按表分组显示
    by_table: dict[str, list] = {}
    for item in found:
        key = item["table"]
        by_table.setdefault(key, []).append(item)

    for tbl, items in by_table.items():
        title = items[0]["title"]
        print(f"  [{tbl}] {title}")
        for item in items:
            print(f"    {item['field_name']:30s} {item['chinese_name']:20s} {item['type']}")
        print()


def cmd_extract_all(args):
    """批量提取所有 PDF 到 JSON 缓存。"""
    _ensure_dirs()
    pdfs = _list_pdfs()
    if not pdfs:
        print(f"[空] 未找到 PDF 文件: {PDF_DIR}")
        return

    print(f"\n=== 批量提取 {len(pdfs)} 个 PDF ===\n")

    success = 0
    errors = []
    for pdf_path in pdfs:
        table_name = _table_name_from_pdf(pdf_path)
        try:
            data = _parse_pdf(pdf_path)
            out_path = RAW_DIR / f"{table_name}.json"
            out_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            n_fields = len(data.get("fields", []))
            print(f"  [OK] {table_name:40s} {n_fields:3d} 字段")
            success += 1
        except Exception as e:
            print(f"  [ERR] {table_name:40s} {e}")
            errors.append((table_name, str(e)))

    print(f"\n完成: {success}/{len(pdfs)} 成功", end="")
    if errors:
        print(f", {len(errors)} 失败")
    else:
        print()
    print(f"输出目录: {RAW_DIR}")


def main():
    parser = argparse.ArgumentParser(description="Wind 数据字典浏览器")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("list", help="列出所有表")

    p_overview = subparsers.add_parser("overview", help="查看表简介")
    p_overview.add_argument("--table", required=True, help="表名")

    p_cols = subparsers.add_parser("columns", help="查看表字段")
    p_cols.add_argument("--table", required=True, help="表名")

    p_search = subparsers.add_parser("search", help="搜索字段")
    p_search.add_argument("--keyword", required=True, help="搜索关键词")

    subparsers.add_parser("extract-all", help="批量提取所有 PDF")

    args = parser.parse_args()

    if args.command == "list":
        cmd_list(args)
    elif args.command == "overview":
        cmd_overview(args)
    elif args.command == "columns":
        cmd_columns(args)
    elif args.command == "search":
        cmd_search(args)
    elif args.command == "extract-all":
        cmd_extract_all(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
