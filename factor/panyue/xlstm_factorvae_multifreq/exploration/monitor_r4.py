#!/usr/bin/env python3
"""r4 三机训练持久化监控 (本地运行, SSH 三台 featurize 远端).

职责: ① 年度×seed checkpoint 进度表 ② 三机 GPU/进程/OOM 健康 ③ epoch/best 推进
④ 与上一轮历史 diff 出健康告警 (进程掉/OOM/CUDA/epoch 停滞/GPU 空转) ⑤ 追加历史追踪行.

历史文件: logs/r4_monitor/history.jsonl (gitignore, 维度: ts × dataset × year × seed_count + 健康).
用法: .venv/bin/python factor/panyue/xlstm_factorvae_multifreq/exploration/monitor_r4.py
"""
from __future__ import annotations
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]
CFG = ROOT / "config" / "auto_compute.yaml"
HIST = ROOT / "logs" / "r4_monitor" / "history.jsonl"
REMOTE_CODE = "/home/featurize/work/aqh/code"
RB = f"{REMOTE_CODE}/factor/panyue/xlstm_factorvae_multifreq/rounds/r4"
CK = f"{RB}/checkpoints/stage1"
YEARS = [2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025]
SEEDS = [0, 1, 2, 3, 4]
# 机器 -> (dataset, 期望进程数 = 训练并发 + 1 dag wrapper)
MACHINES = {
    "nvda40903": {"dataset": "daily", "expect_proc": 6},
    "nvda5090a": {"dataset": "weekly", "expect_proc": 6},
    "nvda6000a": {"dataset": "intraday", "expect_proc": 4},
}


def _remotes():
    c = yaml.safe_load(CFG.read_text())
    return c["featurize"]["remotes"]


def _ssh(rc: dict, cmd: str, timeout: int = 30) -> str:
    ssh = rc["ssh"]
    full = ["sshpass", "-p", ssh["password"], "ssh", "-p", str(ssh["port"]),
            "-o", "StrictHostKeyChecking=no", "-o", f"ConnectTimeout={timeout}",
            f"{ssh['user']}@{ssh['host']}", cmd]
    try:
        return subprocess.run(full, capture_output=True, text=True, timeout=timeout + 15).stdout
    except Exception as e:  # noqa: BLE001
        return f"__SSH_ERR__ {e}"


# 每机器一条 SSH: GPU + 进程清单 + OOM/CUDA + (该机数据集)运行seed的 epoch/best
PER_MACHINE = r'''
RB=%s
echo "GPU $(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits 2>/dev/null|head -1)"
echo "NPROC $(pgrep -fc train-stage1 2>/dev/null)"
echo "OOM $(find $RB/logs -name "fleet_%s*.log" -mmin -35 2>/dev/null|xargs grep -lc "out of memory" 2>/dev/null|wc -l)"
echo "CUDA $(find $RB/logs -name "fleet_%s*.log" -mmin -35 2>/dev/null|xargs grep -lc "no kernel image" 2>/dev/null|wc -l)"
for p in $(pgrep -f "train-stage1.*%s" 2>/dev/null); do
  t=$(tr "\0" " " </proc/$p/cmdline 2>/dev/null|grep -oE "seed [0-9]+ --year [0-9]+")
  s=$(echo "$t"|grep -oE "seed [0-9]+"|grep -oE "[0-9]+"); y=$(echo "$t"|grep -oE "year [0-9]+"|grep -oE "[0-9]+")
  [ -z "$s" ] && continue
  ep=$(tail -1 $RB/logs/fleet_%s_seed${s}_y${y}.log 2>/dev/null|grep -oE "ep=[0-9]+/[0-9]+ .*best=[0-9.]+"|grep -oE "ep=[0-9]+|best=[0-9.]+"|tr "\n" " ")
  echo "RUN seed=$s year=$y $ep"
done
'''


def _grid(rc: dict) -> dict:
    """从共享 NFS 读三数据集 year×seed 完成网格 (任一机器可读)."""
    cmd = (f'for d in daily weekly intraday; do for y in {" ".join(map(str, YEARS))}; do '
           f'n=0; for s in 0 1 2 3 4; do [ -s "{CK}/$d/$y/seed_$s.pt" ] && n=$((n+1)); done; '
           f'echo "$d $y $n"; done; done')
    out = _ssh(rc, cmd)
    grid = {d: {y: 0 for y in YEARS} for d in ("daily", "weekly", "intraday")}
    for ln in out.splitlines():
        p = ln.split()
        if len(p) == 3 and p[0] in grid:
            grid[p[0]][int(p[1])] = int(p[2])
    return grid


def _parse_machine(out: str) -> dict:
    info = {"gpu_mem": None, "gpu_util": None, "nproc": None, "oom": 0, "cuda": 0, "run": {}}
    for ln in out.splitlines():
        if ln.startswith("GPU "):
            v = ln[4:].split(",")
            if len(v) == 2 and v[0].strip().isdigit():
                info["gpu_mem"], info["gpu_util"] = int(v[0]), int(v[1])
        elif ln.startswith("NPROC "):
            info["nproc"] = int(ln.split()[1]) if ln.split()[1:] and ln.split()[1].isdigit() else None
        elif ln.startswith("OOM "):
            info["oom"] = int(ln.split()[1]) if ln.split()[1:] and ln.split()[1].isdigit() else 0
        elif ln.startswith("CUDA "):
            info["cuda"] = int(ln.split()[1]) if ln.split()[1:] and ln.split()[1].isdigit() else 0
        elif ln.startswith("RUN "):
            d = dict(tok.split("=", 1) for tok in ln[4:].split() if "=" in tok)
            key = f"{d.get('seed')}|{d.get('year')}"
            info["run"][key] = {"ep": d.get("ep"), "best": d.get("best")}
    return info


