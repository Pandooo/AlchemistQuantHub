"""Read-only: which MIX seed tasks are not finished, grouped by round and year, with failure reasons."""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

project = Path(sys.argv[1])
root = project / "rounds/prism_mainmix"
plan = json.loads(Path(sys.argv[2]).read_text())
missing = defaultdict(list)
for t in plan["tasks"]:
    pr = project / "rounds" / t["round"] / "preds/h05_l20/style6" / f"Y{t['year']}"
    if not (pr / f"s{t['seed']}.json").exists():
        missing[t["round"].replace("PRISM_VQ_MIX_", "")].append(f"{t['year']}_{t['seed']}")
print("unfinished", sum(len(v) for v in missing.values()), "of", len(plan["tasks"]))
for k, v in sorted(missing.items()):
    c = Counter(x.split("_")[0] for x in v)
    print(f"  {k}: {len(v)} 未完成, 按年 {dict(sorted(c.items()))}")
for p in (0, 1):
    s = json.loads((root / f"schedule_pod{p}.json").read_text())
    f = s["failed"]
    print(f"pod{p}: failed {len(f)} 个;", Counter(str(v)[:45] for v in f.values()).most_common(4))
    fin = [k for k in f if not k.startswith("PRISM_VQ_MIX_allA_m30")]
    print(f"   其中非全A30分钟的 {len(fin)} 个: {fin[:8]}")
    print("   waiting:", s["waiting"])
