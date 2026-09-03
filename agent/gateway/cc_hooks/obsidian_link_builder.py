#!/usr/bin/env python3
"""批量转换 .data/ 下 markdown 文件为 Obsidian [[wiki-link]] 格式.

功能:
1. raw/ 数据集 README: 添加导航头 + 下游 matrix 链接
2. raw/ 数据源 README: 转换内联引用为 wiki-link
3. raw/ FIELD_INDEX: 添加导航 + 章节标题链接
4. matrix/ .md: 添加上游 raw 链接
5. 结构性文档: 更新交叉引用
6. literature/ README: 添加回链导航
7. --audit [N]: 只读审计 — 分目录 wiki-link 覆盖率 + 孤岛文档清单 (前 N 个, 默认 20)

用法: .venv/bin/python3 agent/gateway/cc_hooks/obsidian_link_builder.py [--audit [N]]
"""

from __future__ import annotations

import re
from pathlib import Path

VAULT_ROOT = Path(".data")

SOURCE_NAMES = {
    "gild": "聚源",
    "ricequant": "米筐",
    "gogoal": "朝阳永续",
    "wind": "Wind",
    "mysteel": "钢联",
    "ifind": "同花顺",
    "mkt": "MKT",
    "manual": "手动数据",
    "internal": "内部计算",
    "dq_reports": "DQ 报告",
}


def vault_rel(path: Path) -> str:
    return str(path.relative_to(VAULT_ROOT)).removesuffix(".md")


def has_nav(content: str) -> bool:
    return "> 导航:" in content or "> 上游:" in content


def insert_after_heading(lines: list[str], nav_block: str) -> list[str]:
    for i, line in enumerate(lines):
        if line.startswith("# "):
            lines.insert(i + 1, "")
            for j, nl in enumerate(nav_block.split("\n")):
                lines.insert(i + 2 + j, nl)
            return lines
    lines.insert(0, nav_block)
    return lines


def find_related_matrices(source: str, dataset: str) -> list[str]:
    matrix_dir = VAULT_ROOT / "matrix"
    if not matrix_dir.exists():
        return []
    prefix = f"{source}_{dataset}"
    results = []
    for md in sorted(matrix_dir.glob("*.md")):
        if md.name == "CATALOG.md":
            continue
        stem = md.stem
        if stem == prefix or stem.startswith(prefix + "_"):
            results.append(stem)
    return results


def extract_indicator_label(matrix_stem: str, source: str, dataset: str) -> str:
    prefix = f"{source}_{dataset}_"
    if matrix_stem.startswith(prefix):
        return matrix_stem[len(prefix):]
    return matrix_stem


# ── 1. raw 数据集 README ──

def process_raw_dataset_readme(path: Path) -> bool:
    content = path.read_text(encoding="utf-8")
    if has_nav(content):
        return False

    rel = path.relative_to(VAULT_ROOT / "raw")
    parts = rel.parts  # ('source', 'dataset', ..., 'README.md')
    if len(parts) < 3:
        return False

    source = parts[0]
    source_display = SOURCE_NAMES.get(source, source)

    nav = [f"[[raw/{source}/README|← {source_display}]]"]

    # 向上搜索最近的 FIELD_INDEX
    cur = path.parent
    while cur != VAULT_ROOT / "raw" / source:
        fi = cur / "FIELD_INDEX.md"
        if fi.exists():
            nav.append(f"[[{vault_rel(fi)}|字段索引]]")
            break
        cur = cur.parent
    else:
        fi = VAULT_ROOT / "raw" / source / "FIELD_INDEX.md"
        if fi.exists():
            nav.append(f"[[{vault_rel(fi)}|字段索引]]")

    # 嵌套结构: 添加中间父级链接 (wind/fininfo/is/Q → ↑ fininfo · ↑ is)
    if len(parts) > 3:
        for i in range(1, len(parts) - 1):
            parent_readme = VAULT_ROOT / "raw" / "/".join(parts[:i + 1]) / "README.md"
            if parent_readme.exists() and parent_readme != path:
                nav.append(f"[[{vault_rel(parent_readme)}|↑ {parts[i]}]]")

    nav_line = "> 导航: " + " · ".join(nav)

    # 下游 matrix
    dataset = parts[1]
    matrices = find_related_matrices(source, dataset)
    matrix_line = ""
    if matrices:
        links = [
            f"[[matrix/{m}|{extract_indicator_label(m, source, dataset)}]]"
            for m in matrices[:8]
        ]
        matrix_line = "> 下游 matrix: " + " · ".join(links)
        if len(matrices) > 8:
            matrix_line += f" (共 {len(matrices)} 个)"

    block = nav_line
    if matrix_line:
        block += "\n" + matrix_line

    lines = content.split("\n")
    insert_after_heading(lines, block)

    # 转换内联 markdown 链接 [text](*.md) → [[wiki-link]]
    new_content = "\n".join(lines)
    new_content = _convert_inline_md_links(new_content, path)

    path.write_text(new_content, encoding="utf-8")
    return True


