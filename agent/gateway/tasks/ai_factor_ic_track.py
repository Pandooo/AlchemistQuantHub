"""AI 因子 IC 跟踪 — 每周日 20:00 自动收集 + 更新报告.

收集流程:
1. 对 13 家已知券商 + 8 个已知因子模型, 调 gangtise-kb 向量检索 (近 14 天)
2. 调 gangtise-file 研报检索 (金融工程类别, 近 14 天, AI/深度学习关键词)
3. 从结果摘要中 regex 提取 IC/RankIC 数值 (排除 ICIR)
4. 与现有 HTML 报告数据点比对, 提取新增数据点
5. 更新 tmp/glm/ai_factor_ic_tracking.html JavaScript 数据数组
6. 保存原始结果到 tmp/glm/ic_tracking_raw/<date>.json
7. 日志落 logs/ai_factor_ic_track/

入口:
    python -m agent.gateway.tasks.ai_factor_ic_track           # 正式跑
    python -m agent.gateway.tasks.ai_factor_ic_track --dry-run # 仅收集+展示, 不改 HTML

退出码: 0=成功(无新数据或有新数据已更新), 1=部分告警, 2=严重错误
"""
from __future__ import annotations

import argparse
import datetime
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
VENV_PYTHON = str(PROJECT_ROOT / ".venv" / "bin" / "python3")
KB_SCRIPT = str(PROJECT_ROOT / "agent" / "skills" / "data" / "gangtise-kb" / "scripts" / "kb.py")
FILE_SCRIPT = str(PROJECT_ROOT / "agent" / "skills" / "data" / "gangtise-file" / "scripts" / "report.py")
HTML_PATH = PROJECT_ROOT / "tmp" / "glm" / "ai_factor_ic_tracking.html"
RAW_DIR = PROJECT_ROOT / "tmp" / "glm" / "ic_tracking_raw"
LOG_DIR = PROJECT_ROOT / "logs" / "ai_factor_ic_track"

SEARCH_DAYS = 14

# ── 已知跟踪序列 (对应 HTML JavaScript 数组) ──────────────────────────────

TRACKED_SERIES = [
    {
        "broker": "西南证券",
        "factor": "GAN_GRU",
        "js_var": "G",
        "metric_label": "近一年 IC",
        "queries": [
            "西南证券 GAN_GRU 机器学习因子选股月报 IC",
            "西南证券 机器学习因子选股月报 近一年 IC",
        ],
        "frequency": "m",
    },
    {
        "broker": "广发证券",
        "factor": "DL_1",
        "js_var": "D",
        "metric_label": "近一年 RankIC",
        "queries": [
            "广发证券 DL_1 Alpha因子跟踪 RankIC",
            "广发证券 Alpha因子跟踪周报 DL_1 RankIC",
        ],
        "frequency": "w",
    },
    {
        "broker": "华泰证券",
        "factor": "全频段融合因子",
        "js_var": "H2",
        "metric_label": "5日 RankIC",
        "queries": [
            "华泰证券 AI量价 量化投资周报 RankIC",
            "华泰证券 全频段融合因子 RankIC",
        ],
        "frequency": "w",
    },
    {
        "broker": "国金证券",
        "factor": "MBGRU+LGBM",
        "js_var": "J",
        "metric_label": "IC均值",
        "queries": [
            "国金证券 主动量化组合跟踪 机器学习 IC",
            "国金证券 MBGRU LGBM 机器学习因子 IC",
        ],
        "frequency": "m",
    },
]

# ── 散点跟踪 (非时序线, 按需追加到 A 数组) ───────────────────────────────

SCATTER_FACTORS = [
    {"broker": "华源证券", "factor": "Score_v3fast", "queries": ["华源证券 Score_v3fast 深度学习因子周报"]},
    {"broker": "中邮证券", "factor": "GRU", "queries": ["中邮证券 因子周报 深度学习 GRU"]},
    {"broker": "天风证券", "factor": "因子选股", "queries": ["天风证券 因子选股双周报 机器学习"]},
    {"broker": "东方证券", "factor": "DFQ-FactorGCL", "queries": ["东方证券 DFQ FactorGCL 深度学习"]},
    {"broker": "开源证券", "factor": "GRU+GAT", "queries": ["开源证券 GRU GAT 深度学习因子"]},
    {"broker": "财通证券", "factor": "知识蒸馏", "queries": ["财通证券 知识蒸馏 AI选股 IC"]},
    {"broker": "兴业证券", "factor": "MEGA-GRU", "queries": ["兴业证券 MEGA-GRU 机器学习"]},
    {"broker": "长江证券", "factor": "筹码分布因子", "queries": ["长江证券 筹码分布因子 神经网络 RankIC"]},
    {"broker": "国泰海通", "factor": "多粒度", "queries": ["国泰海通 高频选股因子 AI"]},
    {"broker": "国盛证券", "factor": "逐笔羊群效应", "queries": ["国盛证券 量价淘金 羊群效应 RankIC"]},
]

