"""生成清理清单 + 删除脚本 (只生成, 不执行). 保留集: 正式因子依赖的 12 个 matrix + 择时/正式因子所需 rounds + 派生表; 其余列为可删."""
import json, pathlib, os, re
keep_codes = [c for c, _ in json.load(open("logs/runs/official_selected.json"))["chosen"]]
src = pathlib.Path("factor/panyue/l2_cancel_rhythm/exploration/factor.py").read_text()
mx = set()
for c in keep_codes:
    i = src.find(f'factor_code = "{c}"'); body = src[src.rfind("\nclass ", 0, i): src.find("\nclass ", i)]
    for name in re.findall(r'format\("([^"]+)"\)', body):
        pre = "ugreen_cn_eq_stock_l2cancel_1d_" + ("" if name.startswith("vgf") else "vg5_")
        mx.add(pre + name)
MX = pathlib.Path(".data/matrix"); size = lambda p: (sum(f.stat().st_size for f in p.rglob("*")) if p.is_dir() else p.stat().st_size)
all_l2 = sorted(p for p in MX.iterdir() if p.name.startswith("ugreen_cn_eq_stock_l2cancel_1d"))
keep_p = [p for p in all_l2 if p.name.split(".")[0] in mx]; del_p = [p for p in all_l2 if p.name.split(".")[0] not in mx]
print("matrix 保留:", sorted(set(p.name.split('.')[0] for p in keep_p)), f"{sum(size(p) for p in keep_p)/1e9:.2f} GB")
print(f"matrix 可删: {len(del_p)} 文件 {sum(size(p) for p in del_p)/1e9:.1f} GB")
RD = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds")
keep_rounds = {"r55", "r56", "r57", "r59", "r61", "r63", "r28", "r29", "r30", "r31", "r32", "r33", "r34", "r35", "r36", "r37", "r38", "r43", "r44", "r45", "r46", "latest"}
rounds = sorted([p for p in RD.iterdir() if p.is_dir()], key=lambda p: int(p.name[1:]) if p.name[1:].isdigit() else 999)
def du(p):
    return int(os.popen(f"du -sk '{p}' | cut -f1").read().strip() or 0) * 1024
del_rounds = [p for p in rounds if p.name not in keep_rounds]; dr_sz = {p.name: du(p) for p in del_rounds}
print(f"rounds 可删: {[p.name for p in del_rounds]} 共 {sum(dr_sz.values())/1e9:.1f} GB")
raw_opt = {".data/raw/derived/cn_eq_stock_l2_unknow_cancel_pair": "撤单对本地副本 514 GB (NAS 有完整副本, 删后重活读 NAS 变慢)"}
lines = ["#!/bin/zsh", "# 撤单研究清理脚本 (2026-09-21 生成). 先 dry-run 看清单, 加 --go 才真删.", "set -e", 'GO=0; [[ "$1" == "--go" ]] && GO=1', "cd /Volumes/panyue_ssd/Projects/AlchemistQuantHub", "del(){ if [[ $GO == 1 ]]; then rm -rf \"$1\"; echo \"删除 $1\"; else echo \"[dry] $1\"; fi; }",
         "", f"# ── ① matrix: 删除 {len(del_p)} 个撤单 matrix 文件 (可由 matrix/ugreen/*.py 类 + 派生表重建), 保留正式因子依赖的 {len(keep_p)} 个"]
lines += [f'del "{p}"' for p in del_p]
lines += ["", f"# ── ② rounds: 删除 {len(del_rounds)} 轮 (被后续轮覆盖 / 半途 / 空)"] + [f'del "{p}"' for p in del_rounds]
lines += ["", "# ── ③ 本地 raw 副本 (可选, 默认注释掉; NAS 为事实源)"] + [f'# del "{k}"   # {v}' for k, v in raw_opt.items()]
lines += ["", "# ── ④ 网格全量因子代码 (已缩减为正式因子版, 全量存于 git 891726a3)", 'del "factor/panyue/l2_cancel_rhythm/exploration/factor_grid_full.py"',
          "", "# ── ⑤ 已发布 artifact (不可脚本删除, 手动): 撤单节奏图谱 / 撤单节拍图谱 / 撤单节奏因子实验台 / 下单手法迁移 / 日内时段与参与者 / 没有撮合的十五分钟 / 没有说明书的因子 / 撤单群体因子 / 撤单存活时长网格 / 撤单 VWAP 网格 / 撤单 VWAP 细网格 / 撤单身份验证 / 撤单口径因子化 / 旧版撤单指纹"]
pathlib.Path("logs/runs/cleanup_delete.sh").write_text("\n".join(lines) + "\n"); os.chmod("logs/runs/cleanup_delete.sh", 0o755)
summary = {"matrix_keep": sorted(set(p.name.split('.')[0] for p in keep_p)), "matrix_del_files": len(del_p), "matrix_del_gb": round(sum(size(p) for p in del_p)/1e9, 1),
           "rounds_del": {p.name: round(dr_sz[p.name]/1e9, 2) for p in del_rounds}, "rounds_del_gb": round(sum(dr_sz.values())/1e9, 1), "raw_optional": raw_opt}
json.dump(summary, open("logs/runs/cleanup_summary.json", "w"), ensure_ascii=False, indent=1); print(json.dumps({k: v for k, v in summary.items() if k != "rounds_del"}, ensure_ascii=False))