# ── 2. raw 数据源 README ──

def process_raw_source_readme(path: Path) -> bool:
    content = path.read_text(encoding="utf-8")
    modified = False
    source = path.parent.name

    # 添加导航
    if not has_nav(content):
        fi_part = ""
        fi = path.parent / "FIELD_INDEX.md"
        if fi.exists():
            fi_part = f" · [[raw/{source}/FIELD_INDEX|字段索引]]"
        nav = f"> 导航: [[MOC|← 数据总览]]{fi_part}"
        lines = content.split("\n")
        insert_after_heading(lines, nav)
        content = "\n".join(lines)
        modified = True

    # [FIELD_INDEX.md](FIELD_INDEX.md) → [[wiki-link]]
    content, c1 = _convert_inline_md_links_str(content, source)
    modified = modified or c1

    # 列表中 `dataset_name` → [[link]]
    content, c2 = _convert_backtick_datasets(content, source)
    modified = modified or c2

    # [text](relative/README.md) dataset links
    content, c3 = _convert_relative_dataset_links(content, source)
    modified = modified or c3

    if modified:
        path.write_text(content, encoding="utf-8")
    return modified


def _convert_inline_md_links(content: str, origin: Path) -> str:
    """转换 origin 文件中的 [text](relative.md) 为 [[wiki-link]]."""
    rel = origin.relative_to(VAULT_ROOT / "raw")
    source = rel.parts[0]

    def replacer(m: re.Match) -> str:
        text, target = m.group(1), m.group(2)
        if target.startswith("http") or target.startswith("#"):
            return m.group(0)
        if target.startswith("../"):
            resolved = (origin.parent / target).resolve()
            try:
                vr = vault_rel(resolved.relative_to(Path.cwd()) if resolved.is_absolute() else resolved)
            except ValueError:
                return m.group(0)
            # 路径标准化
            vr2 = str(Path(".data") / vr) if not str(vr).startswith(".data") else vr
            try:
                vr = vault_rel(Path(vr2))
            except ValueError:
                pass
            return f"[[{vr}|{text}]]"
        target_clean = target.lstrip("./")
        if target_clean.endswith(".md"):
            vault_path = f"raw/{source}/{'/'.join(rel.parts[1:-1])}/{target_clean}".removesuffix(".md")
            vault_path = re.sub(r'/+', '/', vault_path).strip("/")
            return f"[[{vault_path}|{text}]]"
        return m.group(0)

    return re.sub(r'\[([^\]]+)\]\(([^)]+\.md)\)', replacer, content)


def _convert_inline_md_links_str(content: str, source: str) -> tuple[str, bool]:
    """转换 source README 中的 inline md links."""
    changed = False

    def replacer(m: re.Match) -> str:
        nonlocal changed
        text, target = m.group(1), m.group(2)
        if target.startswith("http") or target.startswith("#"):
            return m.group(0)
        target_clean = target.lstrip("./").rstrip("/")
        if target_clean.endswith(".md"):
            vault_path = f"raw/{source}/{target_clean}".removesuffix(".md")
            changed = True
            return f"[[{vault_path}|{text}]]"
        return m.group(0)

    result = re.sub(r'\[([^\]]+)\]\(([^)]+\.md)\)', replacer, content)
    return result, changed


