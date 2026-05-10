"""朝阳永续 (GoGoal) 数据字典浏览器。

4 个子命令:
  explore  — 打印完整分类树
  tables   — 列出某分类下的表
  columns  — 查看表字段详情
  search   — 关键词搜索表/字段

用法:
  .venv/bin/python3 skills/gogoal/scripts/browse_gogoal.py explore
  .venv/bin/python3 skills/gogoal/scripts/browse_gogoal.py tables --group "一致预期"
  .venv/bin/python3 skills/gogoal/scripts/browse_gogoal.py columns --table con_forecast_stk
  .venv/bin/python3 skills/gogoal/scripts/browse_gogoal.py search --keyword "评级"
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[3]
CACHE_DIR = Path(__file__).resolve().parent.parent / "references" / "_raw"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

BASE_URL = "https://gogoaldata.go-goal.cn/api"
APPLICATION = 74
FUNCTION_CODE = "135"

# ─── 配置读取 ───────────────────────────────────────────────────────────────

def _load_credentials() -> tuple[str, str]:
    """从 config/settings.yaml 读取 gogoal 凭证。"""
    try:
        import yaml
        cfg_path = ROOT / "config" / "settings.yaml"
        if cfg_path.exists():
            with open(cfg_path) as f:
                cfg = yaml.safe_load(f)
            gogoal = cfg.get("gogoal", {})
            return gogoal.get("dict_username", ""), gogoal.get("dict_password", "")
    except ImportError:
        pass
    return "", ""


# ─── API 客户端 ──────────────────────────────────────────────────────────────

class GoGoalDictClient:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
        })
        self.token = None
        self._tree_cache = None

    def login(self, username: str, password: str) -> str:
        r = self.session.post(f"{BASE_URL}/gguser_login/by_password", data={
            "login_name": username,
            "password": password,
            "application": APPLICATION,
        }, timeout=15)
        resp = r.json()
        if resp.get("code") != 0:
            raise RuntimeError(f"登录失败: {resp.get('message', resp)}")
        self.token = resp["data"]["token"]
        self._org_id = str(resp["data"].get("org_id", "111"))
        self._user_id = str(resp["data"].get("account_id", ""))
        return self.token

    def get_tree(self, force_refresh: bool = False) -> list[dict]:
        cache_file = CACHE_DIR / "category_tree.json"
        if not force_refresh and cache_file.exists():
            age_hours = (time.time() - cache_file.stat().st_mtime) / 3600
            if age_hours < 24:
                with open(cache_file) as f:
                    self._tree_cache = json.load(f)
                return self._tree_cache

        r = self.session.post(f"{BASE_URL}/v1/dd_data/get_header", data={
            "token": self.token,
            "table_type": "0",
            "menu_name": "",
            "org_id": self._org_id,
            "function_code": FUNCTION_CODE,
            "user_id": self._user_id,
        }, timeout=15)
        resp = r.json()
        if resp.get("code") != 0:
            raise RuntimeError(f"获取分类树失败: {resp.get('message')}")
        self._tree_cache = resp["data"]
        with open(cache_file, "w") as f:
            json.dump(self._tree_cache, f, ensure_ascii=False, indent=2)
        return self._tree_cache

    def get_table_fields(self, guid: str) -> list[dict]:
        r = self.session.post(f"{BASE_URL}/v1/dd_data/get_table_struct", data={
            "token": self.token,
            "guid": guid,
        }, timeout=15)
        resp = r.json()
        if resp.get("code") != 0:
            return []
        return resp["data"].get("table_field", [])

    def get_field_detail(self, field_guid: str) -> dict:
        r = self.session.post(f"{BASE_URL}/v1/dd_data/get_field_describle", data={
            "token": self.token,
            "guid": field_guid,
        }, timeout=15)
        resp = r.json()
        if resp.get("code") != 0:
            return {}
        return resp.get("data", {})

    def resolve_table_name(self, guid: str) -> str:
        """通过获取第一个字段的详情来发现真实DB表名。"""
        fields = self.get_table_fields(guid)
        if not fields:
            return "?"
        detail = self.get_field_detail(fields[0]["guid"])
        return detail.get("table_name", "?")


# ─── 子命令实现 ──────────────────────────────────────────────────────────────

def cmd_explore(client: GoGoalDictClient, args):
    """打印完整分类树。"""
    tree = client.get_tree(force_refresh=args.refresh)
    level1 = sorted([n for n in tree if n["level"] == 1], key=lambda x: x.get("sequence", 0))
    level2 = [n for n in tree if n["level"] == 2]
    level3 = [n for n in tree if n["level"] == 3]

    print(f"总计: {len(tree)} 节点 (L1: {len(level1)}, L2: {len(level2)}, L3: {len(level3)})")
    print()

    for l1 in level1:
        print(f"{'─'*60}")
        print(f"▎ {l1['menu_name']} (group_id={l1['group_id']})")
        print(f"{'─'*60}")

        children = sorted(
            [n for n in level2 if n.get("father_guid") == l1["guid"]],
            key=lambda x: x.get("sequence", 0)
        )
        for l2 in children:
            leaves = sorted(
                [n for n in level3 if n.get("father_guid") == l2["guid"]],
                key=lambda x: x.get("sequence", 0)
            )
            print(f"  ├── {l2['menu_name']} ({len(leaves)} 表)")
            for i, l3 in enumerate(leaves):
                prefix = "│   └── " if i == len(leaves) - 1 else "│   ├── "
                print(f"  {prefix}{l3['menu_name']}")
        print()


def cmd_tables(client: GoGoalDictClient, args):
    """列出某分类下的表（带真实DB表名）。"""
    tree = client.get_tree()
    group_name = args.group

    # 查找匹配的 L2 节点
    level2 = [n for n in tree if n["level"] == 2 and group_name in n["menu_name"]]
    if not level2:
        level1 = [n for n in tree if n["level"] == 1 and group_name in n["menu_name"]]
        if level1:
            level2_under = [n for n in tree if n["level"] == 2 and n.get("father_guid") == level1[0]["guid"]]
            level2 = level2_under
    if not level2:
        print(f"未找到包含 '{group_name}' 的分类，请用 explore 查看完整树。")
        return

    level3 = [n for n in tree if n["level"] == 3]

    for l2 in level2:
        leaves = sorted(
            [n for n in level3 if n.get("father_guid") == l2["guid"]],
            key=lambda x: x.get("sequence", 0)
        )
        print(f"\n{'='*60}")
        print(f"  {l2['menu_name']} ({len(leaves)} 表)")
        print(f"{'='*60}")
        print(f"  {'中文名':<30s} {'DB表名':<30s}")
        print(f"  {'─'*30} {'─'*30}")

        for leaf in leaves:
            db_name = client.resolve_table_name(leaf["guid"])
            print(f"  {leaf['menu_name']:<30s} {db_name:<30s}")
            time.sleep(0.05)


def cmd_columns(client: GoGoalDictClient, args):
    """查看表的字段详情。"""
    table_name = args.table
    tree = client.get_tree()

    # 先尝试用中文名匹配
    target = next((n for n in tree if n["level"] == 3 and n["menu_name"] == table_name), None)

    # 如果没匹配到，尝试用DB表名匹配（需要遍历解析）
    if not target:
        cache_file = CACHE_DIR / "table_name_map.json"
        name_map = {}
        if cache_file.exists():
            with open(cache_file) as f:
                name_map = json.load(f)

        if table_name in name_map:
            guid = name_map[table_name]
            target = next((n for n in tree if n["guid"] == guid), None)
        else:
            # 遍历所有 L3 节点查找
            level3 = [n for n in tree if n["level"] == 3]
            for node in level3:
                db_name = client.resolve_table_name(node["guid"])
                name_map[db_name] = node["guid"]
                if db_name == table_name:
                    target = node
                    break
                time.sleep(0.05)
            with open(cache_file, "w") as f:
                json.dump(name_map, f, ensure_ascii=False, indent=2)

    if not target:
        print(f"未找到表 '{table_name}'。请用中文名或DB表名(如 con_forecast_stk)。")
        return

    fields = client.get_table_fields(target["guid"])
    if not fields:
        print("无法获取字段信息。")
        return

    # 获取真实表名
    detail = client.get_field_detail(fields[0]["guid"])
    real_name = detail.get("table_name", "?")

    print(f"\n{'='*70}")
    print(f"  {target['menu_name']} → {real_name} ({len(fields)} fields)")
    print(f"{'='*70}")
    print(f"  {'#':<3s} {'字段名':<25s} {'中文名':<20s} {'类型':<10s} {'长度':<6s} {'注释'}")
    print(f"  {'─'*3} {'─'*25} {'─'*20} {'─'*10} {'─'*6} {'─'*20}")

    for f in fields:
        note = (f.get("field_note") or "")[:40].replace("\n", " ")
        length = f.get("field_length") or ""
        has_desc = " [有说明]" if f.get("display_description") else ""
        print(f"  {f['sequence']:<3d} {f['field_name']:<25s} {f['field_name_cn']:<20s} "
              f"{f['field_type']:<10s} {str(length):<6s} {note}{has_desc}")

    # --detail 模式: 展示枚举值定义和算法说明
    if getattr(args, "detail", False):
        desc_fields = [f for f in fields if f.get("display_description")]
        if desc_fields:
            print(f"\n{'─'*70}")
            print(f"  字段详细说明 ({len(desc_fields)} 个字段有说明)")
            print(f"{'─'*70}")
            for f in desc_fields:
                fd = client.get_field_detail(f["guid"])
                desc = fd.get("fileld_description", "")
                if desc:
                    print(f"\n  ▎ {f['field_name']} ({f['field_name_cn']})")
                    for line in desc.strip().split("\n"):
                        print(f"    {line}")
                time.sleep(0.05)


def cmd_search(client: GoGoalDictClient, args):
    """关键词搜索表名。"""
    keyword = args.keyword
    tree = client.get_tree()

    level3 = [n for n in tree if n["level"] == 3]
    matches = [n for n in level3 if keyword in n["menu_name"]]

    if not matches:
        print(f"未找到包含 '{keyword}' 的表。")
        return

    print(f"\n搜索 '{keyword}' → {len(matches)} 个匹配:")
    print(f"  {'中文名':<40s} {'分类'}")
    print(f"  {'─'*40} {'─'*20}")

    level2 = [n for n in tree if n["level"] == 2]
    for m in matches:
        parent = next((p for p in level2 if p["guid"] == m.get("father_guid")), None)
        parent_name = parent["menu_name"] if parent else "?"
        print(f"  {m['menu_name']:<40s} {parent_name}")


# ─── 入口 ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="朝阳永续数据字典浏览器")
    parser.add_argument("--refresh", action="store_true", help="强制刷新缓存")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("explore", help="打印完整分类树")

    p_tables = sub.add_parser("tables", help="列出某分类下的表")
    p_tables.add_argument("--group", required=True, help="分类名 (支持模糊匹配)")

    p_cols = sub.add_parser("columns", help="查看表字段详情")
    p_cols.add_argument("--table", required=True, help="表名 (中文名或DB表名如 con_forecast_stk)")
    p_cols.add_argument("--detail", action="store_true", help="展示枚举值定义和算法说明")

    p_search = sub.add_parser("search", help="关键词搜索")
    p_search.add_argument("--keyword", required=True, help="搜索关键词")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)

    username, password = _load_credentials()
    if not username or not password:
        print("错误: 请在 config/settings.yaml 的 gogoal section 配置 dict_username / dict_password")
        sys.exit(1)

    client = GoGoalDictClient()
    client.login(username, password)

    cmd_map = {
        "explore": cmd_explore,
        "tables": cmd_tables,
        "columns": cmd_columns,
        "search": cmd_search,
    }
    cmd_map[args.command](client, args)


if __name__ == "__main__":
    main()
