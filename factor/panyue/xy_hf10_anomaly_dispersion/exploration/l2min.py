"""第一层 L2 分钟流量表 —— 2026-11-20 起实逻辑已迁入数据管线, 本文件只是兼容旧用法的薄壳 (SPEC §10.1)。

正式入口: data/pipeline/sources/ugreen/l2_minute_flow (数据集 cn_eq_stock_l2_minute_flow, 只存 NAS; 见该目录 README)。

从项目根运行 (旧用法照常可用):
    .venv/bin/python3 factor/panyue/xy_hf10_anomaly_dispersion/exploration/l2min.py day 20260316      # = 管线 build
    .venv/bin/python3 factor/panyue/xy_hf10_anomaly_dispersion/exploration/l2min.py work 0/2 [起 止]   # = 管线 range --shard
"""

from __future__ import annotations

import subprocess
import sys

M = "data.pipeline.sources.ugreen.l2_minute_flow.cli"
FIRST_DAY, LAST_DAY = "20210723", "20261022"


def main() -> None:
    cmd = sys.argv[1]
    if cmd == "day":
        args = ["build", sys.argv[2]] + (["--keep-stream"] if "--keep" in sys.argv else [])
    elif cmd == "work":
        first = sys.argv[3] if len(sys.argv) > 3 else FIRST_DAY
        last = sys.argv[4] if len(sys.argv) > 4 else LAST_DAY
        args = ["range", first, last, "--shard", sys.argv[2]]
    else:
        raise SystemExit(f"未知命令 {cmd}; 用 day <日期> 或 work <i/n> [起 止]")
    raise SystemExit(subprocess.call([sys.executable, "-m", M, *args]))


if __name__ == "__main__":
    main()
