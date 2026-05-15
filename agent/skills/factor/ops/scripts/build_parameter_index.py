#!/usr/bin/env python3
"""build_parameter_index.py — 扫 operators/*.md 的 D3 参数元数据 → catalog.yaml#parameter_index

D3 算子参数化层 (Plan E M1):
P8 算子是公式 markdown, 不抽 Python wrapper. D4 搜索引擎需要知道每个算子的"参数搜索边界"
(search_bounds / default / rationale), 这些元数据放在每个 operators/<NAME>.md 顶部的内联
yaml 代码块 (HTML 注释 `<!-- AQH-OPS-METADATA -->` 标记) 中, 由本脚本聚合到
catalog.yaml#parameter_index 顶层节供 D4 SearchSpace.enumerate() 消费.

为什么不用 markdown frontmatter (--- ... ---) 风格?
catalog_sync.py 已沿用 `---` frontmatter 处理别名/category 主索引同步, 但目前 33 个算子 .md
都没 frontmatter (退路靠 `**别名**:` 行). D3 元数据是 D4 专用正交职责, 用内联 yaml block
隔离避免污染主索引语义.

用法:
    .venv/bin/python3 agent/skills/factor/ops/scripts/build_parameter_index.py \\
        [--check | --update | --print]

--print  : 默认, dry-run 打印聚合结果, 不改 catalog.yaml
--check  : 校验 catalog.yaml#parameter_index 与 .md 文件一致, 不一致返回 2
--update : 把聚合结果写回 catalog.yaml (in-place, 保留其他顶层节)

退出码: 0=PASS / 2=FAIL (--check 模式) / 1=路径错
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

OPS_ROOT = Path(__file__).resolve().parents[5] / "quant_core" / "factor" / "ops"
CATALOG_PATH = OPS_ROOT / "catalog.yaml"
OPERATORS_DIR = OPS_ROOT / "operators"

OPS_METADATA_MARKER = "<!-- AQH-OPS-METADATA"


def extract_parameters_block(md_text: str) -> dict | None:
    """提取 .md 内 `<!-- AQH-OPS-METADATA -->` 标记之后的第一个 ```yaml ... ``` 块,
    返回其 `parameters` 顶层节 (dict). 没有标记或解析失败返回 None.

    一个 .md 内含 `parameters: {}` 也是合法声明 (表示该算子无可调参数, 显式声明).
    """
    if OPS_METADATA_MARKER not in md_text:
        return None
    # 找标记之后第一个 yaml block
    idx = md_text.find(OPS_METADATA_MARKER)
    tail = md_text[idx:]
    m = re.search(r"```yaml\s*\n(.*?)\n```", tail, re.DOTALL)
    if not m:
        return None
    try:
        doc = yaml.safe_load(m.group(1))
    except yaml.YAMLError:
        return None
    if not isinstance(doc, dict) or "parameters" not in doc:
        return None
    params = doc["parameters"]
    if params is None:
        return {}
    if not isinstance(params, dict):
        return None
    return params


def collect_all_parameters() -> dict[str, dict]:
    """扫 operators/*.md, 返回 {operator_name: parameters_dict}.

    仅含声明了 parameters 节的算子 (含显式空 dict). 未声明的算子不在结果中.
    """
    if not OPERATORS_DIR.is_dir():
        return {}
    out: dict[str, dict] = {}
    for md in sorted(OPERATORS_DIR.glob("*.md")):
        params = extract_parameters_block(md.read_text(encoding="utf-8"))
        if params is not None:
            out[md.stem] = params
    return out


def load_catalog() -> dict:
    if not CATALOG_PATH.exists():
        raise FileNotFoundError(f"catalog.yaml 不存在: {CATALOG_PATH}")
    return yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8")) or {}


def render_parameter_index_yaml(parameter_index: dict[str, dict]) -> str:
    """渲染 parameter_index 节为 yaml 字符串 (allow_unicode + 排序稳定)."""
    return yaml.safe_dump(
        {"parameter_index": parameter_index},
        allow_unicode=True,
        sort_keys=True,
        default_flow_style=False,
        width=200,
    )


def write_back_catalog(catalog: dict, parameter_index: dict[str, dict]) -> None:
    """把 parameter_index 写回 catalog.yaml.

    策略: 整文件用 yaml.safe_dump 重写, allow_unicode=True. 注释会丢失, 但 catalog.yaml
    顶部注释 + schema_version + categories / semantic_aliases 文档块由 yaml dump 时
    无法保留注释 — 这里采用 "保留结构 + 注释外挂模板" 折中: 把注释模板写在 catalog_HEADER.txt
    若不存在则降级为纯 yaml 输出.

    实际实现: 仅在文件末尾追加/替换 `parameter_index:` 块, 不动其他内容 (用正则 in-place 替换).
    这样可保留所有注释/格式.
    """
    text = CATALOG_PATH.read_text(encoding="utf-8")
    rendered = render_parameter_index_yaml(parameter_index)

    # 检测已有 parameter_index 节 → 替换; 否则追加到文件末尾
    pattern = re.compile(r"^parameter_index:\s*\n(?:^[ \t].*\n|\n)*", re.MULTILINE)
    if pattern.search(text):
        new_text = pattern.sub(rendered, text)
    else:
        sep = "" if text.endswith("\n") else "\n"
        new_text = (
            f"{text}{sep}\n"
            f"# parameter_index — D3 算子参数化层 (由 build_parameter_index.py 自动维护)\n"
            f"# 修改算子参数搜索边界请改对应 operators/<NAME>.md 内的 yaml block, 然后跑\n"
            f"#   .venv/bin/python3 agent/skills/factor/ops/scripts/build_parameter_index.py --update\n"
            f"{rendered}"
        )
    CATALOG_PATH.write_text(new_text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grp = parser.add_mutually_exclusive_group()
    grp.add_argument("--check", action="store_true", help="校验一致性, 不写文件")
    grp.add_argument("--update", action="store_true", help="把聚合结果写回 catalog.yaml")
    grp.add_argument("--print", action="store_true", help="dry-run 打印 (默认)")
    args = parser.parse_args()

    if not OPERATORS_DIR.exists():
        print(f"❌ operators 目录不存在: {OPERATORS_DIR}", file=sys.stderr)
        sys.exit(1)

    md_params = collect_all_parameters()
    catalog = load_catalog()
    catalog_params = catalog.get("parameter_index", {}) or {}

    print(f"=== build_parameter_index — 算子参数搜索边界聚合 ===")
    print(f"扫描 {OPERATORS_DIR.relative_to(OPS_ROOT.parents[2]) if OPS_ROOT.parents[2] in OPERATORS_DIR.parents else OPERATORS_DIR}")
    print(f"声明 parameters 块的算子: {len(md_params)} / 全部 {len(list(OPERATORS_DIR.glob('*.md')))}")
    print(f"已声明算子: {sorted(md_params.keys())}")

    if args.check:
        # 校验 catalog.yaml#parameter_index 与 md 文件一致
        diff_msgs = []
        md_keys = set(md_params.keys())
        cat_keys = set(catalog_params.keys())
        only_md = md_keys - cat_keys
        only_cat = cat_keys - md_keys
        if only_md:
            diff_msgs.append(f"md 文件声明但 catalog 缺: {sorted(only_md)}")
        if only_cat:
            diff_msgs.append(f"catalog 含但 md 文件未声明: {sorted(only_cat)}")
        for op in md_keys & cat_keys:
            if md_params[op] != catalog_params[op]:
                diff_msgs.append(f"算子 {op}: md ≠ catalog (md={md_params[op]} vs cat={catalog_params[op]})")
        if diff_msgs:
            print("\n❌ 校验失败:")
            for m in diff_msgs:
                print(f"  - {m}")
            print(f"\n修复: 跑 --update 同步 catalog.yaml")
            sys.exit(2)
        print(f"\n✅ catalog.yaml#parameter_index 与 .md 一致")
        sys.exit(0)

    if args.update:
        write_back_catalog(catalog, md_params)
        print(f"\n✅ 已写回 catalog.yaml#parameter_index ({len(md_params)} 算子)")
        sys.exit(0)

    # 默认 --print
    print(f"\n--- 聚合预览 (--update 写回) ---")
    print(render_parameter_index_yaml(md_params))
    sys.exit(0)


if __name__ == "__main__":
    main()
