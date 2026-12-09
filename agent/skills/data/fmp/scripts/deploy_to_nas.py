#!/usr/bin/env python3
"""把 FMP 日度增量更新能力部署到绿联 NAS —— 纯 stdlib。

架构 (与米筐同构, 见 ricequant/references/nas_delegation.md):

    FMP API ──[NAS systemd timer, 每日]──→ /volume2/market/fmp/
                                                │
                                          [ugreen pull 增量]
                                                ↓
                                本地 .data/raw/fmp/ (真实目录) ──→ matrix

为什么委托 NAS: 本机关机/带走就漏更新。FMP 是美股源, 更新窗口在美东收盘后
(北京时间凌晨), 正是本机最可能关着的时候。

★ 工作区 /volume2/market/aqh_worker 由多源共用 (已有 ricequant + tinysoft),
  所以 settings.yaml 是**合并式**写入, 只增改 fmp 段。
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
NAS_MOUNT = Path("/Volumes/market")           # 本机看到的 SMB 挂载点
NAS_WORKDIR = "/volume2/market/aqh_worker"     # NAS 自己的视角
WORK_LOCAL = NAS_MOUNT / "aqh_worker"          # 经 SMB 写同一目录

#: 要传的代码。只带 `cli update` 这条路径要用到的, 不外放其他源。
#: ★ clients/ 只传 fmp_client.py —— 整目录会把港股/钢联/同花顺/WRDS 的客户端
#:   一起带上去, 那些源没有委托 NAS, 代码不该出现在那儿。
FILES = [
    "data/pipeline/__init__.py",
    "data/pipeline/base",                       # config.py 的 import 链要整个 base
    "data/pipeline/clients/__init__.py",
    "data/pipeline/clients/fmp_client.py",
    "data/pipeline/sources/__init__.py",
    "data/pipeline/sources/fmp",                # cli/fetcher/pipeline/storage/config.yaml
    "agent/skills/data/fmp/scripts/fmp_us_eod.py",   # EOD 按日批量增量入口
]

#: NAS 侧日更入口 (按源命名 —— 通用名在多源共存时会被覆盖)
OPS_SH = "ops/fmp_update.sh"
UNIT = "aqh-fmp-update"


def ssh(cmd: str, timeout: int = 60, check: bool = False) -> tuple[int, str]:
    p = subprocess.run(
        ["ssh", "-o", "ConnectTimeout=8", "-o", "BatchMode=yes",
         f"{NAS_USER}@{NAS_HOST}", cmd],
        capture_output=True, text=True, timeout=timeout)
    out = (p.stdout or "") + (p.stderr or "")
    if check and p.returncode != 0:
        raise RuntimeError(f"NAS 命令失败 ({p.returncode}): {cmd}\n{out}")
    return p.returncode, out


def require_ssh() -> None:
    rc, out = ssh("echo ok")
    if rc != 0 or "ok" not in out:
        sys.exit(f"✗ SSH 不通 ({NAS_USER}@{NAS_HOST})。先跑:\n"
                 f"  ssh-copy-id -i ~/.ssh/id_ed25519.pub {NAS_USER}@{NAS_HOST}\n{out}")


def cmd_check(args: argparse.Namespace) -> int:
    require_ssh()
    probe = r"""
printf "  系统        : "; . /etc/os-release 2>/dev/null && echo "$PRETTY_NAME $(uname -r)"
printf "  Python      : "; python3 -V 2>&1
printf "  工作区      : "; ls -d /volume2/market/aqh_worker 2>/dev/null || echo "(未建)"
printf "  venv        : "; /volume2/market/aqh_worker/.venv/bin/python3 -V 2>/dev/null || echo "(未建)"
printf "  数据池 fmp  : "; du -sh /volume2/market/fmp 2>/dev/null || echo "(未推送)"
printf "  FMP 可达    : "; curl -sI -m 10 https://financialmodelingprep.com 2>/dev/null | head -1 || echo "(无响应)"
printf "  已有 timer  : "; systemctl --user list-timers --no-legend 2>/dev/null | awk '{print $NF}' | tr '\n' ' '; echo
printf "  linger      : "; loginctl show-user panyue10 2>/dev/null | grep -i linger || echo "(查不到)"
"""
    rc, out = ssh(probe, timeout=90)
    print(out)
    return 0


def _merged_settings() -> str:
    """★ 合并式 —— 只增改 fmp 段, 保留 NAS 上已有的 ricequant / tinysoft 段。

    整体覆盖会抹掉别人的凭据, 表现为对方的每日拉取静默失败 (米筐那边踩过)。
    """
    import yaml

    full = yaml.safe_load((PROJECT_ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    fmp = (full.get("data_sources") or {}).get("fmp")
    if not fmp:
        raise RuntimeError("settings.yaml 里没有 data_sources.fmp")
    if not fmp.get("api_key"):
        raise RuntimeError("data_sources.fmp.api_key 为空 —— NAS 上取不到 key 会静默失败")
    if not fmp.get("sec_user_agent"):
        # 用户 2026-10-07 裁定暂不配 —— 只告警不阻断部署, 其余 21 个数据集照常日更
        print("  ⚠ data_sources.fmp.sec_user_agent 为空 —— us_acs_lifecycle_event 访问 SEC 会每天失败")

    remote = WORK_LOCAL / "config" / "settings.yaml"
    cur = yaml.safe_load(remote.read_text(encoding="utf-8")) if remote.exists() else {}
    cur = cur or {}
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
    cur.setdefault("data_sources", {})["fmp"] = fmp          # 只动自己这一段
    header = (
        "# NAS worker 精简配置 — 由各 source 的 deploy_to_nas.py **合并式**写入, 勿手改\n"
        "# ★ 只含委托 NAS 拉取的数据源凭据, 其他源不外放\n"
        "# ★ 合并式 = 每个 deploy 脚本只增改自己那一段, 不覆盖别人的段\n"
    )
    return header + yaml.safe_dump(cur, allow_unicode=True, sort_keys=False)


UPDATE_SH = f"""#!/bin/bash
# FMP 日度增量更新 — 由 systemd user timer 调起, 勿手改 (deploy_to_nas.py 生成)
set -o pipefail
cd {NAS_WORKDIR} || exit 1

