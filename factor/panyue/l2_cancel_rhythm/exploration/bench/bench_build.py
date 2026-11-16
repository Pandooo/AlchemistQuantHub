"""把 bench_data.json 注入 bench_template.html → bench.html (可发布的工作台页)。"""
import pathlib
tpl = pathlib.Path("logs/runs/bench_template.html").read_text()
data = pathlib.Path("logs/runs/bench_data.json").read_text()
assert "</script>" not in data and "DATA_BLOB" in tpl
out = pathlib.Path("logs/runs/bench.html"); out.write_text(tpl.replace("DATA_BLOB", data))
print(f"写出 {out} {out.stat().st_size/1e6:.2f} MB")
