#!/usr/bin/env python3
"""初始化 .data/experience 为 Obsidian vault。

创建 .obsidian/ 配置目录, 启用核心插件。
幂等 — .obsidian/ 已存在时跳过。
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
VAULT = ROOT / ".data" / "experience"
OBS_DIR = VAULT / ".obsidian"


def main():
    if OBS_DIR.exists():
        print(f".obsidian/ 已存在于 {VAULT}, 跳过初始化。")
        return

    OBS_DIR.mkdir(parents=True)

    # app.json
    (OBS_DIR / "app.json").write_text(json.dumps({
        "showFrontmatter": True,
        "readableLineLength": True,
        "strictLineBreaks": False,
        "newLinkFormat": "relative",
        "useMarkdownLinks": False,
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    # core-plugins.json
    (OBS_DIR / "core-plugins.json").write_text(json.dumps([
        "backlink",
        "graph",
        "tag-pane",
        "search",
        "outgoing-links",
        "page-preview",
        "file-explorer",
        "starred",
    ], indent=2), encoding="utf-8")

    # community-plugins.json (空, 后续可加 Dataview)
    (OBS_DIR / "community-plugins.json").write_text("[]", encoding="utf-8")

    # appearance.json
    (OBS_DIR / "appearance.json").write_text(json.dumps({
        "baseFontSize": 16,
    }, indent=2), encoding="utf-8")

    print(f"Obsidian vault 初始化完成: {OBS_DIR}")
    print("用 Obsidian 打开 .data/experience/ 即可浏览经验图谱。")


if __name__ == "__main__":
    main()
