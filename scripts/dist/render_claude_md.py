#!/usr/bin/env python3
"""render_claude_md — 生成 dist 版 CLAUDE.md (研究员工作区 agent 规范)。

原则 (治理方案 §1.2): 保留纪律核心 (数据三层 / 三步飞轮 / SPEC 对齐 / 数据妥协硬约束),
删除管理员专属章节 (raw 运维 / OSS push), 注入研究员边界提醒。
按 ### 章节级删除, 标记找不到时保留原文 (对 CLAUDE.md 演进稳健, 宁多不漏)。
约定: argv[1] = 输出文件绝对路径。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# 整节删除清单 (### 级标题, 管理员专属)
DROP_SECTIONS = (
    "### OSS 数据同步",
)

DIST_BANNER = """\
> **★ 本文件是 aqh-dist 研究员工作区版 (发布管线生成, 请勿手工编辑)。**
> 研究员边界 (治理方案 §6):
> - **raw 只读消费, 不做 raw 运维**: 可 `aqh data pull --raw <dataset>` 拉只读镜像, 基于 matrix skill /
>   quant_core 自建 matrix 本地消费; 但数据源接入/更新/凭证是管理员侧 — 池里没有的 raw 提**数据需求单** (inbox)
> - **自建 matrix 必登记注册层**: contract 写临时 yaml → `registry-import matrix <yaml> --stage draft`
>   入本地库即写即用; 成熟后 `aqh data push-registry` 上收 (库导草稿→池 inbox) — matrix parquet
>   不上收, 管理员转正后凭 contract 在池侧回放重建
> - **数据问题不得绕道改参数** 硬约束原样生效 — 缺数据时停下来走需求单, 不降参数/缩窗口
> - **托管区勿私改**: quant_core / base skill 私改后产物过不了准入门 hash 校验; 诉求走 RFC issue
> - **产物上收**: 研究成熟走 `aqh submit` (P2 启用前由管理员代收), 方法分享走 `aqh plugin publish`

"""


def drop_section(text: str, heading: str) -> str:
    """删除 ### 级章节: 从标题行到下一个 ##/### 标题或 --- 分隔线。"""
    pattern = re.compile(
        rf"^{re.escape(heading)}\s*$.*?(?=^#{{2,3}} |^---\s*$)",
        re.M | re.S,
    )
    new, n = pattern.subn("", text)
    if n == 0:
        print(f"[render_claude_md] WARN: 未找到章节 {heading!r}, 保留原文", file=sys.stderr)
        return text
    return new


def main() -> int:
    out = Path(sys.argv[1])
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")

    for heading in DROP_SECTIONS:
        text = drop_section(text, heading)

    # raw 层运维入口表述 → 只读镜像消费 (数据三层表 raw 行)
    text = text.replace(
        "**`auto-data` plugin 路由 + `agent/skills/data/<source>/` skill + `data/pipeline/` 运维脚本**; agent 不在 skill/pipeline 外自写 raw 拉取 / 转 parquet 脚本",
        "**`aqh data pull --raw <dataset>` 只读镜像** — raw 接入/更新/凭证由管理员侧维护; 池里没有的提数据需求单 (inbox); 基于镜像自建 matrix 必登记 `.data/matrix_registry/` contract",
    )
    # 数据使用流程的 raw 探索步骤 → 镜像消费 + 注册上收
    text = text.replace(
        """3. 都没 → 到 raw 检索, 找候选 → AskUserQuestion 给用户判断
4. 用户同意 → 调 quant_core.data.adapter.raw_to_matrix → 落 matrix + .md
5. 三层都没 → 探索数据源 → data/pipeline/ 落 raw → 再转 matrix""",
        """3. 都没 → `aqh data pull --registry` 同步注册快照, `aqh data pull --raw <dataset>` 拉 raw 只读镜像
4. 起草 contract yaml → `registry-import matrix <yaml> --stage draft` 入本地库 → `build --from-registry`
   本地构建消费 → 成熟后 `aqh data push-registry` 上收 (池侧获得回放能力)
5. 池里无该 raw → **提数据需求单** (inbox), 由管理员路由 auto-data 接入 — 工作区不自拉数据源""",
    )

    # 标题下方插入 dist banner
    text = text.replace(
        "# CLAUDE.md\n",
        "# CLAUDE.md\n\n" + DIST_BANNER,
        1,
    )
    out.write_text(text, encoding="utf-8")
    print(f"[render_claude_md] → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
