import argparse
import os
from pathlib import Path
import time

parser = argparse.ArgumentParser()
parser.add_argument("--jobs", type=Path, required=True)
parser.add_argument("--wait", action="append", default=[])
parser.add_argument("command", nargs=argparse.REMAINDER)
args = parser.parse_args()
command = args.command[1:] if args.command[:1] == ["--"] else args.command
assert command and args.jobs.is_absolute()
last = None
while True:
    pending = []
    for name in args.wait:
        assert Path(name).name == name
        marker = args.jobs / name / "run.exitcode"
        if not marker.exists():
            pending.append(name)
        elif int(marker.read_text()) != 0:
            raise RuntimeError(f"Dependency failed: {name}")
    if not pending:
        break
    if pending != last:
        print("WAIT", pending, flush=True)
        last = pending
    time.sleep(30)
print("EXEC", command, flush=True)
os.execvp(command[0], command)
