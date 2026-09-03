#!/usr/bin/env python3
"""聚源数据字典浏览器 — 通过 API 查看表结构。

聚源数据字典是 SPA 应用 (https://dd.gildata.com/)，使用 ddddocr 识别验证码自动登录。

用法:
    # 探索分类树
    .venv/bin/python3 skills/gild/scripts/browse_gildata.py explore

    # 获取某分类下的表列表
    .venv/bin/python3 skills/gild/scripts/browse_gildata.py tables --group 137

    # 获取表字段
    .venv/bin/python3 skills/gild/scripts/browse_gildata.py columns --table-id 270

    # 搜索表/列 (在线 API, 全库搜索)
    .venv/bin/python3 skills/gild/scripts/browse_gildata.py search --keyword 资产负债
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

# parents[1] = skill 根 (agent/skills/data/gild); 不从 parents[3] 重拼
# "skills/gild/..." —— 那是 data/ 域层插入前的旧布局, 会写到
# agent/skills/skills/gild/ 这个游离目录去。
SKILL_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = SKILL_ROOT / "references" / "_raw"
# SKILL_ROOT = agent/skills/data/gild → parents[3] 回到项目根 (同 gild_import.py 的 parents[5])
PROJECT_ROOT = SKILL_ROOT.parents[3]

BASE_URL = "https://dd.gildata.com"
PRODUCT_ID = 8  # JYDB

# 数据字典账号凭据不入 git: 走 config/settings.yaml (已被 .gitignore 排除) 或环境变量。
_CRED_HINT = """聚源数据字典凭据未配置。二选一:

  1) config/settings.yaml (推荐; 该文件已被 .gitignore 排除, 不会进 git):
       data_sources:
         gild:
           dict_username: "<数据字典用户名>"
           dict_password: "<数据字典密码>"
     模板见 config/settings.example.yaml 的 data_sources.gild 段。

  2) 环境变量 (优先级高于 settings.yaml):
       export AQH__DATA_SOURCES__GILD__DICT_USERNAME='<数据字典用户名>'
       export AQH__DATA_SOURCES__GILD__DICT_PASSWORD='<数据字典密码>'

数据字典网站: https://dd.gildata.com/"""


def _load_credentials() -> tuple[str, str]:
    """读取数据字典账号。优先级: 环境变量 > config/settings.yaml。"""
    user = os.environ.get("AQH__DATA_SOURCES__GILD__DICT_USERNAME", "").strip()
    pwd = os.environ.get("AQH__DATA_SOURCES__GILD__DICT_PASSWORD", "").strip()

    if not (user and pwd):
        try:
            if str(PROJECT_ROOT) not in sys.path:
                sys.path.insert(0, str(PROJECT_ROOT))
            from data.pipeline.base.config import get_config

            cfg = get_config()
            user = user or str(cfg.get("data_sources", "gild", "dict_username", default="") or "").strip()
            pwd = pwd or str(cfg.get("data_sources", "gild", "dict_password", default="") or "").strip()
        except Exception as exc:  # 配置层不可用时不掩盖真实原因
            print(f"[配置] 读取 config/settings.yaml 失败: {exc}", file=sys.stderr)

    if not (user and pwd):
        print(_CRED_HINT, file=sys.stderr)
        sys.exit(1)
    return user, pwd


def _ensure_dirs():
    RAW_DIR.mkdir(parents=True, exist_ok=True)