def _convert_backtick_datasets(content: str, source: str) -> tuple[str, bool]:
    """转换 - `dataset_name` — 格式的数据集引用."""
    changed = False

    def replacer(m: re.Match) -> str:
        nonlocal changed
        prefix, dataset, suffix = m.group(1), m.group(2), m.group(3)
        readme = VAULT_ROOT / "raw" / source / dataset / "README.md"
        if readme.exists():
            changed = True
            return f"{prefix}[[raw/{source}/{dataset}/README|{dataset}]]{suffix}"
        return m.group(0)

    result = re.sub(
        r'([-|]\s+)`([a-z][a-z0-9_]+)`(\s+[—|])',
        replacer, content
    )
    return result, changed


def _convert_relative_dataset_links(content: str, source: str) -> tuple[str, bool]:
    """转换 [text](dataset/README.md) 引用."""
    changed = False

    def replacer(m: re.Match) -> str:
        nonlocal changed
        prefix, text, target = m.group(1), m.group(2), m.group(3)
        if target.startswith("http"):
            return m.group(0)
        target_clean = target.lstrip("./").rstrip("/")
        if target_clean.endswith("/README.md"):
            ds = target_clean.removesuffix("/README.md")
        elif target_clean.endswith(".md"):
            ds = target_clean.removesuffix(".md")
        else:
            ds = target_clean
        readme = VAULT_ROOT / "raw" / source / ds / "README.md"
        if not readme.exists():
            readme2 = VAULT_ROOT / "raw" / source / ds
            if readme2.exists() and readme2.suffix == ".md":
                vault_path = f"raw/{source}/{ds}".removesuffix(".md")
                changed = True
                return f"{prefix}[[{vault_path}|{text}]]"
            return m.group(0)
        changed = True
        return f"{prefix}[[raw/{source}/{ds}/README|{text}]]"

    result = re.sub(
        r'([-|]\s+)\[([^\]]+)\]\(([^)]+)\)',
        replacer, content
    )
    return result, changed


# ── 3. FIELD_INDEX ──

def process_field_index(path: Path) -> bool:
    content = path.read_text(encoding="utf-8")
    modified = False

    rel = path.relative_to(VAULT_ROOT / "raw")
    source = rel.parts[0]
    source_display = SOURCE_NAMES.get(source, source)
    parent_dir = path.parent

    if not has_nav(content):
        nav = f"> 导航: [[raw/{source}/README|← {source_display}]]"
        lines = content.split("\n")
        insert_after_heading(lines, nav)
        content = "\n".join(lines)
        modified = True

    # 转换内联 markdown 链接 [text](path.md)
    def replace_fi_md_link(m: re.Match) -> str:
        nonlocal modified
        text, target = m.group(1), m.group(2)
        if target.startswith("http") or target.startswith("#"):
            return m.group(0)
        target_clean = target.lstrip("./")
        if target_clean.endswith(".md"):
            full = parent_dir / target_clean
            if full.exists():
                vr = vault_rel(full)
                modified = True
                return f"[[{vr}|{text}]]"
        return m.group(0)

    content = re.sub(r'\[([^\]]+)\]\(([^)]+\.md)\)', replace_fi_md_link, content)

    def replace_header(m: re.Match) -> str:
        nonlocal modified
        hashes, dataset, rest = m.group(1), m.group(2), m.group(3)
        if "[[" in dataset:
            return m.group(0)
        readme = parent_dir / dataset / "README.md"
        if not readme.exists():
            readme = VAULT_ROOT / "raw" / source / dataset / "README.md"
        if readme.exists():
            link_target = vault_rel(readme)
            modified = True
            return f"{hashes} [[{link_target}|{dataset}]]{rest}"
        return m.group(0)

    # 匹配 3 种 FIELD_INDEX 标题格式:
    # 1. ## dataset_name — description
    # 2. ## dataset_name (description)
    # 3. ## dataset_name (无描述, 行尾)
    # 4. ## path/sub — description (含 /)
    content = re.sub(
        r'^(#{2,3})\s+([a-z][a-z0-9_]+(?:/[a-z][a-z0-9_]*)*)\s*(—.*|[(（].*)$',
        replace_header, content, flags=re.MULTILINE
    )
    # 无描述的纯名称标题: ## cn_cs_abnormal
    content = re.sub(
        r'^(#{2,3})\s+([a-z][a-z0-9_]+(?:/[a-z][a-z0-9_]*)*)(\s*)$',
        replace_header, content, flags=re.MULTILINE
    )

    if modified:
        path.write_text(content, encoding="utf-8")
    return modified