# ── 新券商发现 (gangtise-file 研报检索) ──────────────────────────────────

DISCOVERY_INSTITUTIONS = [
    "西南证券", "华泰证券", "广发证券", "国泰海通", "国金证券",
    "华源证券", "中邮证券", "天风证券", "东方证券", "开源证券",
    "财通证券", "兴业证券", "长江证券", "国盛证券",
    "海通证券", "招商证券", "中信证券", "申万宏源", "中信建投",
    "中国银河", "中泰证券", "东吴证券", "浙商证券", "华安证券",
    "西部证券", "华创证券", "民生证券", "信达证券", "华西证券",
]

DISCOVERY_KEYWORDS = ["AI因子", "深度学习因子", "机器学习因子选股", "神经网络因子"]

# ── IC 提取 ──────────────────────────────────────────────────────────────

_ICIR_RE = re.compile(r"(?:Rank)?ICIR", re.IGNORECASE)

# 近一年 IC/RankIC + 百分比
_IC_PCT_RE = re.compile(
    r"(?:近(?:一年|1年|12个月))?\s*"
    r"(?:RankIC|rank\s*IC|IC)"
    r"\s*(?:均值|系数|mean)?"
    r"\s*[:：]?\s*"
    r"(\d{1,2}\.\d{1,2}|\d{1,2})\s*%"
)

# 5日 RankIC (可能小数或百分比, 支持 3-4 位小数如 0.116)
_RANKIC_5D_RE = re.compile(
    r"5\s*日\s*RankIC\s*[:：]?\s*(\d{1,2}\.\d{1,4}|\d{1,2})"
)

# RankIC 小数格式 0.116 → 11.6% (排除 5日 RankIC, 已由上方处理)
_RANKIC_DEC_RE = re.compile(
    r"(?<!日 )RankIC\s*[:：]?\s*0\.(\d{2,4})"
)


def extract_ic_from_snippet(text: str) -> list[dict]:
    """从研报摘要文本中提取 IC/RankIC 数值.

    返回: [{value: float, metric: str, raw: str}, ...]
    排除 ICIR / RankICIR 值.
    """
    if not text:
        return []

    results = []
    for line in text.split("\n"):
        # 移除 ICIR / RankICIR 提及 (但不跳过整行 — 同行可能有有效 IC 值)
        line_clean = _ICIR_RE.sub("", line)
        # 拆分子句, 只跳过含 "超额" / "年化" 等非 IC 指标的子句
        clauses = re.split(r"[，。；,;]", line_clean)
        for clause in clauses:
            if any(kw in clause for kw in ("超额", "年化", "收益率", "波动", "回撤", "夏普")):
                continue

            # 近一年 IC/RankIC + 百分比
            for m in _IC_PCT_RE.finditer(clause):
                val = float(m.group(1))
                if 0 < val <= 30:
                    metric = "近一年 IC" if "近" in clause or "一年" in clause or "1年" in clause or "12个月" in clause else "IC"
                    if "Rank" in clause or "rank" in clause:
                        metric = "近一年 RankIC" if "近" in clause else "RankIC"
                    results.append({"value": val, "metric": metric, "raw": clause.strip()[:200]})

            # 5日 RankIC
            for m in _RANKIC_5D_RE.finditer(clause):
                val = float(m.group(1))
                if val < 1:
                    val = val * 100  # 小数转百分比
                if 0 < val <= 30:
                    results.append({"value": round(val, 2), "metric": "5日 RankIC", "raw": clause.strip()[:200]})

            # RankIC 小数格式
            for m in _RANKIC_DEC_RE.finditer(clause):
                frac = m.group(1)
                val = float(f"0.{frac}") * 100
                if 0 < val <= 30:
                    results.append({"value": round(val, 2), "metric": "RankIC", "raw": clause.strip()[:200]})

    # 去重 (相同 value+metric 只保留一个)
    seen = set()
    unique = []
    for r in results:
        key = (r["value"], r["metric"])
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


# ── Gangtise CLI 调用 ─────────────────────────────────────────────────────


