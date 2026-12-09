#!/usr/bin/env python3
"""把米筐拉取能力部署到绿联 NAS — 让 NAS 无人值守跑每日增量。

架构 (见 references/nas_delegation.md): NAS 负责拉, 本地负责读。
  NAS 定时 update_all.py → /volume2/market/ricequant → 本机 `ugreen pull` 取回增量 → matrix

设计要点:
  · 代码走 SMB 复制 (已挂载, 比 scp 快且不依赖 SSH 传输)
  · 命令执行走 SSH (需先 ssh-copy-id 装公钥)
  · 拉取代码靠 PROJECT_ROOT=parents[5] 从脚本位置推断项目根 → NAS 复刻同层级即零改动运行
  · ★ 凭据最小化: NAS 上的 settings.yaml **只含米筐段**, 不带 gild/fmp/gogoal 等其他源的密码

用法:
    python3 deploy_to_nas.py check     # 只探测 NAS 环境, 不改动
    python3 deploy_to_nas.py deploy    # 建骨架 + 传代码 + 写精简配置
    python3 deploy_to_nas.py install   # 装 Python 依赖 (需 NAS 出网)
    python3 deploy_to_nas.py smoke     # dry-run 冒烟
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
NAS_MOUNT = Path("/Volumes/market")          # 本机看到的 SMB 挂载点
NAS_WORKDIR = "/volume2/market/aqh_worker"    # NAS 自己的视角 (SMB 共享 market = /volume2/market)
WORK_LOCAL = NAS_MOUNT / "aqh_worker"        # 同一目录, 本机视角

# 要部署的代码 (相对项目根)。rq_quota 对 config.py 是软依赖 —— 缺了不报错但配额限额
# 会静默退回 1GiB 默认值, 把主账号 20GiB 授权砍成 1/20, 所以必须带。
FILES = [
    "agent/skills/data/ricequant/scripts/rq_fetcher.py",
    "agent/skills/data/ricequant/scripts/rq_quota.py",
    "agent/skills/data/ricequant/scripts/update_all.py",
    "agent/skills/data/ricequant/scripts/rq_parallel.py",
    # pipeline_pit 类数据集 (cn_cs_forecast / cn_cs_performance) 走 RqPipeline,
    # 缺了会报 ModuleNotFoundError: No module named 'data.pipeline.sources'
    "data/pipeline/__init__.py",
    "data/pipeline/base",           # 目录: config/storage/structurer 等基类
    "data/pipeline/sources/__init__.py",
    "data/pipeline/sources/ricequant",   # 目录: pipeline/fetcher/quota/config.yaml
]


def ssh(cmd: str, timeout: int = 60, check: bool = False) -> tuple[int, str]:
    p = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no",
         "-o", "ConnectTimeout=8", f"{NAS_USER}@{NAS_HOST}", cmd],
        capture_output=True, text=True, timeout=timeout,
    )
    out = (p.stdout + p.stderr).strip()
    if check and p.returncode != 0:
        raise RuntimeError(f"SSH 失败 (rc={p.returncode}): {out[:300]}")
    return p.returncode, out


def require_ssh() -> None:
    rc, out = ssh("echo ok", timeout=15)
    if rc != 0:
        print("✗ SSH 不可用:", out[:200])
        print(f"\n  先装公钥 (会提示输一次 NAS 密码):")
        print(f"    ssh-copy-id -i ~/.ssh/id_ed25519.pub {NAS_USER}@{NAS_HOST}")
        sys.exit(1)


def cmd_check(args: argparse.Namespace) -> int:
    require_ssh()
    probe = r"""
