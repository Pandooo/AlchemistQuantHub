#!/usr/bin/env python3
"""Wind 数据字典浏览器 — 解析本地 Wind 数据字典文件。

优先从 .platform/Wind数据字典/ 读取 PDF 版，缺表或解析失败时回退到
.platform/Wind数据字典md-csv/ 的 Markdown 版。
PDF 版覆盖更全但带水印；Markdown 版覆盖较少，用于补位。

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

PROJECT_ROOT = Path(__file__).resolve().parents[5]
SKILL_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = SKILL_ROOT / "references" / "_raw"

#: 字典 PDF 放哪儿不固定 (曾在 .platform/, 现在 tmp/), 写死一处就会随搬家失效。
#: 顺序: 环境变量 > tmp/ > .platform/。第一个真有 PDF 的目录胜出。
_DICT_CANDIDATES = ("tmp", ".platform")


def _discover_dict_dir(explicit: str | None = None) -> Path:
    import os
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit).expanduser())
    if (env := os.environ.get("WIND_DICT_DIR")):
        cands.append(Path(env).expanduser())
    cands += [PROJECT_ROOT / c / "Wind数据字典" for c in _DICT_CANDIDATES]
    for c in cands:
        if c.is_dir() and any(c.glob("*_数据字典.pdf")):
            return c
    return cands[-1]                      # 都没有: 返回最后一个, 由调用方报错时打出来


PDF_DIR = _discover_dict_dir()
MD_DIR = PDF_DIR.parent / "Wind数据字典md-csv"
WATERMARK_MAX_SIZE = 11.0


def _ensure_dirs():
    RAW_DIR.mkdir(parents=True, exist_ok=True)


def _list_pdfs() -> list[Path]:
    """扫描 PDF_DIR，返回所有数据字典 PDF 文件。"""
    return sorted(PDF_DIR.glob("*_数据字典.pdf")) if PDF_DIR.exists() else []


def _list_mds() -> list[Path]:
    """扫描 MD_DIR，返回所有 Markdown 数据字典文件。"""
    return sorted(MD_DIR.glob("*_数据字典.md")) if MD_DIR.exists() else []


def _list_dict_entries() -> dict[str, dict[str, Path]]:
    """返回 table_name -> {pdf?: Path, md?: Path}，PDF 优先但保留 MD 补位。"""
    entries: dict[str, dict[str, Path]] = {}
    for pdf_path in _list_pdfs():
        entries.setdefault(_table_name_from_dict_path(pdf_path), {})["pdf"] = pdf_path
    for md_path in _list_mds():
        entries.setdefault(_table_name_from_dict_path(md_path), {})["md"] = md_path
    if not entries:
        print("[错误] 未找到 Wind 数据字典文件:")
        print(f"  PDF: {PDF_DIR}")
        print(f"  MD : {MD_DIR}")
        sys.exit(1)
    return entries


def _table_name_from_dict_path(path: Path) -> str:
    """从文件名提取表名，如 AShareEODPrices_数据字典.pdf -> AShareEODPrices。"""
    return path.stem.replace("_数据字典", "")


def _find_source(table_name: str) -> tuple[str, Path]:
    """根据表名查找数据字典。优先 PDF，缺失时使用 Markdown。"""
    pdf_path = PDF_DIR / f"{table_name}_数据字典.pdf"
    if pdf_path.exists():
        return "pdf", pdf_path
    md_path = MD_DIR / f"{table_name}_数据字典.md"
    if md_path.exists():
        return "md", md_path
    print(f"[错误] 未找到数据字典: {table_name}")
    print(f"  PDF: {pdf_path}")
    print(f"  MD : {md_path}")
    sys.exit(1)


def _clean_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _clean_field_name(value: str | None) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip()


def _strip_pdf_watermark(page):
    """过滤 Wind PDF 水印字符，水印通常字号更大。"""
    return page.filter(
        lambda obj: obj.get("object_type") != "char" or obj.get("size", 0) <= WATERMARK_MAX_SIZE
    )


def _parse_pdf(pdf_path: Path) -> dict:
    """解析单个 Wind 数据字典 PDF，返回结构化数据。"""
    table_name = _table_name_from_dict_path(pdf_path)
    result = {
        "table_name": table_name,
        "title": "",
        "overview": {},
        "primary_key": [],
        "fields": [],
        "source_type": "pdf",
        "source_path": str(pdf_path),
    }

    with pdfplumber.open(pdf_path) as pdf:
        all_text_lines = []
        all_tables = []

        for raw_page in pdf.pages:
            page = _strip_pdf_watermark(raw_page)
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
                "chinese_name": _clean_text(row[cn_idx] if cn_idx < len(row) else ""),
                "field_name": _clean_field_name(row[fn_idx] if fn_idx < len(row) else ""),
                "type": _clean_text(row[type_idx] if type_idx < len(row) else ""),
                "enum_ref": _clean_text(row[enum_idx] if enum_idx < len(row) else ""),
                "fill_rate": _clean_text(row[fill_idx] if fill_idx < len(row) else ""),
                "description": _clean_text(row[desc_idx] if desc_idx < len(row) else ""),
            }
            # 清理 None 值
            field = {k: (v if v and v != "None" else "") for k, v in field.items()}
            if isinstance(field["seq"], str):
                continue
            result["fields"].append(field)

    return result


def _split_md_row(line: str) -> list[str]:
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        return []
    cells = re.split(r"(?<!\\)\|", stripped.strip("|"))
    return [_clean_text(cell.replace("\\|", "|")) for cell in cells]


def _is_md_separator(row: list[str]) -> bool:
    return bool(row) and all(re.fullmatch(r":?-{3,}:?", cell.strip()) for cell in row if cell)


def _iter_md_tables(text: str) -> list[tuple[list[str], list[list[str]]]]:
    lines = text.splitlines()
    tables: list[tuple[list[str], list[list[str]]]] = []
    i = 0
    while i < len(lines):
        if not lines[i].lstrip().startswith("|"):
            i += 1
            continue
        rows: list[list[str]] = []
        while i < len(lines) and lines[i].lstrip().startswith("|"):
            row = _split_md_row(lines[i])
            if row:
                rows.append(row)
            i += 1
        if len(rows) >= 2 and _is_md_separator(rows[1]):
            tables.append((rows[0], rows[2:]))
    return tables


def _parse_md(md_path: Path) -> dict:
    """解析转换后的 Markdown 数据字典，作为 PDF 缺失/失败时的回退。"""
    table_name = _table_name_from_dict_path(md_path)
    text = md_path.read_text(encoding="utf-8")
    data = {
        "table_name": table_name,
        "title": "",
        "overview": {},
        "primary_key": [],
        "fields": [],
        "source_type": "md",
        "source_path": str(md_path),
    }

    first_heading = next((line.strip("# ").strip() for line in text.splitlines() if line.startswith("#")), "")
    data["title"] = first_heading.replace("_数据字典", "")

    for header, rows in _iter_md_tables(text):
        header_set = set(header)
        if {"序号", "字段中文名", "字段名", "字段类型"}.issubset(header_set):
            indices = {name: idx for idx, name in enumerate(header)}
            seq_idx = indices.get("序号", 0)
            cn_idx = indices.get("字段中文名", 1)
            fn_idx = indices.get("字段名", 2)
            type_idx = indices.get("字段类型", 3)
            enum_idx = indices.get("枚举/外部引用", 4)
            fill_idx = indices.get("有值率", 5)
            desc_idx = indices.get("释义", 6)
            for row in rows:
                seq_val = row[seq_idx] if seq_idx < len(row) else ""
                try:
                    seq = int(seq_val)
                except (ValueError, TypeError):
                    continue
                data["fields"].append({
                    "seq": seq,
                    "chinese_name": _clean_text(row[cn_idx] if cn_idx < len(row) else ""),
                    "field_name": _clean_field_name(row[fn_idx] if fn_idx < len(row) else ""),
                    "type": _clean_text(row[type_idx] if type_idx < len(row) else ""),
                    "enum_ref": _clean_text(row[enum_idx] if enum_idx < len(row) else ""),
                    "fill_rate": _clean_text(row[fill_idx] if fill_idx < len(row) else ""),
                    "description": _clean_text(row[desc_idx] if desc_idx < len(row) else ""),
                })
            continue

        # 简介表一般是 4 列 key/value/key/value。
        for row in rows:
            for i in range(0, max(0, len(row) - 1), 2):
                key = _clean_text(row[i]).rstrip("：:")
                val = _clean_text(row[i + 1])
                if key and val:
                    data["overview"][key] = val

    return data


def _load_or_parse(table_name: str) -> dict:
    """优先从缓存加载，否则解析数据字典并缓存。"""
    cache_path = RAW_DIR / f"{table_name}.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))

    source_type, source_path = _find_source(table_name)
    if source_type == "pdf":
        try:
            data = _parse_pdf(source_path)
        except Exception as exc:
            md_path = MD_DIR / f"{table_name}_数据字典.md"
            if not md_path.exists():
                raise
            print(f"[回退] PDF 解析失败，改用 MD: {source_path.name}: {exc}")
            data = _parse_md(md_path)
    else:
        data = _parse_md(source_path)

    _ensure_dirs()
    cache_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[缓存] {cache_path}")
    return data


def cmd_list(args):
    """列出所有可用的表。"""
    entries = _list_dict_entries()

    print(f"\n=== Wind 数据字典 ({len(entries)} 张表) ===")
    print(f"PDF: {PDF_DIR}")
    print(f"MD : {MD_DIR}\n")
    for table_name, sources in sorted(entries.items()):
        flags = "+".join(k.upper() for k in ("pdf", "md") if k in sources)
        print(f"  {table_name:40s} {flags}")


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
    """批量提取所有数据字典到 JSON 缓存。"""
    _ensure_dirs()
    entries = _list_dict_entries()

    print(f"\n=== 批量提取 {len(entries)} 个 Wind 数据字典 ===\n")

    success = 0
    errors = []
    for table_name, sources in sorted(entries.items()):
        try:
            if "pdf" in sources:
                try:
                    data = _parse_pdf(sources["pdf"])
                except Exception as exc:
                    if "md" not in sources:
                        raise
                    print(f"  [FALLBACK] {table_name:40s} PDF失败, 改用MD: {exc}")
                    data = _parse_md(sources["md"])
            else:
                data = _parse_md(sources["md"])
            out_path = RAW_DIR / f"{table_name}.json"
            out_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            n_fields = len(data.get("fields", []))
            source_type = data.get("source_type", "?").upper()
            print(f"  [OK] {table_name:40s} {n_fields:3d} 字段 ({source_type})")
            success += 1
        except Exception as e:
            print(f"  [ERR] {table_name:40s} {e}")
            errors.append((table_name, str(e)))

    print(f"\n完成: {success}/{len(entries)} 成功", end="")
    if errors:
        print(f", {len(errors)} 失败")
    else:
        print()
    print(f"输出目录: {RAW_DIR}")


def _apply_dict_dir(value: str | None) -> None:
    """--dict-dir 覆盖自动发现的位置 (模块级常量, 子命令都读它)。"""
    global PDF_DIR, MD_DIR
    if not value:
        return
    PDF_DIR = _discover_dict_dir(value)
    MD_DIR = PDF_DIR.parent / "Wind数据字典md-csv"


def main():
    parser = argparse.ArgumentParser(description="Wind 数据字典浏览器")
    parser.add_argument("--dict-dir",
                        help="字典 PDF 目录 (默认自动找 tmp/Wind数据字典 或 "
                             ".platform/Wind数据字典; 也可用环境变量 WIND_DICT_DIR)")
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

    _apply_dict_dir(getattr(args, 'dict_dir', None))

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
