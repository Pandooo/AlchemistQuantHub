#!/usr/bin/env python3
"""把天软 Level-1 拉取能力部署到绿联 NAS — 无人值守跑每日增量。

架构 (与 ricequant 共用同一个 NAS 工作区):
  NAS systemd timer → /volume2/market/tinysoft/<dataset>/... → 本机 .data/market symlink 直读

★ 池内只允许 `aqh_worker` 一个工作区 (见 /volume2/market/README.md §4)。
  2026-09-18 曾另起 aqh_worker_tinysoft, 结果两套 venv、两份 settings.yaml、两个同名
  daily_update.sh 且部署脚本互相覆盖配置, 当日合并回来并删除。隔离靠**按源命名 + 合并式写入**,
  不靠再开工作区。

★ 天软账号并发上限 4 条连接 (第 5 条报 Relogin refused) —— NAS 跑的时候本机别同时拉,
  否则两边抢连接会互相踢掉。与米筐配额一样, 决策是「拉取全部委托 NAS, 本机只读」。

用法:
    python3 deploy_to_nas.py check      # 探测 NAS 环境 (只读)
    python3 deploy_to_nas.py deploy     # 建骨架 + 传代码 + 写精简配置 + 建 symlink
    python3 deploy_to_nas.py install    # 建 venv + 装依赖 (含 tspytsl)
    python3 deploy_to_nas.py smoke      # dry-run 冒烟
    python3 deploy_to_nas.py timer      # 装 systemd user timer (每交易日 22:40)
    python3 deploy_to_nas.py link       # 本机建 .data/market → SMB 挂载点
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
NAS_HOST = "192.168.31.127"
NAS_USER = "panyue10"
NAS_MOUNT = Path("/Volumes/market")                      # 本机 SMB 挂载点
NAS_WORKDIR = "/volume2/market/aqh_worker"               # NAS 视角 (池内唯一工作区)
WORK_LOCAL = NAS_MOUNT / "aqh_worker"                    # 同一目录, 本机视角
POOL_DIR = "/volume2/market/tinysoft"                    # 数据落点
LOCAL_MARKET_LINK = PROJECT_ROOT / ".data" / "market"    # 本机 symlink

# 依赖 pin — 与本机严格对齐。pandas 3.x 会把字符串列改成 PyArrow-backed dtype,
# 两边 schema 漂移且不报错 (ricequant 踩过), 所以锁死版本。
# 工作区与 ricequant 共用 venv, 基础包已在; 这里只补天软独有的 tspytsl。
PINS = ["tspytsl"]

FILES = [
    "agent/skills/data/tinysoft/scripts/ts_fetcher.py",
    "agent/skills/data/tinysoft/scripts/update_all.py",
]


def ssh(cmd: str, timeout: int = 60, check: bool = False) -> tuple[int, str]:
    p = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no",
         "-o", "ConnectTimeout=8", f"{NAS_USER}@{NAS_HOST}", cmd],
        capture_output=True, text=True, timeout=timeout,
    )
    return p.returncode, (p.stdout + p.stderr).strip()


def require_ssh() -> None:
    rc, out = ssh("echo ok", timeout=15)
    if rc != 0:
        print("✗ SSH 不可用:", out[:200])
        print(f"  先装公钥: ssh-copy-id -i ~/.ssh/id_ed25519.pub {NAS_USER}@{NAS_HOST}")
        sys.exit(1)


def cmd_check(args) -> int:
    require_ssh()
    rc, out = ssh(r"""
echo "== 系统 =="
echo "  $(grep PRETTY_NAME /etc/os-release | cut -d= -f2 | tr -d '\"')  $(uname -m)  python $(python3 -V 2>&1 | cut -d' ' -f2)"
free -h 2>/dev/null | awk '/Mem:/{print "  内存: " $2 " 总 / " $7 " 可用"}'
echo "  数据池: $(df -h /volume2 | tail -1 | awk '{print $2" 总 / "$4" 可用 / "$5" 已用"}')"
echo "== 天软连通 =="
python3 -c "
import socket,time
t0=time.time()
try:
    s=socket.create_connection(('tsl.tinysoft.com.cn',443),timeout=10); s.close()
    print('  tsl.tinysoft.com.cn:443  OK  %.2fs'%(time.time()-t0))