def _run_cli(script: str, args: list[str]) -> str:
    """调用 gangtise CLI, 返回 stdout."""
    cmd = [VENV_PYTHON, script] + args
    logger.info("CLI: %s %s", os.path.basename(script), " ".join(args[:4]))
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=120,
            cwd=str(PROJECT_ROOT),
        )
        if result.returncode != 0:
            logger.error("CLI 返回码 %s: %s", result.returncode, result.stderr[:500])
            return ""
        return result.stdout
    except subprocess.TimeoutExpired:
        logger.error("CLI 超时: %s", " ".join(args[:2]))
        return ""
    except Exception as e:
        logger.error("CLI 异常: %s", e)
        return ""


def run_gangtise_kb(query: str, start_date: str, end_date: str, limit: int = 10) -> list[dict]:
    """调 gangtise-kb, 返回结构化结果."""
    output = _run_cli(KB_SCRIPT, [
        "-q", query,
        "-sd", start_date,
        "-ed", end_date,
        "--file-types", "研究报告",
        "-l", str(limit),
    ])
    if not output:
        return []
    return _parse_kb_output(output)


def run_gangtise_file(
    institutions: list[str] | None,
    keyword: str,
    start_date: str,
    end_date: str,
    limit: int = 20,
) -> list[dict]:
    """调 gangtise-file, 返回结构化结果."""
    args = [
        "-k", keyword,
        "-sd", start_date,
        "-ed", end_date,
        "-l", str(limit),
        "--category-list", "金融工程",
        "--search-type", "1",
        "--rank-type", "2",
    ]
    if institutions:
        args.extend(["--institutions", ",".join(institutions)])
    output = _run_cli(FILE_SCRIPT, args)
    if not output:
        return []
    return _parse_file_output(output)


# ── 输出解析 ──────────────────────────────────────────────────────────────

_RECORD_SPLIT_RE = re.compile(r"\n\n---\n\n")
_TITLE_RE = re.compile(r"标题：(.+)")
_TIME_RE = re.compile(r"文件时间：(.+)")
_SNIPPET_RE = re.compile(r'摘要："""\n(.*?)\n"""', re.DOTALL)
_FILEID_RE = re.compile(r"file-id：(.+)")
_BROKER_RE = re.compile(r"来源机构：(.+)")


def _parse_kb_output(output: str) -> list[dict]:
    """解析 gangtise-kb markdown 输出为结构化数据."""
    records = []
    for block in _RECORD_SPLIT_RE.split(output):
        title_m = _TITLE_RE.search(block)
        if not title_m:
            continue
        time_m = _TIME_RE.search(block)
        snippet_m = _SNIPPET_RE.search(block)
        fileid_m = _FILEID_RE.search(block)
        records.append({
            "title": title_m.group(1).strip(),
            "date": (time_m.group(1).strip() if time_m else "")[:10],
            "snippet": snippet_m.group(1).strip() if snippet_m else "",
            "file_id": fileid_m.group(1).strip() if fileid_m else "",
            "source": "gangtise-kb",
        })
    return records


def _parse_file_output(output: str) -> list[dict]:
    """解析 gangtise-file markdown 输出为结构化数据."""
    records = []
    for block in _RECORD_SPLIT_RE.split(output):
        title_m = _TITLE_RE.search(block)
        if not title_m:
            continue
        time_m = _TIME_RE.search(block)
        snippet_m = _SNIPPET_RE.search(block)
        fileid_m = _FILEID_RE.search(block)
        broker_m = _BROKER_RE.search(block)
        records.append({
            "title": title_m.group(1).strip(),
            "date": (time_m.group(1).strip() if time_m else "")[:10],
            "snippet": snippet_m.group(1).strip() if snippet_m else "",
            "file_id": fileid_m.group(1).strip() if fileid_m else "",
            "broker": broker_m.group(1).strip() if broker_m else "",
            "source": "gangtise-file",
        })
    return records


# ── HTML 数据数组解析与更新 ───────────────────────────────────────────────

_LINE_ARRAY_RE = {
    "G": re.compile(r"const\s+G\s*=\s*\[(.*?)\]\s*;", re.DOTALL),
    "D": re.compile(r"const\s+D\s*=\s*\[(.*?)\]\s*;", re.DOTALL),
    "H2": re.compile(r"const\s+H2\s*=\s*\[(.*?)\]\s*;", re.DOTALL),
    "J": re.compile(r"const\s+J\s*=\s*\[(.*?)\]\s*;", re.DOTALL),
}
_SCATTER_ARRAY_RE = re.compile(r"const\s+A\s*=\s*\[(.*?)\]\s*;", re.DOTALL)
_LINE_POINT_RE = re.compile(r'\["(\d{4}-\d{2})"\s*,\s*([\d.]+)\]')
_SCATTER_POINT_RE = re.compile(
    r'\["(\d{4}-\d{2})"\s*,\s*([\d.]+)\s*,\s*"([^"]*)"\s*,\s*"([^"]*)"\s*,\s*"([^"]*)"\s*,\s*"([wm])"\]'
)
_DATE_FOOTER_RE = re.compile(r"DATE\s*·\s*(\d{4}-\d{2}-\d{2})")