def _login(max_attempts=10):
    """登录聚源数据字典，返回 requests.Session。"""
    import requests
    import ddddocr

    username, password = _load_credentials()

    ocr = ddddocr.DdddOcr(show_ad=False)
    s = requests.Session()

    for attempt in range(max_attempts):
        r = s.get(f"{BASE_URL}/api/captcha")
        captcha_code = ocr.classification(r.content)

        s.post(
            f"{BASE_URL}/api/authentication",
            # urlencode 统一转义, 密码含 @ & = + 等字符也能正确提交
            data=urlencode(
                {
                    "j_username": username,
                    "j_password": password,
                    "j_captcha": captcha_code,
                    "j_paa": "",
                    "remember-me": "false",
                    "submit": "Login",
                }
            ),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

        r2 = s.get(f"{BASE_URL}/api/account")
        if r2.status_code == 200 and r2.text:
            print(f"[登录] 成功 (尝试 {attempt + 1})")
            return s

    print(f"[登录] 失败，已尝试 {max_attempts} 次 (验证码识别失败, 或凭据不正确)")
    sys.exit(1)


def cmd_explore(args):
    """探索分类树。"""
    _ensure_dirs()
    s = _login()

    r = s.get(f"{BASE_URL}/api/productGroup/{PRODUCT_ID}")
    data = r.json()

    print(f"\n=== 聚源数据库分类 ({len(data.get('items', []))} 个一级) ===\n")
    for item in data.get("items", []):
        gid = item["id"]
        name = item["groupName"]
        subs = item.get("items", [])
        print(f"[{gid}] {name}")
        for sub in subs:
            sid = sub["id"]
            sname = sub["groupName"]
            print(f"  [{sid}] {sname}")

    with open(RAW_DIR / "category_tree.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"\n保存 → {RAW_DIR / 'category_tree.json'}")


def cmd_tables(args):
    """获取某分类下的表列表。"""
    _ensure_dirs()
    s = _login()

    gid = args.group
    r = s.get(f"{BASE_URL}/api/tables/{PRODUCT_ID}/{gid}")
    if r.status_code != 200:
        print(f"请求失败: {r.status_code}")
        return

    tables = r.json()
    print(f"\n=== 分类 [{gid}] — {len(tables)} 张表 ===\n")

    for t in tables:
        tid = t.get("id", "")
        # 获取表详情
        r2 = s.get(f"{BASE_URL}/api/table/{tid}")
        if r2.status_code == 200:
            tdata = r2.json().get("data", {})
            tname = tdata.get("tableName", "")
            chi = tdata.get("tableChiName", "")
            desc = (tdata.get("description", "") or "")[:80]
            print(f"  [{tid}] {tname} ({chi})")
            print(f"         {desc}")
        time.sleep(0.2)


def cmd_columns(args):
    """获取表字段。"""
    s = _login()
    tid = args.table_id

    # 获取表详情
    r = s.get(f"{BASE_URL}/api/table/{tid}")
    if r.status_code == 200:
        tdata = r.json().get("data", {})
        tname = tdata.get("tableName", "")
        chi = tdata.get("tableChiName", "")
        desc = tdata.get("description", "")
        print(f"\n=== [{tid}] {tname} ({chi}) ===")
        print(f"描述: {desc[:200]}")
        print(f"数据范围: {tdata.get('dataRange', '')}")
        print(f"更新频率: {tdata.get('tableUpdateTime', '')}")

    # 获取字段
    r2 = s.get(f"{BASE_URL}/api/column/{tid}")
    if r2.status_code == 200:
        cols = r2.json()
        print(f"\n字段 ({len(cols)}):\n")
        print(f"  {'列名':30s} {'中文名':25s} {'类型':20s} {'可空'}")
        print(f"  {'-'*30} {'-'*25} {'-'*20} {'-'*4}")
        remarks = []
        for c in cols:
            name = c.get("columnName", "")
            chi = c.get("columnChiName", "")
            ctype = c.get("columnType", "")
            nullable = "Y" if c.get("isNullable", 1) else "N"
            remark = c.get("remark", "")
            print(f"  {name:30s} {chi:25s} {ctype:20s} {nullable}")
            if remark:
                remarks.append((c.get("remarkNo", ""), name, remark))

        if remarks:
            print(f"\n备注 ({len(remarks)}):\n")
            for rno, col, rem in remarks:
                print(f"  [{rno}] {col}")
                print(f"    {rem[:200]}")
                print()


def cmd_search(args):
    """通过聚源数据字典 API 搜索表名/列名。"""
    s = _login()

    by_table = not args.column_only
    by_column = args.column_only or args.include_columns

    payload = {
        "keyWord": args.keyword,
        "byTableName": by_table,
        "byColumnName": by_column,
    }
    r = s.post(f"{BASE_URL}/api/tablesByCondition", json=payload)
    if r.status_code != 200:
        print(f"搜索失败: {r.status_code}")
        return

    results = r.json()
    if not results:
        print(f"未找到匹配 '{args.keyword}'")
        return

    print(f"\n=== 搜索 '{args.keyword}' — {len(results)} 条匹配 ===\n")
    for item in results:
        tid = item.get("tableId", "")
        tname = item.get("tableName", "")
        chi = item.get("tableChiName", "")
        status = item.get("status", "")
        auth = "✓" if item.get("authority") else "✗"
        col_info = ""
        if item.get("columnName"):
            col_info = f" → 列: {item['columnName']} ({item.get('columnChiName', '')})"
        print(f"  [{tid}] {tname} ({chi}) [{status}] 授权:{auth}{col_info}")


def main():
    parser = argparse.ArgumentParser(description="聚源数据字典浏览器")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("explore", help="探索分类树")

    p_tables = subparsers.add_parser("tables", help="获取分类下的表列表")
    p_tables.add_argument("--group", type=int, required=True, help="分类 ID")

    p_cols = subparsers.add_parser("columns", help="获取表字段")
    p_cols.add_argument("--table-id", type=int, required=True, help="表 ID")

    p_search = subparsers.add_parser("search", help="搜索表名/列名 (在线 API)")
    p_search.add_argument("--keyword", required=True, help="搜索关键词")
    p_search.add_argument("--column-only", action="store_true", help="仅搜索列名")
    p_search.add_argument("--include-columns", action="store_true", help="同时搜索表名和列名")

    args = parser.parse_args()

    if args.command == "explore":
        cmd_explore(args)
    elif args.command == "tables":
        cmd_tables(args)
    elif args.command == "columns":
        cmd_columns(args)
    elif args.command == "search":
        cmd_search(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
