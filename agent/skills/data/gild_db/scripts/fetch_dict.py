#!/usr/bin/env python3
"""聚源数据字典全库抓取 — 把 dd.gildata.com 落到本地, 离线可查。

    python3 fetch_dict.py dump                 # 全量 (断点续跑, 重跑自动 skip 已抓的)
    python3 fetch_dict.py dump --product 13    # 指定产品线 (8=JYDB主库, 13=盈利预测/宏观)
    python3 fetch_dict.py dump --scan-ids 1 3500   # 补漏: 直接按 table id 扫
    python3 fetch_dict.py status               # 看已抓进度

产物 (gitignore, 不入库):
    references/_raw/dict/tree_p{product}.json      分类树
    references/_raw/dict/tables/{tid}.json         单表 (表元信息 + 字段 + 备注)

设计要点 (踩过的坑):
  · **单会话跑完全程** —— browse_gildata.py 每个子命令重登一次, 几千请求会重登几千次
  · **断点续跑** —— 每表单独落文件, 跑前 skip; 几千请求不可能零失败
  · **分类树遍历必然漏表** —— 实测 `/api/tables/:cpId/:gid` 不返回分类下全部表
    (分类 138 只返 8 张, 实际 22+, 完整关系只画在 groupDesc 内嵌的 PNG 里),
    故提供 --scan-ids 按 id 直扫补漏
  · 字典未收录的表 (如 US_AdjustedDailyQuote) 无论如何抓不到, 只能靠 Oracle 侧 DDL 兜底
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = SKILL_ROOT / "references" / "_raw" / "dict"
TABLES_DIR = RAW_DIR / "tables"
BASE_URL = "https://dd.gildata.com"

# 复用 gild skill 的登录与凭据逻辑, 不重复实现
_GILD_SCRIPTS = SKILL_ROOT.parents[0] / "gild" / "scripts"
sys.path.insert(0, str(_GILD_SCRIPTS))


def _login():
    import browse_gildata  # noqa: PLC0415
    return browse_gildata._login()


def _get(session, url, retries=3):
    """带退避重试的 GET。"""
    for i in range(retries):
        try:
            r = session.get(url, timeout=30)
            if r.status_code == 200:
                return r
            if r.status_code in (429, 500, 502, 503):
                time.sleep(2 ** i)
                continue
            return None
        except Exception:  # noqa: BLE001
            time.sleep(2 ** i)
    return None


def _walk_tree(node, out):
    """递归展平分类树, 收集所有节点 id。"""
    if isinstance(node, dict):
        if node.get("id") is not None:
            out.append({
                "id": node["id"],
                "name": node.get("groupName", ""),
                "parent": node.get("parentName", ""),
                "level": node.get("level"),
                "istable": node.get("istable"),
            })
        for child in node.get("items") or []:
            _walk_tree(child, out)
    elif isinstance(node, list):
        for x in node:
            _walk_tree(x, out)


def fetch_table(session, tid, force=False):
    """抓单表 (元信息 + 字段)。已存在则 skip。返回 'skip'/'ok'/'empty'/'fail'。"""
    dest = TABLES_DIR / f"{tid}.json"
    if dest.exists() and not force:
        return "skip"
    r1 = _get(session, f"{BASE_URL}/api/table/{tid}")
    if r1 is None:
        return "fail"
    meta = (r1.json() or {}).get("data") or {}
    if not meta.get("tableName"):
        return "empty"
    r2 = _get(session, f"{BASE_URL}/api/column/{tid}")
    cols = r2.json() if r2 is not None else []
    dest.write_text(
        json.dumps({"table_id": tid, "meta": meta, "columns": cols},
                   ensure_ascii=False, indent=2),
        encoding="utf-8")
    return "ok"


def cmd_dump(args):
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    session = _login()
    pid = args.product

    # 1) 分类树
    tree_f = RAW_DIR / f"tree_p{pid}.json"
    if tree_f.exists() and not args.refresh:
        tree = json.loads(tree_f.read_text(encoding="utf-8"))
        print(f"[树] 复用缓存 {tree_f.name}")
    else:
        r = _get(session, f"{BASE_URL}/api/productGroup/{pid}")
        if r is None:
            print("[树] 拉取失败"); return 1
        tree = r.json()
        tree_f.write_text(json.dumps(tree, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[树] 已抓取 → {tree_f.name}")

    nodes = []
    _walk_tree(tree, nodes)
    print(f"[树] 节点 {len(nodes)} 个")

    # 2) 遍历分类收表 id
    tids = set()
    for i, nd in enumerate(nodes, 1):
        r = _get(session, f"{BASE_URL}/api/tables/{pid}/{nd['id']}")
        if r is not None:
            for t in (r.json() or []):
                if t.get("id") is not None:
                    tids.add(t["id"])
        if i % 25 == 0:
            print(f"  分类 {i}/{len(nodes)} → 累计表 {len(tids)}", flush=True)
        time.sleep(args.sleep)
    print(f"[分类遍历] 收得表 id {len(tids)} 个")

    # 3) id 直扫补漏 (分类遍历必漏, 见 docstring)
    if args.scan_ids:
        lo, hi = args.scan_ids
        extra = set(range(lo, hi + 1)) - tids
        print(f"[ID 扫描] 补扫 {len(extra)} 个 id ({lo}..{hi})")
        tids |= extra

    # 4) 逐表抓
    stat = {"ok": 0, "skip": 0, "empty": 0, "fail": 0}
    todo = sorted(tids)
    for i, tid in enumerate(todo, 1):
        stat[fetch_table(session, tid, force=args.force)] += 1
        if i % 50 == 0:
            print(f"  表 {i}/{len(todo)}  {stat}", flush=True)
        time.sleep(args.sleep)
    print(f"\n[完成] {stat}  产物: {TABLES_DIR}")
    return 0


def cmd_status(args):
    n = len(list(TABLES_DIR.glob("*.json"))) if TABLES_DIR.exists() else 0
    trees = sorted(RAW_DIR.glob("tree_p*.json")) if RAW_DIR.exists() else []
    print(f"已抓表: {n} 个 → {TABLES_DIR}")
    print(f"分类树: {[t.name for t in trees] or '无'}")
    if n:
        size = sum(f.stat().st_size for f in TABLES_DIR.glob("*.json")) / 1024 / 1024
        print(f"体积: {size:.1f} MB")
    return 0


def main():
    ap = argparse.ArgumentParser(description="聚源数据字典全库抓取")
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("dump", help="全量抓取 (断点续跑)")
    d.add_argument("--product", type=int, default=8, help="产品线 id (8=JYDB主库, 13=盈利预测/宏观)")
    d.add_argument("--scan-ids", nargs=2, type=int, metavar=("LO", "HI"),
                   help="按 table id 直扫补漏 (分类遍历必然漏表)")
    d.add_argument("--sleep", type=float, default=0.15, help="请求间隔秒")
    d.add_argument("--refresh", action="store_true", help="强刷分类树缓存")
    d.add_argument("--force", action="store_true", help="重抓已存在的表")
    d.set_defaults(func=cmd_dump)

    s = sub.add_parser("status", help="查看进度")
    s.set_defaults(func=cmd_status)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