# ★ 本节点是纯取数节点: 只把字节抓进数据池, 不写 raw_registry。
#   raw_registry 是"本工作区有哪些数据集可消费"的账, 属于消费侧;
#   NAS 上没有 quant_core, 真让它注册也只会写进一个没人读的本地 sqlite。
export AQH_RAW_REGISTRY=off

# ★ us_acs_lifecycle_event 访问 SEC.gov, Fair Access 要求可联系的 User-Agent。
#   值放 settings.yaml 的 data_sources.fmp.sec_user_agent (gitignored), 不进仓库;
#   缺了该数据集每天 fail (2026-09-18 部署起连续失败, 10-07 才发现)。
export SEC_USER_AGENT="$(.venv/bin/python3 -c "import yaml;print((yaml.safe_load(open('config/settings.yaml'))['data_sources']['fmp'].get('sec_user_agent') or ''))")"

LOG="{NAS_WORKDIR}/logs/fmp/update_$(date +%Y%m).log"
mkdir -p "$(dirname "$LOG")"

# ★ 逐个数据集跑, 不用 `cli update` 的全量模式:
#   update_all 遇到第一个失败就整轮中止 —— 供应商偶发返回一条重复记录
#   (实测 mergers-acquisitions-latest 就会), 其余 21 个数据集就全都不更了。
#   交互式用 update_all 的严格语义没问题, 无人值守的日更必须能带伤前进。
{{
  echo "=== $(date '+%F %T') fmp update 开始 ==="
  DS=$(.venv/bin/python3 -c "import yaml;print(' '.join(yaml.safe_load(open('data/pipeline/sources/fmp/config.yaml'))['datasets']))")
  ok=0; bad=0; failed=""
  for d in $DS; do
    if .venv/bin/python3 -m data.pipeline.sources.fmp.cli update "$d"; then
      ok=$((ok+1))
    else
      bad=$((bad+1)); failed="$failed $d"
      echo "  !! $d 失败 (继续下一个)"
    fi
  done
  echo "=== $(date '+%F %T') 完成: 成功 $ok / 失败 $bad ==="
  [ $bad -gt 0 ] && echo "失败清单:$failed"
  exit $bad
}} >> "$LOG" 2>&1
"""

SERVICE = f"""[Unit]
Description=AQH FMP daily incremental update
# 数据池没挂载时不空跑 —— 空跑会在本地目录里建出一份假的 raw
ConditionPathIsDirectory=/volume2/market/fmp

[Service]
Type=oneshot
ExecStart={NAS_WORKDIR}/{OPS_SH}
"""

TIMER = """[Unit]
Description=AQH FMP daily incremental update timer

[Timer]
# 美东收盘后 (北京时间次日 06:30) —— FMP 的日线要等美股收盘结算
OnCalendar=Tue-Sat 06:30
Persistent=true
RandomizedDelaySec=600

