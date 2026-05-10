#!/usr/bin/env python3
"""经验池审计脚本。

对 .data/experience/{domain}/{user}/entries/*.md 扫描 6 类健康问题:
  A1 同 tag 多文件 / 高标题相似度 → 合并候选
  A2 单因子来源 + 结论含专名数值 → corner case 降级候选
  A3 冲突未标注 (基于关键词交叉启发式) → 冲突候选
  A4 时效过期 (涉及源码已无引用的模块/字段) → 过期候选
  A5 0 引用 + 创建 ≥30 天 + 单因子来源 → 僵尸候选
  A6 keywords 缺失/过短 → 补全候选

输出: .data/experience/{domain}/{user}/AUDIT_REPORT.md
配套 SKILL.md 的 audit action 使用。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path


ROOT = Path(__file__).resolve().parents[5]
EXP_DIR = ROOT / ".data" / "experience"
CITATIONS_PATH = EXP_DIR / "citations.jsonl"

# A1 阈值
SIMILARITY_THRESHOLD = 0.70

# A2 corner case 启发式关键词 (结论里出现这些往往是具体数值/场景)
CORNER_HINTS_RE = re.compile(
    r"(\d{4}[-/年]\d{1,2}[-/月]?|"
    r"\d+\.\d+%|"
    r"bulletintype|"
    r"enddate|"
    r"v\d+_\d{8}|"
    r"porter_five|competitive_advantage|macro_dynamic|pb_roe|brinson_)"
)

# A5 僵尸阈值
ZOMBIE_AGE_DAYS = 30


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """简易 frontmatter 解析器, 只处理本 skill 使用的几个字段。"""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    raw = text[3:end].strip()
    body = text[end + 4 :].lstrip("\n")
    meta: dict = {}
    for line in raw.splitlines():
        line = line.rstrip()
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key == "keywords":
            inner = val.strip("[]").strip()
            if inner:
                meta[key] = [s.strip().strip('"').strip("'") for s in inner.split(",") if s.strip()]
            else:
                meta[key] = []
        else:
            meta[key] = val
    return meta, body


def extract_title(body: str) -> str:
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def extract_conclusion(body: str) -> str:
    for line in body.splitlines():
        l = line.strip()
        if l.startswith("- 结论"):
            return l
    return ""


def load_entries(entries_dir: Path) -> list[dict]:
    rows: list[dict] = []
    for path in sorted(entries_dir.glob("*.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except Exception:
            continue
        meta, body = parse_frontmatter(text)
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        try:
            git_add = subprocess.check_output(
                ["git", "log", "--diff-filter=A", "--format=%aI", "--", str(path.relative_to(ROOT))],
                text=True,
                cwd=ROOT,
                stderr=subprocess.DEVNULL,
            ).strip().splitlines()
            ctime = datetime.fromisoformat(git_add[-1]) if git_add else mtime
        except Exception:
            ctime = mtime
        rows.append({
            "file": path.name,
            "path": path,
            "tag": meta.get("tag", ""),
            "category": meta.get("category", ""),
            "sources": meta.get("sources", ""),
            "keywords": meta.get("keywords", []) if isinstance(meta.get("keywords"), list) else [],
            "title": extract_title(body),
            "conclusion": extract_conclusion(body),
            "body": body,
            "created_at": ctime,
            "mtime": mtime,
        })
    return rows


def load_citation_counts() -> Counter:
    counts: Counter = Counter()
    if not CITATIONS_PATH.exists():
        return counts
    for line in CITATIONS_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        counts[r.get("entry_file", "")] += 1
    return counts


def audit_a1_same_tag(entries: list[dict]) -> list[tuple[str, list[str]]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for e in entries:
        if e["tag"]:
            groups[e["tag"]].append(e["file"])
    return sorted(
        [(tag, files) for tag, files in groups.items() if len(files) >= 2],
        key=lambda x: -len(x[1]),
    )


def audit_a1_similar_titles(entries: list[dict]) -> list[tuple[str, str, float]]:
    pairs: list[tuple[str, str, float]] = []
    for i, a in enumerate(entries):
        if not a["title"]:
            continue
        for b in entries[i + 1 :]:
            if not b["title"]:
                continue
            if a["tag"] and a["tag"] == b["tag"]:
                continue  # 已在 A1-tag 组中
            ratio = SequenceMatcher(None, a["title"], b["title"]).ratio()
            if ratio >= SIMILARITY_THRESHOLD:
                pairs.append((a["file"], b["file"], ratio))
    return sorted(pairs, key=lambda x: -x[2])


def audit_a2_corner_case(entries: list[dict]) -> list[dict]:
    flagged: list[dict] = []
    for e in entries:
        src = e["sources"] or ""
        single_source = src and "," not in src and "；" not in src and ";" not in src
        title_plus_concl = (e["title"] or "") + " " + (e["conclusion"] or "")
        has_specific = bool(CORNER_HINTS_RE.search(title_plus_concl))
        if single_source and has_specific:
            flagged.append(e)
    return flagged


def audit_a3_conflict(entries: list[dict]) -> list[tuple[str, str, str]]:
    """启发式: 标题中同时出现 '禁/不要/避免' 与 '必须/推荐/应' 的同主题对。"""
    neg_re = re.compile(r"(禁|不要|避免|反模式|陷阱|不可|失效)")
    pos_re = re.compile(r"(必须|应|推荐|标准|优先|有效)")
    conflicts: list[tuple[str, str, str]] = []
    for i, a in enumerate(entries):
        for b in entries[i + 1 :]:
            # 主题关键词交集 ≥ 2
            ak = set(a["keywords"] or []) | {a["tag"]}
            bk = set(b["keywords"] or []) | {b["tag"]}
            common = {k for k in (ak & bk) if k and k not in {""}}
            if len(common) < 1:
                continue
            a_neg = bool(neg_re.search(a["title"])) or bool(neg_re.search(a["conclusion"]))
            a_pos = bool(pos_re.search(a["title"])) or bool(pos_re.search(a["conclusion"]))
            b_neg = bool(neg_re.search(b["title"])) or bool(neg_re.search(b["conclusion"]))
            b_pos = bool(pos_re.search(b["title"])) or bool(pos_re.search(b["conclusion"]))
            if (a_neg and b_pos) or (a_pos and b_neg):
                conflicts.append((a["file"], b["file"], "|".join(sorted(common))))
    return conflicts


def audit_a4_stale(entries: list[dict]) -> list[dict]:
    """扫描 body 中 `backtick`/quant_core.xxx 模块引用是否在源码中仍存在。"""
    module_re = re.compile(r"`(quant_core\.[a-zA-Z0-9_\.]+|factor\.[a-zA-Z0-9_\.]+|data\.pipeline\.[a-zA-Z0-9_\.]+)`")
    stale: list[dict] = []
    for e in entries:
        modules = set(module_re.findall(e["body"]))
        bad: list[str] = []
        for m in modules:
            candidate = ROOT / m.replace(".", "/")
            if candidate.exists() or candidate.with_suffix(".py").exists():
                continue
            bad.append(m)
        if bad:
            e_copy = dict(e)
            e_copy["stale_refs"] = bad
            stale.append(e_copy)
    return stale


def audit_a5_zombie(entries: list[dict], citations: Counter, now: datetime) -> list[dict]:
    zombies: list[dict] = []
    for e in entries:
        cited = citations.get(e["file"], 0)
        age_days = (now - e["created_at"]).days
        src = e["sources"] or ""
        single = src and "," not in src and "；" not in src and ";" not in src
        if cited == 0 and age_days >= ZOMBIE_AGE_DAYS and single:
            zombies.append({**e, "age_days": age_days})
    return sorted(zombies, key=lambda x: -x["age_days"])


def audit_a6_keywords(entries: list[dict]) -> list[dict]:
    flagged: list[dict] = []
    for e in entries:
        kws = e["keywords"] or []
        tag = e["tag"] or ""
        if not kws:
            flagged.append({**e, "reason": "keywords 为空"})
        elif len(kws) == 1 and (kws[0] == tag or kws[0].lower() == tag.lower()):
            flagged.append({**e, "reason": "keywords 仅含 tag 本身"})
        elif len(kws) < 2:
            flagged.append({**e, "reason": "keywords 少于 2 个"})
    return flagged


def render_report(
    user: str,
    entries: list[dict],
    a1_tag_groups: list[tuple[str, list[str]]],
    a1_sim_pairs: list[tuple[str, str, float]],
    a2: list[dict],
    a3: list[tuple[str, str, str]],
    a4: list[dict],
    a5: list[dict],
    a6: list[dict],
    citations: Counter,
) -> str:
    today = datetime.now().strftime("%Y-%m-%d")
    total = len(entries)
    categories = Counter(e["category"] for e in entries)
    no_cite = sum(1 for e in entries if citations.get(e["file"], 0) == 0)

    lines: list[str] = []
    lines.append(f"# 经验池审计报告 — {user}")
    lines.append("")
    lines.append(f"> 审计时间: {today} | 总条目: {total} | 0 引用: {no_cite} / {total}")
    lines.append("")
    lines.append("## 汇总")
    lines.append("")
    lines.append(f"- 总条目: **{total}** (成功 {categories.get('成功经验', 0)} / 失败 {categories.get('失败经验', 0)} / 理论 {categories.get('理论经验', 0)})")
    lines.append(f"- A1 同 tag 多文件: **{len(a1_tag_groups)}** 组")
    lines.append(f"- A1 高相似标题对: **{len(a1_sim_pairs)}** 对 (相似度 ≥ {SIMILARITY_THRESHOLD})")
    lines.append(f"- A2 corner case 候选: **{len(a2)}** 条")
    lines.append(f"- A3 冲突候选: **{len(a3)}** 对 (启发式, 需人工复核)")
    lines.append(f"- A4 时效过期候选: **{len(a4)}** 条 (引用了已删除模块)")
    lines.append(f"- A5 僵尸候选: **{len(a5)}** 条 (0 引用 + 单策略 + ≥{ZOMBIE_AGE_DAYS}天)")
    lines.append(f"- A6 keywords 缺失: **{len(a6)}** 条")
    lines.append("")

    def _row(e: dict, extra: str = "") -> str:
        title = (e.get("title") or "").replace("|", "\\|")[:80]
        src = (e.get("sources") or "").replace("|", "\\|")[:50]
        cat = e.get("category") or ""
        cites = citations.get(e["file"], 0) if isinstance(e, dict) else 0
        base = f"| {e['file']} | {cat} | {src} | {cites} | {title}"
        if extra:
            base += f" | {extra}"
        base += " |"
        return base

    # A1 同 tag
    lines.append("## A1a. 同 tag 多文件 (合并候选)")
    lines.append("")
    if a1_tag_groups:
        lines.append("| tag | 文件数 | 文件列表 |")
        lines.append("|-----|-------|---------|")
        for tag, files in a1_tag_groups:
            lines.append(f"| {tag} | {len(files)} | {', '.join(files)} |")
    else:
        lines.append("*无*")
    lines.append("")

    # A1 相似标题
    lines.append("## A1b. 跨 tag 高相似标题对 (合并候选)")
    lines.append("")
    if a1_sim_pairs:
        lines.append("| 文件 A | 文件 B | 相似度 |")
        lines.append("|-------|-------|--------|")
        for a, b, r in a1_sim_pairs[:50]:
            lines.append(f"| {a} | {b} | {r:.2f} |")
        if len(a1_sim_pairs) > 50:
            lines.append(f"| ... | ... | (共 {len(a1_sim_pairs)} 对, 仅显示前 50) |")
    else:
        lines.append("*无*")
    lines.append("")

    # A2 corner case
    lines.append("## A2. Corner Case 降级候选 (单策略来源 + 结论含专名数值)")
    lines.append("")
    if a2:
        lines.append("| 文件 | 类别 | 来源 | 引用数 | 标题 |")
        lines.append("|------|------|------|-------|------|")
        for e in a2:
            lines.append(_row(e))
    else:
        lines.append("*无*")
    lines.append("")

    # A3 冲突
    lines.append("## A3. 潜在冲突候选 (启发式)")
    lines.append("")
    if a3:
        lines.append("| 文件 A | 文件 B | 交叉关键词 |")
        lines.append("|-------|-------|-----------|")
        for a, b, kw in a3:
            lines.append(f"| {a} | {b} | {kw} |")
    else:
        lines.append("*无*")
    lines.append("")

    # A4 过期
    lines.append("## A4. 时效过期候选 (引用已删除模块)")
    lines.append("")
    if a4:
        lines.append("| 文件 | 过期引用 | 标题 |")
        lines.append("|------|---------|------|")
        for e in a4:
            lines.append(f"| {e['file']} | {', '.join(e['stale_refs'])} | {(e['title'] or '')[:80]} |")
    else:
        lines.append("*无*")
    lines.append("")

    # A5 僵尸
    lines.append(f"## A5. 僵尸候选 (0 引用 + 单策略来源 + 创建 ≥{ZOMBIE_AGE_DAYS} 天)")
    lines.append("")
    if a5:
        lines.append("| 文件 | 类别 | 来源 | 引用数 | 天数 | 标题 |")
        lines.append("|------|------|------|-------|------|------|")
        for e in a5:
            title = (e.get("title") or "").replace("|", "\\|")[:80]
            src = (e.get("sources") or "").replace("|", "\\|")[:50]
            lines.append(f"| {e['file']} | {e.get('category','')} | {src} | 0 | {e['age_days']} | {title} |")
    else:
        lines.append("*无*")
    lines.append("")

    # A6 keywords
    lines.append("## A6. keywords 缺失候选")
    lines.append("")
    if a6:
        lines.append("| 文件 | 原因 | 现 keywords | 建议 (从标题抽取) |")
        lines.append("|------|------|-------------|-----------------|")
        for e in a6:
            suggested = extract_keyword_suggestions(e)
            kws = ", ".join(e.get("keywords") or [])
            lines.append(f"| {e['file']} | {e['reason']} | {kws} | {', '.join(suggested)} |")
    else:
        lines.append("*无*")
    lines.append("")

    lines.append("## 处置建议 (AI 须对每组给出明确动作)")
    lines.append("")
    lines.append("对 A1/A1b 中每组选择 **merge** 的主 entry, 其余并入 ## 更新 后删除。")
    lines.append("对 A2 每条选择 **demote** (移入 strategies/{name}_{ver}.md) 或 **keep** (理论足够通用)。")
    lines.append("对 A3 每对通过 AskUserQuestion 让用户裁决。")
    lines.append("对 A4 每条 **deprecate** (移入 entries/_deprecated/ 并加 deprecated_at)。")
    lines.append("对 A5 每条通过 AskUserQuestion 让用户确认 **deprecate** / **keep**。")
    lines.append("对 A6 每条直接 **patch-keywords**。")
    lines.append("")
    lines.append("处置完成后更新 SUMMARY.md 统计与条目索引, 并写入 events/ 日志。")

    return "\n".join(lines) + "\n"


def extract_keyword_suggestions(entry: dict) -> list[str]:
    title = entry.get("title") or ""
    m = re.search(r"\[([^\]]+)\]\s*(.*)", title)
    if m:
        tag_part = m.group(1).strip()
        tail = m.group(2).strip()
        toks = re.split(r"[，,；;：: \t]+", tail)
        out = [tag_part] + [t for t in toks if 2 <= len(t) <= 12][:3]
        return out[:4]
    return [entry.get("tag", "")][:1]


def main() -> int:
    parser = argparse.ArgumentParser(description="经验池健康审计")
    parser.add_argument("--user", help="用户名; 默认 git config user.name")
    parser.add_argument("--json", action="store_true", help="仅输出机器可读 JSON 汇总, 不写报告")
    parser.add_argument("--all-users", action="store_true", help="遍历 .data/experience/{domain}/ 下所有用户目录")
    parser.add_argument("--domain", default="factor", help="经验域 (factor/strategy/shared, 默认 factor)")
    args = parser.parse_args()

    domain_dir = EXP_DIR / args.domain
    if args.all_users:
        users = [p.name for p in domain_dir.iterdir() if p.is_dir() and (p / "entries").exists()] if domain_dir.exists() else []
    else:
        user = args.user
        if not user:
            try:
                user = subprocess.check_output(
                    ["git", "config", "user.name"], text=True, cwd=ROOT
                ).strip()
            except Exception:
                import os
                user = os.environ.get("USER", "unknown")
        users = [user]

    summaries: list[dict] = []
    for user in users:
        user_dir = domain_dir / user
        entries_dir = user_dir / "entries"
        if not entries_dir.exists():
            summaries.append({"user": user, "error": "entries/ 不存在"})
            continue

        entries = load_entries(entries_dir)
        if not entries:
            summaries.append({"user": user, "total": 0, "error": "entries/ 为空"})
            continue

        citations = load_citation_counts()
        now = datetime.now(tz=timezone.utc)

        a1_tag_groups = audit_a1_same_tag(entries)
        a1_sim_pairs = audit_a1_similar_titles(entries)
        a2 = audit_a2_corner_case(entries)
        a3 = audit_a3_conflict(entries)
        a4 = audit_a4_stale(entries)
        a5 = audit_a5_zombie(entries, citations, now)
        a6 = audit_a6_keywords(entries)

        summary = {
            "user": user,
            "total": len(entries),
            "a1_tag_groups": len(a1_tag_groups),
            "a1_sim_pairs": len(a1_sim_pairs),
            "a2_corner": len(a2),
            "a3_conflict": len(a3),
            "a4_stale": len(a4),
            "a5_zombie": len(a5),
            "a6_keywords": len(a6),
        }
        summaries.append(summary)

        if not args.json:
            report = render_report(user, entries, a1_tag_groups, a1_sim_pairs, a2, a3, a4, a5, a6, citations)
            out_path = user_dir / "AUDIT_REPORT.md"
            out_path.write_text(report, encoding="utf-8")

            print(f"=== 审计完成 user={user} ({len(entries)} 条 entry) ===")
            print(f"A1 同 tag 多文件:   {len(a1_tag_groups)} 组")
            print(f"A1 高相似标题对:   {len(a1_sim_pairs)} 对")
            print(f"A2 corner case:    {len(a2)} 条")
            print(f"A3 冲突候选:       {len(a3)} 对")
            print(f"A4 时效过期候选:   {len(a4)} 条")
            print(f"A5 僵尸候选:       {len(a5)} 条")
            print(f"A6 keywords 缺失:  {len(a6)} 条")
            print(f"报告写入: {out_path}\n")

    if args.json:
        print(json.dumps({"users": summaries}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
