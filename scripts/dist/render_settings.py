#!/usr/bin/env python3
"""render_settings — 生成 dist 版 config/settings.example.yaml。

裁剪: oss / data_sources 节 (管理员侧, 研究员无 raw 接入权限)。
新增: data_pool 节 (数据池镜像端点 — 单机阶段为本地/SMB 路径, 远程成员为 OSS)。
约定: argv[1] = 输出文件绝对路径。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

DATA_POOL_BLOCK = """\
# 数据池 (研究员只读镜像源 — aqh data pull 同步到本地 .data)
# remote 形态: 本地/SMB 挂载路径 (局域网) 或 oss:// 前缀 (远程成员, 复用 rclone remote)
data_pool:
  remote: ""                   # aqh init 时填写, 例: /Volumes/AQH-DATA 或 /path/to/pool
  pull:
    core_matrix:               # aqh data pull --core 的最小集 (smoke + 常用行情)
      - ricequant_cn_eq_stock_quote_1d_close
      - ricequant_cn_eq_stock_quote_1d_adj_factor
      - ricequant_cn_eq_stock_quote_1d_volume
      - ricequant_cn_eq_stock_valuation_1d_market_cap
      - ricequant_cn_all_market_trading_calendar_1d_is_open
      - ricequant_cn_cs_st
      - ricequant_cn_eq_stock_quote_1d_suspended
      - ricequant_cn_eq_stock_universe_1d_all_market_member
"""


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
    # data_pool 节插在 data: 节之前
    text = text.replace(
        "# 数据消费默认行为 (MatrixAdapter 出口翻译 + 全局默认)",
        DATA_POOL_BLOCK + "\n# 数据消费默认行为 (MatrixAdapter 出口翻译 + 全局默认)",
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