# ── 4. matrix .md ──

def process_matrix_md(path: Path) -> bool:
    content = path.read_text(encoding="utf-8")
    already_has_nav = has_nav(content)

    stem = path.stem
    source = None
    for s in SOURCE_NAMES:
        if stem.startswith(f"{s}_"):
            source = s
            break
    if not source:
        return False

    source_display = SOURCE_NAMES[source]

    # 提取 raw 来源路径 — 向上搜索最近的 README
    raw_match = re.search(r'来源 raw:\s*\.?data/raw/([^\s]+)', content)
    raw_dataset = None
    if raw_match:
        raw_rel = raw_match.group(1).rstrip("/")
        # 去掉末尾 .parquet 文件名
        if raw_rel.endswith(".parquet"):
            raw_rel = str(Path(raw_rel).parent)
        # 向上搜索: 先查精确路径, 再逐级向上找最近的 README
        candidate = Path(raw_rel)
        while str(candidate) != source and str(candidate) != ".":
            if (VAULT_ROOT / "raw" / candidate / "README.md").exists():
                raw_dataset = str(candidate)
                break
            candidate = candidate.parent

    nav = [f"[[raw/{source}/README|← {source_display}]]"]
    if raw_dataset:
        ds_name = raw_dataset.split("/")[-1]
        nav.append(f"[[raw/{raw_dataset}/README|{ds_name}]]")
    fi = VAULT_ROOT / "raw" / source / "FIELD_INDEX.md"
    if fi.exists():
        nav.append(f"[[raw/{source}/FIELD_INDEX|字段索引]]")

    nav_line = "> 上游: " + " · ".join(nav)

    # 替换 "来源 raw:" 行为 wiki-link (仍为纯文本路径时)
    if raw_dataset:
        content = re.sub(
            r'(来源 raw:\s*)\.?data/raw/[^\s\]]+(?<!\])',
            rf'\1[[raw/{raw_dataset}/README|{raw_dataset}]]',
            content
        )

    lines = content.split("\n")
    if already_has_nav:
        # 已有导航行但可能不完整 — 替换为更完整版本
        for i, line in enumerate(lines):
            if line.startswith("> 上游:"):
                lines[i] = nav_line
                break
    else:
        insert_after_heading(lines, nav_line)
    path.write_text("\n".join(lines), encoding="utf-8")
    return True


# ── 5. 结构性文档 ──

def process_structural(path: Path, nav: str) -> bool:
    content = path.read_text(encoding="utf-8")
    if has_nav(content):
        return False
    lines = content.split("\n")
    insert_after_heading(lines, nav)
    path.write_text("\n".join(lines), encoding="utf-8")
    return True


# ── 6. raw/README.md (root) ──

def process_raw_root_readme(path: Path) -> bool:
    content = path.read_text(encoding="utf-8")
    modified = False

    if not has_nav(content):
        nav = "> 导航: [[MOC|← 数据总览]]"
        lines = content.split("\n")
        insert_after_heading(lines, nav)
        content = "\n".join(lines)
        modified = True

    # 转换数据源名为 wiki-link: ### gild (聚源 JYDB) → ### [[raw/gild/README|gild]] (聚源 JYDB)
    for src, _display in SOURCE_NAMES.items():
        src_readme = VAULT_ROOT / "raw" / src / "README.md"
        if src_readme.exists():
            pattern = re.compile(rf'(###\s+){src}(\s+[\(（])', re.IGNORECASE)
            new_content = pattern.sub(rf'\1[[raw/{src}/README|{src}]]\2', content)
            if new_content != content:
                content = new_content
                modified = True

    if modified:
        path.write_text(content, encoding="utf-8")
    return modified


# ── 7. experience SUMMARY + entries ──