except Exception as e: print('  FAIL',e)"
echo "== 工作区 =="
echo "  """ + NAS_WORKDIR + r""": $(test -d """ + NAS_WORKDIR + r""" && echo 存在 || echo 未建)"
echo "  """ + POOL_DIR + r""": $(test -d """ + POOL_DIR + r""" && du -sh """ + POOL_DIR + r""" 2>/dev/null | cut -f1 || echo 未建)"
echo "  linger: $(loginctl show-user """ + NAS_USER + r""" 2>/dev/null | grep -o 'Linger=.*' || echo 未知)"
""", timeout=90)
    print(out)
    return 0


def _merged_settings() -> str:
    """★ 合并式写入 —— 只增改 tinysoft 段, 保留 NAS 上已有的其他源。

    工作区与 ricequant 共用 config/settings.yaml。整体覆盖会抹掉米筐凭据,
    导致其每日拉取静默失败, 所以这里必须读现有内容再合并。
    """
    import yaml
    full = yaml.safe_load((PROJECT_ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    ts = (full.get("data_sources") or {}).get("tinysoft")
    if not ts:
        raise RuntimeError("settings.yaml 里没有 data_sources.tinysoft")

    remote = WORK_LOCAL / "config" / "settings.yaml"
    cur = {}
    if remote.exists():
        cur = yaml.safe_load(remote.read_text(encoding="utf-8")) or {}
    proj_user = (
        os.environ.get("AQH__PROJECT__USER")
        or os.environ.get("AQH_USER")
        or (full.get("project") or {}).get("user")
        or ""
    ).strip()
    if not proj_user:
        raise RuntimeError("settings.yaml 缺少 project.user，且未设置 AQH__PROJECT__USER / AQH_USER")
    cur.setdefault("project", {"name": "AlchemistQuantHub-NASWorker", "user": proj_user})
    cur.setdefault("paths", {"data_root": ".data"})
    cur.setdefault("data_sources", {})["tinysoft"] = ts      # 只动自己这一段
    return ("# NAS worker 精简配置 — 由各 source 的 deploy_to_nas.py **合并式**写入, 勿手改\n"
            "# ★ 只含委托 NAS 拉取的数据源凭据, 其他源不外放\n"
            "# ★ 合并式 = 每个 deploy 脚本只增改自己那一段, 不覆盖别人的段\n"
            + yaml.safe_dump(cur, allow_unicode=True, sort_keys=False))


def cmd_deploy(args) -> int:
    require_ssh()
    if not NAS_MOUNT.is_dir():
        print(f"✗ NAS 未挂载 ({NAS_MOUNT}) — 先跑 agent/skills/data/ugreen/scripts/ugreen_nas.py connect")
        return 1

    print("[1/4] 建目录骨架 + 数据池")
    ssh(f"mkdir -p {NAS_WORKDIR}/agent/skills/data/tinysoft/scripts {NAS_WORKDIR}/config "
        f"{NAS_WORKDIR}/logs/tinysoft {NAS_WORKDIR}/.data/raw {NAS_WORKDIR}/ops {POOL_DIR}", check=True)

    print(f"[2/4] 建输出 symlink  .data/raw/tinysoft → {POOL_DIR}")
    ssh(f"ln -sfn {POOL_DIR} {NAS_WORKDIR}/.data/raw/tinysoft", check=True)

    print("[3/4] 传代码 (走 SMB)")
    for rel in FILES:
        src, dst = PROJECT_ROOT / rel, WORK_LOCAL / rel
        if not src.exists():
            print(f"      ✗ 缺失: {rel}")
            return 1
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        print(f"      ✓ {rel}")

    # 每日入口脚本 — timer 调它
    (WORK_LOCAL / "ops").mkdir(parents=True, exist_ok=True)
    (WORK_LOCAL / "ops" / "tinysoft_update.sh").write_text(
        "#!/bin/sh\n"
        "# 天软每日增量 — 由 aqh-tinysoft-update.timer 调用\n"
        "# ★ 入口按源命名: ops/ 下多源共存, 通用名 daily_update.sh 会互相覆盖\n"
        f"cd {NAS_WORKDIR} || exit 1\n"
        'LOG="logs/tinysoft/update_$(date +%Y%m).log"\n'
        'echo "=== $(date -Is) start ===" >> "$LOG"\n'
        # 只跑 3 秒快照, 全品种 (期权已在 DATASETS 里 enabled=False 排除)。
        # 日线不跑 —— 米筐等源已覆盖日频, 天软日线只留已落地的存量。
        ".venv/bin/python3 agent/skills/data/tinysoft/scripts/update_all.py "
        '--only-snapshot --max-days 2 >> "$LOG" 2>&1\n'
        'echo "=== $(date -Is) done rc=$? ===" >> "$LOG"\n',
        encoding="utf-8")
    ssh(f"chmod +x {NAS_WORKDIR}/ops/tinysoft_update.sh")
    print("      ✓ ops/tinysoft_update.sh")

    print("[4/4] 合并写入配置 (只增改 tinysoft 段)")
    (WORK_LOCAL / "config").mkdir(parents=True, exist_ok=True)
    (WORK_LOCAL / "config" / "settings.yaml").write_text(_merged_settings(), encoding="utf-8")
    print("      ✓ config/settings.yaml")

    rc, out = ssh(f"ls -la {NAS_WORKDIR}/.data/raw/ && ls {NAS_WORKDIR}/agent/skills/data/tinysoft/scripts/")
    print("\n部署结果:\n" + "\n".join("  " + l for l in out.splitlines()))
    print("\n下一步: python3 deploy_to_nas.py install")
    return 0


def cmd_install(args) -> int:
    require_ssh()
    print("补装天软依赖 (venv 与 ricequant 共用, 基础包已在)…")
    cmd = (
        f"cd {NAS_WORKDIR} && "
        "if [ ! -x .venv/bin/python3 ]; then "
        "  python3 -m venv --without-pip .venv && "
        "  curl -sS https://bootstrap.pypa.io/get-pip.py -o /tmp/get-pip-ts.py && "
        "  .venv/bin/python3 /tmp/get-pip-ts.py -q ; fi && "
        f".venv/bin/pip install -q {' '.join(PINS)} 2>&1 | tail -5 && "
        ".venv/bin/python3 -c \"import pandas,pyarrow,pyTSL,yaml;"
        "print('依赖 OK pandas',pandas.__version__,'pyarrow',pyarrow.__version__,'pyTSL',pyTSL.__file__)\""
    )
    rc, out = ssh(cmd, timeout=900)
    print(out)
    if rc != 0:
        print("\n若因网络失败, 换国内镜像重试:")
        print(f"  ssh {NAS_USER}@{NAS_HOST} 'cd {NAS_WORKDIR} && "
              f".venv/bin/pip install -i https://mirrors.aliyun.com/pypi/simple/ {' '.join(PINS)}'")
    return rc


def cmd_smoke(args) -> int:
    require_ssh()
    print("冒烟: update_all.py --dry-run")
    rc, out = ssh(f"cd {NAS_WORKDIR} && .venv/bin/python3 "
                  f"agent/skills/data/tinysoft/scripts/update_all.py --dry-run --start 20260901 2>&1 | tail -30",
                  timeout=600)
    print(out)
    return rc


def cmd_timer(args) -> int:
    require_ssh()
    unit_dir = f"/home/{NAS_USER}/.config/systemd/user"
    service = f"""[Unit]
Description=AQH TinySoft Level-1 daily incremental update
# 数据池没挂上就别空跑 (这个键属于 [Unit], 写进 [Service] 会静默失效)
ConditionPathIsDirectory={POOL_DIR}

[Service]
Type=oneshot
ExecStart={NAS_WORKDIR}/ops/tinysoft_update.sh
"""
    timer = """[Unit]
Description=AQH TinySoft daily update timer

[Timer]
# 天软盘后 22:00 更新, T+1 可提 T 日 —— 排在 22:40 留足余量
OnCalendar=Tue-Sat 22:40
Persistent=true
RandomizedDelaySec=300

[Install]
WantedBy=timers.target
"""
    # ★ 不能用 heredoc: 经 SSH 传一整条命令时, heredoc 的换行会被 && 串联破坏,
    #   远端报 "here-document delimited by end-of-file" 且文件写不全。改走 base64 单行。
    import base64
    b_svc = base64.b64encode(service.encode()).decode()
    b_tmr = base64.b64encode(timer.encode()).decode()
    cmds = [
        f"mkdir -p {unit_dir}",
        f"echo {b_svc} | base64 -d > {unit_dir}/aqh-tinysoft-update.service",
        f"echo {b_tmr} | base64 -d > {unit_dir}/aqh-tinysoft-update.timer",
        f"chmod 644 {unit_dir}/aqh-tinysoft-update.service {unit_dir}/aqh-tinysoft-update.timer",
        "systemctl --user daemon-reload",
        "systemctl --user enable --now aqh-tinysoft-update.timer",
        "systemctl --user list-timers aqh-tinysoft-update.timer --no-pager",
    ]
    rc, out = ssh(" && ".join(cmds), timeout=120)
    print(out)
    rc2, out2 = ssh(f"loginctl show-user {NAS_USER} | grep Linger")
    print("\n" + out2)
    if "Linger=no" in out2:
        print(f"\n⚠ Linger=no — SSH 断开后 timer 会停。需在 NAS 上执行 (要密码):")
        print(f"    sudo loginctl enable-linger {NAS_USER}")
    return rc


def cmd_link(args) -> int:
    """本机 .data/market → SMB 挂载点, 天软数据即 .data/market/tinysoft/。"""
    if not NAS_MOUNT.is_dir():
        print(f"✗ NAS 未挂载 ({NAS_MOUNT}) — 先跑 ugreen_nas.py connect")
        return 1
    LOCAL_MARKET_LINK.parent.mkdir(parents=True, exist_ok=True)
    if LOCAL_MARKET_LINK.is_symlink() or LOCAL_MARKET_LINK.exists():
        if LOCAL_MARKET_LINK.is_symlink():
            LOCAL_MARKET_LINK.unlink()
        else:
            print(f"✗ {LOCAL_MARKET_LINK} 已存在且不是 symlink — 手工确认后再跑")
            return 1
    LOCAL_MARKET_LINK.symlink_to(NAS_MOUNT)
    print(f"✓ {LOCAL_MARKET_LINK} → {NAS_MOUNT}")
    ts = LOCAL_MARKET_LINK / "tinysoft"
    print(f"  天软数据集: {ts}  ({'存在' if ts.is_dir() else '待 NAS 首次落地'})")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="把天软拉取能力部署到绿联 NAS")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, help_ in (
        ("check", cmd_check, "探测 NAS 环境 (只读)"),
        ("deploy", cmd_deploy, "建骨架 + 传代码 + 精简配置 + symlink"),
        ("install", cmd_install, "建 venv + 装依赖 (含 tspytsl)"),
        ("smoke", cmd_smoke, "dry-run 冒烟"),
        ("timer", cmd_timer, "装 systemd user timer"),
        ("link", cmd_link, "本机建 .data/market → SMB 挂载点"),
    ):
        s = sub.add_parser(name, help=help_)
        s.set_defaults(func=fn)
    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
