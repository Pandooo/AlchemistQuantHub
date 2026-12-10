"""Print the MoE router tie scan (read-only)."""
import json
import statistics
import sys

d = json.load(open(sys.argv[1]))
print("models", d["models"], "with_tie", d["models_with_tie"])
for r in d["tight"]:
    print(r["key"], r["year"], "s%d" % r["seed"], "min_margin %.3g" % r["min_margin"], "code", r["min_margin_code"],
          "f32_vs_f64_differs", r["float32_vs_float64_expert_differs_codes"], "top3", [(c, "%.3g" % m) for c, m in r["smallest_margins"]])
r = [x for x in d["all"] if x["key"] == "resource" and x["year"] == 2020 and x["seed"] == 2][0]
print("resource 2020 s2", r["min_margin"], r["min_margin_code"], r["codes_margin_lt_1e-6"], r["smallest_margins"])
print("median min_margin", statistics.median(x["min_margin"] for x in d["all"]),
      "models with any code margin<1e-4:", sum(x["codes_margin_lt_1e-4"] > 0 for x in d["all"]),
      "total codes <1e-6:", sum(x["codes_margin_lt_1e-6"] for x in d["all"]), "<1e-4:", sum(x["codes_margin_lt_1e-4"] for x in d["all"]))