def parse_html_arrays(html: str) -> dict:
    """解析 HTML 中的 JavaScript 数据数组.

    返回: {line_arrays: {var: [(date, value), ...]}, scatter: [(date, ic, factor, broker, metric, freq), ...]}
    """
    line_arrays = {}
    for var, pattern in _LINE_ARRAY_RE.items():
        m = pattern.search(html)
        if m:
            points = [(m2.group(1), float(m2.group(2))) for m2 in _LINE_POINT_RE.finditer(m.group(1))]
            line_arrays[var] = points

    scatter = []
    m = _SCATTER_ARRAY_RE.search(html)
    if m:
        scatter = [m2.groups() for m2 in _SCATTER_POINT_RE.finditer(m.group(1))]

    return {"line_arrays": line_arrays, "scatter": scatter}


def _format_line_array(var: str, points: list[tuple[str, float]]) -> str:
    """格式化时序线数组为 JavaScript 代码."""
    items = ", ".join(f'["{d}",{v}]' for d, v in points)
    return f"const {var}=[\n    {items}\n  ];"


def _format_scatter_array(points: list[tuple]) -> str:
    """格式化散点数组为 JavaScript 代码."""
    items = ",\n    ".join(
        f'["{p[0]}",{p[1]},"{p[2]}","{p[3]}","{p[4]}","{p[5]}"]' for p in points
    )
    return f"const A=[\n    {items}\n  ];"


def update_html(html: str, line_updates: dict, scatter_additions: list[tuple]) -> str:
    """更新 HTML 中的 JavaScript 数据数组.

    line_updates: {var: [(date, value), ...]} — 追加到时序线
    scatter_additions: [(date, ic, factor, broker, metric, freq), ...] — 追加到散点
    """
    for var, new_points in line_updates.items():
        pattern = _LINE_ARRAY_RE.get(var)
        if not pattern:
            continue
        m = pattern.search(html)
        if not m:
            continue
        existing = [(m2.group(1), float(m2.group(2))) for m2 in _LINE_POINT_RE.finditer(m.group(1))]
        existing_dates = {d for d, _ in existing}
        for d, v in new_points:
            if d not in existing_dates:
                existing.append((d, v))
                existing_dates.add(d)
                logger.info("新增 %s 数据点: [%s, %s]", var, d, v)
        existing.sort(key=lambda x: x[0])
        new_code = _format_line_array(var, existing)
        html = pattern.sub(new_code, html)

    if scatter_additions:
        m = _SCATTER_ARRAY_RE.search(html)
        if m:
            existing = [m2.groups() for m2 in _SCATTER_POINT_RE.finditer(m.group(1))]
            existing_keys = {(p[0], p[2], p[3]) for p in existing}
            for p in scatter_additions:
                key = (p[0], p[2], p[3])
                if key not in existing_keys:
                    existing.append(p)
                    existing_keys.add(key)
                    logger.info("新增散点: %s", p)
            new_code = _format_scatter_array(existing)
            html = _SCATTER_ARRAY_RE.sub(new_code, html)

    # 更新日期
    today = datetime.date.today().strftime("%Y-%m-%d")
    html = _DATE_FOOTER_RE.sub(f"DATE · {today}", html)

    return html


# ── 主流程 ────────────────────────────────────────────────────────────────


