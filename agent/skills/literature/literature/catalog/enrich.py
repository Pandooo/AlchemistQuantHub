"""批量补全 .data/literature/catalog/manual/index.csv 的缺失字段。

补全字段:
- institution  — 邮箱域名 + 关键字识别 (修正误标含华源→东方/国信)
- publish_date — file_path 日期前缀 / PDF 提取
- report_pages — pdfinfo 提取 (新增列)
- strategy_type — 标题规则分类 (仅明确关键字)

用法:
    .venv/bin/python3 -m agent.skills.literature.literature.catalog.enrich [--dry-run]

输出:
- 原地更新 index.csv
- 自动备份为 index.csv.bak
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# AQH 项目根: agent/skills/literature/literature/catalog/enrich.py → parents[5]
ROOT = Path(__file__).resolve().parents[5]
CSV_PATH = ROOT / ".data" / "literature" / "catalog" / "manual" / "index.csv"
DOCS_DIR = ROOT / ".data" / "literature" / "docs"
BACKUP_PATH = CSV_PATH.with_suffix(".csv.bak")

# ── 邮箱域名 → 机构 ──
EMAIL_MAP = {
    "huayuanstock.com": "华源证券",
    "hyzq.com": "华源证券",
    "hysec.com": "华源证券",
    "guosen.com.cn": "国信证券",
    "orientsec.com.cn": "东方证券",
    "htsec.com": "海通证券",
    "gf.com.cn": "广发证券",
    "gtjas.com": "国泰君安",
    "ebscn.com": "光大证券",
    "cmschina.com.cn": "招商证券",
    "csc.com.cn": "中信建投",
    "citics.com": "中信证券",
    "tfzq.com": "天风证券",
    "xyzq.com.cn": "兴业证券",
    "industrialsecurities.com.cn": "兴业证券",
    "htsc.com": "华泰证券",
    "gszq.com.cn": "国盛证券",
    "cjsc.com.cn": "长江证券",
    "cfsc.com.cn": "财通证券",
    "dwzq.com.cn": "东吴证券",
    "zts.com.cn": "中泰证券",
    "hx168.com.cn": "华西证券",
    "essence.com.cn": "安信证券",
    "swhysc.com": "申万宏源",
    "cicc.com.cn": "中金公司",
    "mszq.com": "民生证券",
    "pingan.com.cn": "平安证券",
    "xcsc.com": "湘财证券",
    "hazq.com": "华安证券",
    "zszq.com.cn": "浙商证券",
    "bhzq.com": "渤海证券",
    "jhzq.com.cn": "江海证券",
}

INST_KEYWORDS = [
    "华源证券", "东方证券", "国泰君安", "国信证券", "华泰证券", "海通证券",
    "广发证券", "中信建投", "中信证券", "兴业证券", "天风证券", "招商证券",
    "国盛证券", "光大证券", "长江证券", "财通证券", "东吴证券", "中泰证券",
    "华西证券", "安信证券", "申万宏源", "中金公司", "民生证券", "平安证券",
    "浙商证券", "渤海证券", "江海证券", "方正证券", "湘财证券", "华安证券",
]

STRATEGY_RULES = [
    (r"行业轮动|风格轮动|板块轮动|大小盘轮动", "rotation"),
    (r"择时|情绪|时点|趋势|指数择时", "timing"),
    (r"多因子|alpha因子|因子挖掘|选股因子|因子模型|因子改进|因子轮动", "factor"),
    (r"指数增强|沪深300|中证500|中证1000|中证2000|增强策略", "stock_selection"),
    (r"基金|FOF|ETF", "fund"),
    (r"CTA|商品期货|期货|期权", "cta"),
    (r"工具|系统|平台|框架", "tool"),
]


def detect_institution(text: str) -> str | None:
    if not text:
        return None
    for dom in re.findall(r"[\w.\-]+@([\w.\-]+)", text):
        for key, inst in EMAIL_MAP.items():
            if dom.endswith(key):
                return inst
    for kw in INST_KEYWORDS:
        if kw in text:
            return kw
    return None


def detect_publish_date(text: str, file_path: str) -> str | None:
    """返回 YYYYMMDD 字符串。"""
    name = file_path.rsplit("/", 1)[-1]
    m = re.match(r"^(\d{4})-?(\d{2})-?(\d{2})", name)
    if m:
        return f"{m.group(1)}{m.group(2)}{m.group(3)}"
    m = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)
    if m:
        return f"{m.group(1)}{int(m.group(2)):02d}{int(m.group(3)):02d}"
    m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if m:
        return f"{m.group(1)}{int(m.group(2)):02d}{int(m.group(3)):02d}"
    return None


def classify_strategy(title: str) -> str | None:
    for pat, st in STRATEGY_RULES:
        if re.search(pat, title):
            return st
    return None


def get_pdf_pages(pdf_path: Path) -> int:
    try:
        r = subprocess.run(
            ["pdfinfo", str(pdf_path)],
            capture_output=True, text=True, timeout=10,
        )
        for line in r.stdout.splitlines():
            if line.startswith("Pages:"):
                return int(line.split(":", 1)[1].strip())
    except Exception:
        pass
    return 0


def get_pdf_text(pdf_path: Path, pages: int = 2) -> str:
    try:
        r = subprocess.run(
            ["pdftotext", "-f", "1", "-l", str(pages), "-layout", str(pdf_path), "-"],
            capture_output=True, text=True, timeout=15,
        )
        return r.stdout
    except Exception:
        return ""


def process_row(row: dict) -> dict:
    """返回更新后的 row(原地,非副本)。"""
    fp = row.get("file_path", "")
    pdf_path = DOCS_DIR / fp if fp else None

    text = ""
    pages = 0
    if pdf_path and pdf_path.exists() and pdf_path.suffix.lower() == ".pdf":
        pages = get_pdf_pages(pdf_path)
        text = get_pdf_text(pdf_path, pages=2)

    inst_current = (row.get("institution") or "").strip()
    need_redetect = (not inst_current) or (inst_current == "华源证券")
    if need_redetect and text:
        detected = detect_institution(text)
        if detected:
            row["institution"] = detected

    pd_current = (row.get("publish_date") or "").strip()
    if not pd_current or pd_current == "nan":
        d = detect_publish_date(text, fp)
        if d:
            row["publish_date"] = d

    row["report_pages"] = str(pages) if pages > 0 else row.get("report_pages", "")

    st_current = (row.get("strategy_type") or "").strip()
    if not st_current:
        st = classify_strategy(row.get("title", ""))
        if st:
            row["strategy_type"] = st

    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="不写回, 只输出统计")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    with open(CSV_PATH, encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
        fieldnames = list(reader.fieldnames)

    if "report_pages" not in fieldnames:
        fieldnames.append("report_pages")
        for r in rows:
            r.setdefault("report_pages", "")

    print(f"▸ 总行数: {len(rows)}")

    def count_missing(field):
        return sum(1 for r in rows if not (r.get(field) or "").strip() or (r.get(field) or "").strip() == "nan")

    print("▸ 补全前缺失:")
    for f in ["institution", "publish_date", "report_pages", "strategy_type"]:
        print(f"    {f:<16s} {count_missing(f)}")

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futures = {ex.submit(process_row, r): i for i, r in enumerate(rows)}
        done = 0
        for fut in as_completed(futures):
            i = futures[fut]
            rows[i] = fut.result()
            done += 1
            if done % 100 == 0:
                print(f"    进度 {done}/{len(rows)}")

    print("▸ 补全后缺失:")
    for f in ["institution", "publish_date", "report_pages", "strategy_type"]:
        print(f"    {f:<16s} {count_missing(f)}")

    huayuan_still = sum(1 for r in rows if (r.get("institution") or "") == "华源证券")
    print(f"▸ 现在仍标记为华源证券: {huayuan_still} (应 <= 7)")

    if args.dry_run:
        print("[DRY-RUN] 不写回")
        return

    if not BACKUP_PATH.exists():
        shutil.copy2(CSV_PATH, BACKUP_PATH)
        print(f"▸ 备份: {BACKUP_PATH}")

    with open(CSV_PATH, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    print(f"✓ 已写回 {CSV_PATH}")


if __name__ == "__main__":
    sys.exit(main() or 0)
