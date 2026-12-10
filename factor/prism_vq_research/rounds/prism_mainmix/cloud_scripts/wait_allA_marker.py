"""等待全 A MAIN 恢复任务完成后补写 run.exitcode。

恢复任务的外层命令形如 `... && exit 0; done; exit 1`，成功后不会执行末尾的
`echo $? > run.exitcode`；MIX pod1 的依赖因此永久等待。本脚本不重算任何东西，
只在「调度日志明确结束 + 11 年 stage1/66 个预测文件齐全」时写 0。
失败/放弃时写 1，让 MIX 明确停止而不是无限等待。
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

PROJECT = Path("/lakebase/panyue/aqh/factor/panyue/prism_vq_research")
JOB = Path("/lakebase/panyue/aqh/logs/jobs/prism-main-allA-recover-1203")
ROUND = PROJECT / "rounds/r3_cold"
STAGE1 = ROUND / "checkpoints/h05_l20/style6"
PREDS = ROUND / "preds/h05_l20/style6"


def counts() -> tuple[int, int]:
    s1 = len(list(STAGE1.glob("Y*/stage1_s42.pt")))
    pred = len(list(PREDS.glob("Y*/*.parquet")))
    return s1, pred


def main() -> int:
    last = None
    for _ in range(180):  # 最迟 3 小时；正常应远早于此
        log = (JOB / "run.log").read_text(encoding="utf-8", errors="replace")
        s1, pred = counts()
        state = (s1, pred, "调度结束" in log, bool(re.search(r"放弃 [1-9]", log)))
        if state != last:
            print(time.strftime("%H:%M:%S"), "stage1", s1, "preds", pred,
                  "ended", "调度结束" in log, "abandoned", state[3], flush=True)
            last = state
        if state[3]:
            (JOB / "run.exitcode").write_text("1\n", encoding="utf-8")
            return 1
        if s1 >= 11 and pred >= 66 and "调度结束" in log:
            # 日志出现后留一个 tick，避免读到调度器刚打印、子进程尚未收尾的瞬间。
            time.sleep(30)
            s1b, predb = counts()
            if s1b >= 11 and predb >= 66:
                (JOB / "run.exitcode").write_text("0\n", encoding="utf-8")
                print("WROTE", JOB / "run.exitcode", json.dumps({"stage1": s1b, "preds": predb}), flush=True)
                return 0
        time.sleep(60)
    print("TIMEOUT without writing marker", flush=True)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
