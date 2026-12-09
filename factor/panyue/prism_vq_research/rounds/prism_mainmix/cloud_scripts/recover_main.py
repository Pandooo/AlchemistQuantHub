import argparse
import json
import os
import subprocess
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("key")
args = parser.parse_args()
root = Path("/lakebase/panyue/aqh")
project = root / "factor/panyue/prism_vq_research"
assignments = {
    "csi800": ("中证800", "0 1"), "dividend": ("红利", "2 3"),
    "pharma": ("医药", "4 5"), "newenergy": ("新能源", "6 7"),
    "manufacturing": ("制造", "0 1"), "resource": ("资源周期", "2 3"),
    "emerging": ("新兴产业", "4 5"), "allA": ("", "6 7"),
}
domain, gpus = assignments[args.key]
exitfile = root / "logs/jobs" / ("prism-main-" + args.key + "-1203") / "run.exitcode"
while not exitfile.exists():
    time.sleep(30)
round_name = "r3_cold" if args.key == "allA" else "PRISM_VQ_MAIN_" + args.key
env = dict(os.environ, PRISM_R2_PROJECT=str(project), PRISM_ROUND=round_name, PRISM_PACK_ROUND="r3",
           PRISM_TRAIN_DOMAIN=domain, PRISM_WARM_START="0", OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", PYTHONUNBUFFERED="1")
cmd = ["/lakebase/envs/torch29-cu128-py310/bin/python", str(Path(__file__).parent / "main_code/train_r2.py"),
       "schedule", "--configs", "h05_l20", "--variants", "style6", "--gpus", *gpus.split(),
       "--slots-per-gpu", "1" if args.key == "allA" else "2", "--poll", "5"]
if args.key == "allA":
    cmd += ["--years", *map(str, range(2016, 2024))]
for attempt in range(3):
    print("RECOVER", args.key, attempt + 1, flush=True)
    result = subprocess.run(cmd, cwd=root, env=env)
    if result.returncode == 0:
        raise SystemExit(0)
raise SystemExit(1)