def _machine(rc: dict, ds: str) -> dict:
    """SSH 拉取单机状态; 瞬态超时重试 1 次 (featurize 网关偶发抖动)."""
    info = {"gpu_mem": None, "gpu_util": None, "nproc": None, "oom": 0, "cuda": 0, "run": {}}
    for _ in range(2):
        info = _parse_machine(_ssh(rc, PER_MACHINE % (RB, ds, ds, ds, ds)))
        if info["nproc"] is not None or info["gpu_util"] is not None:
            break
    return info


def main() -> int:
    rs = _remotes()
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    grid = _grid(rs["nvda6000a"])
    machines = {name: _machine(rs[name], m["dataset"]) for name, m in MACHINES.items()}

    prev = None
    if HIST.exists():
        lines = [ln for ln in HIST.read_text().splitlines() if ln.strip()]
        if lines:
            prev = json.loads(lines[-1])
    gap_sec = 0
    if prev:
        try:
            gap_sec = (datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
                       - datetime.strptime(prev["ts"], "%Y-%m-%d %H:%M:%S")).total_seconds()
        except (ValueError, KeyError):
            gap_sec = 0

    # 健康告警
    alerts = []
    for name, m in MACHINES.items():
        info = machines[name]
        ds = m["dataset"]
        if info["nproc"] is None and info["gpu_util"] is None:
            alerts.append(f"⚠ {name}({ds}) 本轮 SSH 2 次无响应/超时, 无法判定健康 (非确认故障, 下轮复查)")
            continue
        if info["nproc"] is not None and info["nproc"] < m["expect_proc"]:
            alerts.append(f"⚠ {name}({ds}) 进程 {info['nproc']}/{m['expect_proc']} 偏低")
        if info["oom"]:
            alerts.append(f"🛑 {name}({ds}) 近35min OOM 命中 {info['oom']} 个日志")
        if info["cuda"]:
            alerts.append(f"🛑 {name}({ds}) 近35min CUDA no-kernel 命中 {info['cuda']} 个日志")
        if info["nproc"] and info["gpu_util"] is not None and info["gpu_util"] < 5:
            alerts.append(f"⚠ {name}({ds}) GPU util {info['gpu_util']}% 但有进程 (可能卡/换epoch)")
        # epoch 停滞: 仅当快照间隔 ≥20min (远大于最慢 epoch ~13min) 时才判定, 否则 epoch 本就来不及推进 (防假阳性)
        if prev and name in prev.get("machines", {}) and gap_sec >= 1200:
            pr = prev["machines"][name].get("run", {})
            for k, cur in info["run"].items():
                if k in pr and pr[k] == cur and cur.get("ep"):
                    alerts.append(f"⚠ {name}({ds}) seed={k.split('|')[0]} y={k.split('|')[1]} "
                                  f"epoch 停滞在 {cur['ep']} ≥{gap_sec // 60}min 未推进")

    # 渲染
    print(f"===== r4 三机监控 {ts}" + (f"  (上轮 {prev['ts']})" if prev else "") + " =====")
    print(f"{'数据集':<9}" + "".join(f"{y:>6}" for y in YEARS) + f"{'合计':>7}{'Δ':>5}")
    totals = {}
    for d in ("daily", "weekly", "intraday"):
        tot = sum(grid[d].values())
        totals[d] = tot
        pt = prev["totals"][d] if prev and "totals" in prev and d in prev["totals"] else tot
        cells = "".join(f"{grid[d][y]:>6}" for y in YEARS)
        print(f"{d:<9}{cells}{tot:>6}/40{tot - pt:>+5}")
    print("--- 机器 ---")
    for name, m in MACHINES.items():
        i = machines[name]
        print(f"{name}({m['dataset']}): gpu={i['gpu_mem']}MiB/{i['gpu_util']}% "
              f"proc={i['nproc']} oom={i['oom']} cuda={i['cuda']} 运行={len(i['run'])}")
        for k, r in sorted(i["run"].items()):
            print(f"    s{k.split('|')[0]} y{k.split('|')[1]} {r['ep']} {r['best'] or ''}")
    print("--- 健康 ---")
    print("\n".join(alerts) if alerts else "✅ 三机均健康 (进程满载 / 无 OOM·CUDA / epoch 在推进)")

    # 追加历史
    HIST.parent.mkdir(parents=True, exist_ok=True)
    row = {"ts": ts, "totals": totals, "grid": grid,
           "machines": {n: machines[n] for n in MACHINES}, "alerts": alerts}
    with HIST.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"--- 历史已追加 {HIST.relative_to(ROOT)} (第 {sum(1 for _ in HIST.open())} 行) ---")
    return 0


if __name__ == "__main__":
    sys.exit(main())