def process_experience_summary(path: Path) -> bool:
    content = path.read_text(encoding="utf-8")
    modified = False

    if not has_nav(content):
        nav = "> 导航: [[MOC|← 数据总览]] · [[experience/INDEX|经验总索引]]"
        lines = content.split("\n")
        insert_after_heading(lines, nav)
        content = "\n".join(lines)
        modified = True

    # 表格中 [entry.md](entries/entry.md) → [[wiki-link]]
    def replace_entry_link(m: re.Match) -> str:
        nonlocal modified
        text, target = m.group(1), m.group(2)
        if target.startswith("http"):
            return m.group(0)
        target_clean = target.lstrip("./").rstrip("/")
        entries_dir = path.parent
        full_path = entries_dir / target_clean
        if full_path.exists():
            vr = vault_rel(full_path)
            modified = True
            return f"[[{vr}|{text}]]"
        return m.group(0)

    content = re.sub(r'\[([^\]]+)\]\(([^)]+\.md)\)', replace_entry_link, content)

    if modified:
        path.write_text(content, encoding="utf-8")
    return modified


def process_experience_entry(path: Path) -> bool:
    """为经验条目添加导航回链."""
    content = path.read_text(encoding="utf-8")
    if has_nav(content):
        return False

    # 确定 SUMMARY 的 vault 路径
    summary = path.parent.parent / "SUMMARY.md"
    if not summary.exists():
        return False

    summary_rel = vault_rel(summary)
    nav = f"> 导航: [[{summary_rel}|← 经验概要]] · [[experience/INDEX|经验总索引]]"

    lines = content.split("\n")
    # frontmatter 感知: 跳过 --- ... --- 块
    insert_idx = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                insert_idx = i + 1
                break

    # 在 frontmatter 后或标题后插入
    for i in range(insert_idx, len(lines)):
        if lines[i].startswith("# "):
            lines.insert(i + 1, "")
            lines.insert(i + 2, nav)
            break
    else:
        lines.insert(insert_idx, nav)
        lines.insert(insert_idx + 1, "")

    path.write_text("\n".join(lines), encoding="utf-8")
    return True


# ── 8. literature README ──

def process_literature_readmes() -> int:
    """literature 域内所有 README.md 补导航 (回链 literature/README 或 MOC)."""
    count = 0
    lit_root = VAULT_ROOT / "literature"
    if not lit_root.exists():
        return 0
    for readme in sorted(lit_root.rglob("README.md")):
        content = readme.read_text(encoding="utf-8")
        if has_nav(content):
            continue
        rel = readme.relative_to(VAULT_ROOT)
        if rel.parts == ("literature", "README.md"):
            nav = "> 导航: [[MOC|← 数据总览]]"
        else:
            nav = "> 导航: [[literature/README|← 文献库]]"
        lines = content.split("\n")
        insert_after_heading(lines, nav)
        readme.write_text("\n".join(lines), encoding="utf-8")
        count += 1
    return count


# ── audit (只读) ──

def audit() -> None:
    """分目录统计 wiki-link 覆盖率与孤岛文档 (不含任何 [[ ]] 的 .md). 只读不写."""
    import sys
    from collections import defaultdict

    stats: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    orphans: list[str] = []
    for md in sorted(VAULT_ROOT.rglob("*.md")):
        rel = str(md.relative_to(VAULT_ROOT))
        if rel.startswith((".obsidian/", ".index/")):
            continue
        if "site-packages/" in rel or ".dist-info/" in rel or "node_modules/" in rel:
            continue
        top = rel.split("/", 1)[0] if "/" in rel else "(root)"
        # 内容语料正文 (gangtise/weibo 文章) 按设计不带 wiki-link, 单独统计
        group = top
        if "/articles/" in rel or rel.startswith(("literature/docs/gangtise/", "literature/gangtise/files/")):
            group = f"{top}(内容语料)"
        has_link = "[[" in md.read_text(encoding="utf-8", errors="replace")
        stats[group][0] += int(has_link)
        stats[group][1] += 1
        if not has_link and "(内容语料)" not in group:
            orphans.append(rel)

    print(f"{'目录':<24} {'含[[]]':>8} {'总数':>8} {'覆盖率':>8}")
    for group in sorted(stats):
        linked, total = stats[group]
        pct = linked / total * 100 if total else 0
        print(f"{group:<24} {linked:>8} {total:>8} {pct:>7.1f}%")
    print(f"\n孤岛文档 (结构性, 不含任何 [[]]): {len(orphans)}")
    show = int(sys.argv[sys.argv.index("--audit") + 1]) if len(sys.argv) > sys.argv.index("--audit") + 1 and sys.argv[sys.argv.index("--audit") + 1].isdigit() else 20
    for rel in orphans[:show]:
        print(f"  {rel}")
    if len(orphans) > show:
        print(f"  ... 其余 {len(orphans) - show} 个 (audit N 显示更多)")