echo "== 身份/系统/硬件 =="
echo "  用户: $(id -un) uid=$(id -u)  sudo免密: $(sudo -n true 2>/dev/null && echo yes || echo no)"
echo "  系统: $(grep PRETTY_NAME /etc/os-release 2>/dev/null | cut -d= -f2 | tr -d '\"')"
echo "  内核: $(uname -srm)"
echo "  CPU : $(nproc) 核 | $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | xargs)"
free -h 2>/dev/null | awk '/Mem:/{print "  内存: " $2 " 总 / " $7 " 可用"}'
echo
echo "== 出网 (决定能否托管拉取) =="
printf "  DNS         : "; getent hosts pypi.org >/dev/null 2>&1 && echo OK || echo FAIL
printf "  公网 ICMP   : "; ping -c1 -W3 223.5.5.5 >/dev/null 2>&1 && echo OK || echo FAIL
printf "  HTTPS PyPI  : "; curl -sI -m 10 https://pypi.org 2>/dev/null | head -1 || echo FAIL
printf "  米筐服务器  : "; curl -sI -m 10 https://rqdata.ricequant.com 2>/dev/null | head -1 || echo "(无响应或需鉴权)"
echo
echo "== 运行环境 =="
echo "  python3: $(python3 -V 2>&1)"
echo "  pip3   : $(pip3 -V 2>&1 | cut -c1-50)"
echo "  venv   : $(python3 -c 'import venv' 2>/dev/null && echo 可用 || echo '不可用(需 apt install python3-venv)')"
echo "  docker : $(docker -v 2>&1 | cut -c1-50)"
echo "  cron   : $(command -v crontab >/dev/null && echo 有 || echo 无)"
echo "  数据池 : $(df -h /volume2 2>/dev/null | tail -1)"
"""
    rc, out = ssh(probe, timeout=90)
    print(out)
    return 0


def _minimal_settings() -> str:
    """★ 合并式写入 —— 只增改 ricequant 段, 保留 NAS 上已有的其他源。

    工作区 aqh_worker 由多个源共用 (2026-09-18 起天软也在此), 整体覆盖会抹掉别人的凭据,
    表现为对方的每日拉取静默失败。所以读现有内容再合并, 不整体重写。
    仍然只带委托 NAS 拉取的源, gild/fmp/gogoal/wrds 等不外放。
    """
    import yaml

    full = yaml.safe_load((PROJECT_ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    rq = (full.get("data_sources") or {}).get("ricequant")
    if not rq:
        raise RuntimeError("settings.yaml 里没有 data_sources.ricequant")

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
    cur.setdefault("data_sources", {})["ricequant"] = rq      # 只动自己这一段
    header = (
        "# NAS worker 精简配置 — 由各 source 的 deploy_to_nas.py **合并式**写入, 勿手改\n"
        "# ★ 只含委托 NAS 拉取的数据源凭据, 其他源不外放\n"
        "# ★ 合并式 = 每个 deploy 脚本只增改自己那一段, 不覆盖别人的段\n"
    )
    return header + yaml.safe_dump(cur, allow_unicode=True, sort_keys=False)


def cmd_deploy(args: argparse.Namespace) -> int:
    require_ssh()
    if not NAS_MOUNT.is_dir():
        print(f"✗ NAS 未挂载 ({NAS_MOUNT}) — 先跑 ugreen_nas.py connect")
        return 1

    print("[1/4] 建目录骨架")
    ssh(f"mkdir -p {NAS_WORKDIR}/agent/skills/data/ricequant/scripts "
        f"{NAS_WORKDIR}/data/pipeline/base {NAS_WORKDIR}/config "
        f"{NAS_WORKDIR}/logs/ricequant {NAS_WORKDIR}/.data/raw", check=True)

    print("[2/4] 建输出 symlink  .data/raw/ricequant → /volume2/market/ricequant")
    ssh(f"ln -sfn /volume2/market/ricequant {NAS_WORKDIR}/.data/raw/ricequant", check=True)

    print("[3/4] 传代码 (走 SMB)")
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
            n = sum(1 for _ in src.rglob("*.py"))
            print(f"      ✓ {rel}/  ({n} 个 .py)")
        else:
            shutil.copy2(src, dst)
            print(f"      ✓ {rel}")

    print("[4/4] 写精简配置 (只含米筐凭据)")
    (WORK_LOCAL / "config" / "settings.yaml").write_text(_minimal_settings(), encoding="utf-8")
    print(f"      ✓ config/settings.yaml")

    rc, out = ssh(f"ls -la {NAS_WORKDIR}/.data/raw/ && "
                  f"ls {NAS_WORKDIR}/agent/skills/data/ricequant/scripts/")
    print("\n部署结果:\n" + "\n".join("  " + l for l in out.splitlines()))
    print("\n下一步:  python3 deploy_to_nas.py install")
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    require_ssh()
    print("在 NAS 上建 venv 并装依赖 (需 NAS 能访问 PyPI)…")
    cmd = (f"cd {NAS_WORKDIR} && python3 -m venv .venv 2>&1 | tail -2 && "
           f".venv/bin/pip install -q --upgrade pip 2>&1 | tail -2 && "
           f".venv/bin/pip install -q pandas pyarrow rqdatac click PyYAML 2>&1 | tail -5 && "
           f".venv/bin/python3 -c 'import pandas,pyarrow,rqdatac; print(\"依赖 OK\", pandas.__version__)'")
    rc, out = ssh(cmd, timeout=900)
    print(out)
    if rc != 0:
        print("\n若因网络失败, 可换国内镜像:")
        print(f"  ssh {NAS_USER}@{NAS_HOST} 'cd {NAS_WORKDIR} && "
              ".venv/bin/pip install -i https://mirrors.aliyun.com/pypi/simple/ pandas pyarrow rqdatac'")
    return rc


def cmd_smoke(args: argparse.Namespace) -> int:
    require_ssh()
    print("冒烟: update_all.py --dry-run (不实拉, 只列计划)")
    rc, out = ssh(f"cd {NAS_WORKDIR} && .venv/bin/python3 "
                  f"agent/skills/data/ricequant/scripts/update_all.py --dry-run 2>&1 | tail -30",
                  timeout=300)
    print(out)
    return rc


def main() -> int:
    p = argparse.ArgumentParser(description="把米筐拉取能力部署到绿联 NAS")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, help_ in (
        ("check", cmd_check, "探测 NAS 环境 (只读)"),
        ("deploy", cmd_deploy, "建骨架 + 传代码 + 写精简配置"),
        ("install", cmd_install, "在 NAS 上装 Python 依赖"),
        ("smoke", cmd_smoke, "dry-run 冒烟"),
    ):
        s = sub.add_parser(name, help=help_)
        s.set_defaults(func=fn)
    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
