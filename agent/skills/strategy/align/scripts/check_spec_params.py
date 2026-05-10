"""
agent/skills/strategy/align/scripts/check_spec_params.py

从 SPEC.md 中提取参数词汇表为结构化 JSON，方便 Layer 1 对齐检查。
用法: python agent/skills/strategy/align/scripts/check_spec_params.py strategy/research/{user}/{name}/SPEC.md
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def extract_param_table(spec_path: str | Path) -> list[dict]:
    """
    从 SPEC.md 中提取参数词汇表。

    解析 Markdown 表格格式，返回参数列表。
    支持常见的 | 参数 | 含义 | 值 | 单位 | 约束 | 格式。
    """
    spec_text = Path(spec_path).read_text(encoding="utf-8")

    # 定位参数词汇表章节 (通常是 ## 参数词汇表 或 ## 2. 参数词汇表)
    param_section = ""
    in_section = False
    for line in spec_text.splitlines():
        if re.match(r"^#{1,3}\s*.*参数", line, re.IGNORECASE):
            in_section = True
            continue
        if in_section and re.match(r"^#{1,3}\s", line):
            break  # 下一个章节
        if in_section:
            param_section += line + "\n"

    if not param_section.strip():
        print("警告: 未找到参数词汇表章节", file=sys.stderr)
        return []

    # 解析 Markdown 表格
    params = []
    lines = [l.strip() for l in param_section.splitlines() if l.strip().startswith("|")]

    if len(lines) < 2:
        return []

    # 提取表头
    headers = [h.strip() for h in lines[0].split("|") if h.strip()]

    # 跳过分隔行 (|---|---|...)
    data_lines = [l for l in lines[2:] if not re.match(r"^\|[\s\-:]+\|$", l)]

    for line in data_lines:
        cells = [c.strip() for c in line.split("|") if c.strip()]
        if len(cells) >= 2:
            param = dict(zip(headers, cells))
            params.append(param)

    return params


def extract_source_info(spec_path: str | Path) -> dict:
    """从 SPEC.md 中提取来源引用信息。"""
    spec_text = Path(spec_path).read_text(encoding="utf-8")

    source_info = {"title": "", "author": "", "address": "", "has_source": False}

    # 定位来源章节
    in_section = False
    for line in spec_text.splitlines():
        if re.match(r"^#{1,3}\s*.*来源|source", line, re.IGNORECASE):
            in_section = True
            source_info["has_source"] = True
            continue
        if in_section and re.match(r"^#{1,3}\s", line):
            break
        if in_section:
            if "标题" in line or "title" in line.lower():
                source_info["title"] = line.split(":", 1)[-1].strip().strip("*")
            elif "作者" in line or "机构" in line or "author" in line.lower():
                source_info["author"] = line.split(":", 1)[-1].strip().strip("*")
            elif "地址" in line or "address" in line.lower() or "url" in line.lower():
                source_info["address"] = line.split(":", 1)[-1].strip().strip("*")

    # 也检查经济逻辑章节中的来源引用
    if not source_info["has_source"]:
        for line in spec_text.splitlines():
            if re.match(r"^#{1,3}\s*.*经济逻辑|来源", line):
                source_info["has_source"] = True
                break

    return source_info


def main():
    parser = argparse.ArgumentParser(description="提取 SPEC 参数词汇表")
    parser.add_argument("spec_path", help="SPEC.md 文件路径")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    args = parser.parse_args()

    params = extract_param_table(args.spec_path)
    source = extract_source_info(args.spec_path)

    result = {
        "spec_path": str(args.spec_path),
        "source_info": source,
        "params": params,
        "param_count": len(params),
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"SPEC: {args.spec_path}")
        print(f"来源: {'有' if source['has_source'] else '无'}")
        if source["title"]:
            print(f"  标题: {source['title']}")
        print(f"参数数量: {len(params)}")
        print()
        for p in params:
            print(f"  {p}")


if __name__ == "__main__":
    main()