def main() -> int:
    parser = argparse.ArgumentParser(description="AI 因子 IC 跟踪报告自动更新")
    parser.add_argument("--dry-run", action="store_true", help="仅收集+展示, 不改 HTML")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    today = datetime.date.today()
    start_date = (today - datetime.timedelta(days=SEARCH_DAYS)).strftime("%Y-%m-%d")
    end_date = today.strftime("%Y-%m-%d")

    logger.info("=== AI因子IC跟踪 ===")
    logger.info("搜索区间: %s ~ %s", start_date, end_date)

    all_raw: list[dict] = []
    line_updates: dict[str, list[tuple[str, float]]] = {}
    scatter_additions: list[tuple] = []
    new_reports_count = 0
    errors = 0

    # 1. 跟踪序列 — gangtise-kb 搜索
    for series in TRACKED_SERIES:
        for query in series["queries"]:
            results = run_gangtise_kb(query, start_date, end_date, limit=10)
            for r in results:
                r["query"] = query
                r["broker"] = series["broker"]
                r["factor"] = series["factor"]
                r["series_var"] = series["js_var"]
                all_raw.append(r)

                ic_values = extract_ic_from_snippet(r["snippet"])
                if ic_values:
                    best = ic_values[0]
                    date_month = r["date"][:7]
                    line_updates.setdefault(series["js_var"], []).append(
                        (date_month, best["value"])
                    )
                    logger.info(
                        "[%s/%s] %s → %s = %s%% (%s)",
                        series["broker"], series["factor"], r["title"][:40],
                        series["js_var"], best["value"], best["metric"],
                    )
                    new_reports_count += 1

    # 2. 散点因子 — gangtise-kb 搜索
    for sf in SCATTER_FACTORS:
        for query in sf["queries"]:
            results = run_gangtise_kb(query, start_date, end_date, limit=5)
            for r in results:
                r["query"] = query
                r["broker"] = sf["broker"]
                r["factor"] = sf["factor"]
                r["series_var"] = "A"
                all_raw.append(r)

                ic_values = extract_ic_from_snippet(r["snippet"])
                if ic_values:
                    best = ic_values[0]
                    date_month = r["date"][:7]
                    scatter_additions.append((
                        date_month, best["value"],
                        sf["factor"], sf["broker"],
                        best["metric"], "m",
                    ))
                    new_reports_count += 1

    # 3. 新券商发现 — gangtise-file 研报检索
    discovery_results: list[dict] = []
    for keyword in DISCOVERY_KEYWORDS:
        results = run_gangtise_file(
            institutions=DISCOVERY_INSTITUTIONS,
            keyword=keyword,
            start_date=start_date,
            end_date=end_date,
            limit=30,
        )
        for r in results:
            r["query"] = keyword
            r["discovery"] = True
            all_raw.append(r)
            discovery_results.append(r)

    # 4. 保存原始数据
    raw_path = RAW_DIR / f"{today.strftime('%Y%m%d')}.json"
    with open(raw_path, "w", encoding="utf-8") as f:
        json.dump(all_raw, f, ensure_ascii=False, indent=2)
    logger.info("原始数据保存: %s (%d 条)", raw_path, len(all_raw))

    # 5. 新券商检测
    known_brokers = {s["broker"] for s in TRACKED_SERIES} | {sf["broker"] for sf in SCATTER_FACTORS}
    new_brokers = set()
    for r in discovery_results:
        broker = r.get("broker", "")
        if broker and broker not in known_brokers:
            ic_values = extract_ic_from_snippet(r.get("snippet", ""))
            if ic_values:
                new_brokers.add(broker)
                logger.info("[新券商] %s: %s → IC=%s%%", broker, r["title"][:40], ic_values[0]["value"])

    # 6. 更新 HTML
    updated = False
    if not args.dry_run and (line_updates or scatter_additions):
        if HTML_PATH.exists():
            html = HTML_PATH.read_text(encoding="utf-8")
            html = update_html(html, line_updates, scatter_additions)
            HTML_PATH.write_text(html, encoding="utf-8")
            logger.info("HTML 已更新: %s", HTML_PATH)
            updated = True
        else:
            logger.error("HTML 文件不存在: %s", HTML_PATH)
            errors += 1
    elif args.dry_run and (line_updates or scatter_additions):
        logger.info("[dry-run] 跳过 HTML 更新")
        for var, points in line_updates.items():
            for d, v in points:
                logger.info("  [dry-run] %s: [%s, %s]", var, d, v)
        for p in scatter_additions:
            logger.info("  [dry-run] A: %s", p)

    # 7. 汇总
    total_queries = sum(len(s["queries"]) for s in TRACKED_SERIES) + sum(len(sf["queries"]) for sf in SCATTER_FACTORS) + len(DISCOVERY_KEYWORDS)
    print(f"\n=== AI因子IC跟踪 汇总 ===")
    print(f"搜索区间: {start_date} ~ {end_date}")
    print(f"搜索: {total_queries} queries, {len(DISCOVERY_INSTITUTIONS)} institutions")
    print(f"原始报告: {len(all_raw)} 条 (含 {len(discovery_results)} 条发现)")
    print(f"新IC数据点: {sum(len(v) for v in line_updates.values())} 时序线 + {len(scatter_additions)} 散点")
    if new_brokers:
        print(f"新券商: {', '.join(new_brokers)}")
    print(f"HTML: {'已更新' if updated else '未更新'}")
    print(f"日志: {LOG_DIR}/")

    if errors > 0:
        return 2
    if new_brokers:
        return 1  # 有新券商需人工审核
    return 0


if __name__ == "__main__":
    sys.exit(main())
