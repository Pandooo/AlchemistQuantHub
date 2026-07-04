#!/usr/bin/env python3
"""render_settings — 生成 dist 版 config/settings.example.yaml。

裁剪: oss / data_sources 节 (管理员侧, 研究员无 raw 接入权限)。
data_pool / team 节已随 example 本体入库, 无需注入。
约定: argv[1] = 输出文件绝对路径。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    out = Path(sys.argv[1])
    text = (ROOT / "config" / "settings.example.yaml").read_text(encoding="utf-8")
    lines = text.split("\n")

    # 按顶层节裁剪 oss / data_sources (从节注释行或节名行起, 到下一个顶层非空非缩进行)
    drop_sections = {"oss:", "data_sources:"}
    keep: list[str] = []
    skipping = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        is_top_level = line and not line.startswith((" ", "\t", "#"))
        if is_top_level:
            skipping = stripped in drop_sections
            if skipping:
                # 同时回收紧贴本节的前置注释行
                while keep and keep[-1].lstrip().startswith("#"):
                    keep.pop()
        if not skipping:
            keep.append(line)

    text = "\n".join(keep)
    text = text.replace(
        "# AlchemistQuantHub 配置示例 (复制为 settings.yaml 并按需修改)",
        "# AlchemistQuantHub 研究员工作区配置示例 (dist 版, 由发布管线生成 — 复制为 settings.yaml)\n"
        "# 工作区无 raw 数据源接入: 数据一律经 `aqh data pull` 从数据池同步本地镜像",
    )
    # 工作区默认 sqlite fallback (零 PG 依赖); 接中央状态库时填只读账号 url
    text = text.replace(
        'state_db:\n  url: "postgresql+psycopg://localhost/aqh_state"',
        'state_db:\n  url: ""    # 留空 = 本地 sqlite; 接中央状态库填 postgresql+psycopg://<只读账号>@<host>/aqh_state',
    )
    out.write_text(text, encoding="utf-8")
    print(f"[render_settings] → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