# ── main ──

def main():
    import sys

    if "--audit" in sys.argv:
        audit()
        return

    stats = {
        "raw_dataset": 0, "raw_source": 0, "field_index": 0,
        "matrix": 0, "structural": 0, "skipped": 0,
    }

    print("处理 raw 数据集 README...")
    for readme in sorted(VAULT_ROOT.glob("raw/*/**/README.md")):
        rel = readme.relative_to(VAULT_ROOT / "raw")
        if len(rel.parts) <= 2:
            continue
        try:
            if process_raw_dataset_readme(readme):
                stats["raw_dataset"] += 1
        except Exception as e:
            print(f"  ⚠ {readme}: {e}")

    print("处理 raw 数据源 README...")
    for source_dir in sorted((VAULT_ROOT / "raw").iterdir()):
        if not source_dir.is_dir():
            continue
        readme = source_dir / "README.md"
        if readme.exists():
            try:
                if process_raw_source_readme(readme):
                    stats["raw_source"] += 1
            except Exception as e:
                print(f"  ⚠ {readme}: {e}")

    # raw root README
    raw_root = VAULT_ROOT / "raw" / "README.md"
    if raw_root.exists():
        try:
            if process_raw_root_readme(raw_root):
                stats["raw_source"] += 1
        except Exception as e:
            print(f"  ⚠ {raw_root}: {e}")

    print("处理 FIELD_INDEX...")
    for fi in sorted(VAULT_ROOT.glob("raw/**/FIELD_INDEX.md")):
        try:
            if process_field_index(fi):
                stats["field_index"] += 1
        except Exception as e:
            print(f"  ⚠ {fi}: {e}")

    print("处理 matrix .md...")
    for md in sorted((VAULT_ROOT / "matrix").glob("*.md")):
        if md.name == "CATALOG.md":
            stats["skipped"] += 1
            continue
        try:
            if process_matrix_md(md):
                stats["matrix"] += 1
        except Exception as e:
            print(f"  ⚠ {md}: {e}")

    print("处理结构性文档...")
    structural_docs = [
        (VAULT_ROOT / "experience" / "INDEX.md", "> 导航: [[MOC|← 数据总览]]"),
        (VAULT_ROOT / "cache" / "README.md", "> 导航: [[MOC|← 数据总览]]"),
        (VAULT_ROOT / "literature" / "README.md", "> 导航: [[MOC|← 数据总览]]"),
    ]
    for p, nav in structural_docs:
        if p.exists():
            try:
                if process_structural(p, nav):
                    stats["structural"] += 1
            except Exception as e:
                print(f"  ⚠ {p}: {e}")

    # experience SUMMARY + entries
    for summary in VAULT_ROOT.glob("experience/**/SUMMARY.md"):
        try:
            if process_experience_summary(summary):
                stats["structural"] += 1
        except Exception as e:
            print(f"  ⚠ {summary}: {e}")

    print("处理经验条目...")
    exp_count = 0
    for entry in sorted(VAULT_ROOT.glob("experience/**/entries/*.md")):
        try:
            if process_experience_entry(entry):
                exp_count += 1
        except Exception as e:
            print(f"  ⚠ {entry}: {e}")
    stats["experience_entries"] = exp_count

    print("处理 literature README...")
    stats["literature"] = process_literature_readmes()

    total = sum(v for k, v in stats.items() if k != "skipped")
    print(f"\n{'='*50}")
    print("完成 wiki-link 转换:")
    print(f"  raw 数据集 README:  {stats['raw_dataset']}")
    print(f"  raw 数据源 README:  {stats['raw_source']}")
    print(f"  FIELD_INDEX:        {stats['field_index']}")
    print(f"  matrix .md:         {stats['matrix']}")
    print(f"  结构性文档:          {stats['structural']}")
    print(f"  经验条目:            {stats.get('experience_entries', 0)}")
    print(f"  literature README:  {stats.get('literature', 0)}")
    print(f"  跳过 (auto-gen):    {stats['skipped']}")
    print(f"  总计变更:            {total}")


if __name__ == "__main__":
    main()
