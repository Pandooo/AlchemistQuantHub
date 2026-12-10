"""只记录 MIX 补救后的文件清单，不改写原始退出码，也不代替模型验收。"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

PROJECT = Path("/lakebase/panyue/aqh/factor/panyue/prism_vq_research")
RUN = Path("/lakebase/panyue/aqh/logs/runs/prism_mainmix_20261203")
JOBS = Path("/lakebase/panyue/aqh/logs/jobs")
RETRY = JOBS / "prism-fix-allA-m30-2026-3"
JOB0 = JOBS / "prism-mix-pod0-1203"
JOB1 = JOBS / "prism-mix-pod1-1203"


def atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def task_files(t: dict) -> list[Path]:
    base = PROJECT / "rounds" / t["round"]
    suf = Path("h05_l20/style6") / f"Y{t['year']}"
    pred = base / "preds" / suf / f"s{t['seed']}.parquet"
    return [pred, pred.with_suffix(".json"), base / "checkpoints" / suf / f"stage2_s{t['seed']}.pt"]


def main() -> int:
    tasks = json.loads((RUN / "mix_plan.json").read_text(encoding="utf-8"))["tasks"]
    deadline = time.time() + 48 * 3600
    while time.time() < deadline:
        e0, e1 = JOB0 / "run.exitcode", JOB1 / "run.exitcode"
        re_ = RETRY / "run.exitcode"
        if e0.is_file() and e1.is_file() and re_.is_file():
            rc = int(re_.read_text().strip() or -1)
            if rc != 0:
                print(f"RETRY_FAILED rc={rc}; leave MIX exitcodes unchanged", flush=True)
                return 1
            missing = [p for t in tasks for p in task_files(t) if not p.is_file()]
            if missing:
                print(f"MISSING {len(missing)} files; first {[str(p) for p in missing[:5]]}", flush=True)
                return 1
            original = {str(p): int(p.read_text().strip()) for p in (e0, e1, re_)}
            atomic_write(RUN / "mix_recovery_files.json", json.dumps({
                "status": "file_inventory_only", "tasks": len(tasks), "files": len(tasks) * 3,
                "original_exitcodes": original, "model_validation": "pending",
            }, ensure_ascii=False))
            print(f"FILE_INVENTORY {len(tasks)} tasks; original exitcodes retained; model validation pending", flush=True)
            return 0
        time.sleep(300)
    print("TIMEOUT waiting for schedulers/retry", flush=True)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