[Install]
WantedBy=timers.target
"""


def cmd_deploy(args: argparse.Namespace) -> int:
    require_ssh()
    if not NAS_MOUNT.is_dir():
        print(f"✗ NAS 未挂载 ({NAS_MOUNT}) — 先跑 ugreen_nas.py connect")
        return 1

    print("[1/5] 建目录骨架")
    ssh(f"mkdir -p {NAS_WORKDIR}/agent/skills/data/fmp/scripts "
        f"{NAS_WORKDIR}/data/pipeline/{{base,clients,sources/fmp}} "
        f"{NAS_WORKDIR}/config {NAS_WORKDIR}/ops "
        f"{NAS_WORKDIR}/logs/fmp {NAS_WORKDIR}/.data/raw", check=True)

    print("[2/5] 建输出 symlink  .data/raw/fmp → /volume2/market/fmp")
    ssh(f"ln -sfn /volume2/market/fmp {NAS_WORKDIR}/.data/raw/fmp", check=True)

    print("[3/5] 传代码 (走 SMB)")
    for rel in FILES:
        src = PROJECT_ROOT / rel
        if not src.exists():
            print(f"      ✗ 缺失: {rel}")
            return 1
        dst = WORK_LOCAL / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            print(f"      ✓ {rel}/  ({sum(1 for _ in src.rglob('*.py'))} 个 .py)")
        else:
            shutil.copy2(src, dst)
            print(f"      ✓ {rel}")

    print("[4/5] 写合并式配置 (只增改 fmp 段)")
    (WORK_LOCAL / "config").mkdir(parents=True, exist_ok=True)
    (WORK_LOCAL / "config" / "settings.yaml").write_text(_merged_settings(), encoding="utf-8")
    print("      ✓ config/settings.yaml")

    print("[5/5] 写日更入口")
    sh = WORK_LOCAL / OPS_SH
    sh.parent.mkdir(parents=True, exist_ok=True)
    sh.write_text(UPDATE_SH, encoding="utf-8")
    ssh(f"chmod +x {NAS_WORKDIR}/{OPS_SH}", check=True)
    print(f"      ✓ {OPS_SH}")

    rc, out = ssh(f"ls -la {NAS_WORKDIR}/.data/raw/ && ls {NAS_WORKDIR}/data/pipeline/sources/fmp/")
    print("\n部署结果:\n" + "\n".join("  " + l for l in out.splitlines()))
    print("\n下一步:  deploy_to_nas.py smoke  →  deploy_to_nas.py timer")
    return 0


def cmd_smoke(args: argparse.Namespace) -> int:
    require_ssh()
    print("冒烟①: 依赖与配置 (不打 API)")
    rc, out = ssh(
        f"cd {NAS_WORKDIR} && .venv/bin/python3 -c \""
        f"import sys; sys.path.insert(0,'.');"
        f"from data.pipeline.clients.fmp_client import get_api_key;"
        f"k=get_api_key(); print('api_key 长度', len(k));"
        f"import pandas,pyarrow,click; print('pandas',pandas.__version__,'pyarrow',pyarrow.__version__)\"",
        timeout=180)
    print(out)
    if rc != 0:
        return rc
    print("冒烟②: status (读 raw 水位, 不打 API)")
    rc, out = ssh(f"cd {NAS_WORKDIR} && .venv/bin/python3 -m data.pipeline.sources.fmp.cli "
                  f"status 2>&1 | tail -25", timeout=300)
    print(out)
    return rc


def cmd_timer(args: argparse.Namespace) -> int:
    require_ssh()
    d = "~/.config/systemd/user"
    print("装 systemd user timer")
    # ★ 不用 heredoc 直接写 —— heredoc 会给 unit 带上可执行/world-writable 位,
    #   systemd-analyze verify 会警告。写完统一 chmod 644。
    svc = SERVICE.replace("'", "'\\''")
    tmr = TIMER.replace("'", "'\\''")
    rc, out = ssh(
        f"mkdir -p {d} && printf '%s' '{svc}' > {d}/{UNIT}.service && "
        f"printf '%s' '{tmr}' > {d}/{UNIT}.timer && "
        f"chmod 644 {d}/{UNIT}.service {d}/{UNIT}.timer && "
        f"systemctl --user daemon-reload && "
        f"systemctl --user enable --now {UNIT}.timer && "
        f"systemctl --user list-timers {UNIT}.timer --no-pager", timeout=120)
    print(out)
    print("\n★ 别忘了 linger: SSH 断开后 user session 结束, timer 会停。")
    print(f"   在 NAS 上执行 (需密码): sudo loginctl enable-linger {NAS_USER}")
    print(f"   验证: loginctl show-user {NAS_USER} | grep Linger   应为 Linger=yes")
    return rc


def cmd_run_once(args: argparse.Namespace) -> int:
    """立刻手动跑一次日更 (不等 timer), 用来验证端到端。"""
    require_ssh()
    print("手动触发一次 fmp update (真打 API, 可能几分钟)…")
    rc, out = ssh(f"cd {NAS_WORKDIR} && timeout 3600 {NAS_WORKDIR}/{OPS_SH}; "
                  f"tail -20 {NAS_WORKDIR}/logs/fmp/update_$(date +%Y%m).log", timeout=3700)
    print(out)
    return rc


def main() -> int:
    p = argparse.ArgumentParser(description="把 FMP 日更部署到绿联 NAS")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, help_ in (
        ("check", cmd_check, "探测 NAS 环境 (只读)"),
        ("deploy", cmd_deploy, "建骨架 + 传代码 + 合并配置 + 写日更入口"),
        ("smoke", cmd_smoke, "冒烟: 依赖/配置/status (不打 API)"),
        ("timer", cmd_timer, "装 systemd user timer"),
        ("run-once", cmd_run_once, "立刻手动跑一次日更 (真打 API)"),
    ):
        s = sub.add_parser(name, help=help_)
        s.set_defaults(func=fn)
    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
