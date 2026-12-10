#!/usr/bin/env python3
"""共享包统一入口：Windows 自动转发至 WSL；Linux/macOS 直接执行。"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
TARGETS = {
    "ecs": "aliyun-access/scripts/bastion.py",
    "db": "aliyun-db-readonly/scripts/pgq.py",
    "put": "aliyun-access/scripts/bput.py",
    "session": "aliyun-access/scripts/bastion_session.py",
}


def to_wsl_path(path):
    text = str(path)
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", text)
    if not m:
        if text.startswith("\\\\"):
            raise SystemExit("请把共享包解压到本机盘符目录，不支持 UNC 网络路径")
        return text
    base = os.environ.get("AQH_WSL_MNT", "/mnt").rstrip("/")
    return base + "/" + m.group(1).lower() + "/" + m.group(2).replace("\\", "/")


def doctor():
    for relative in TARGETS.values():
        path = ROOT / relative
        if not path.is_file():
            raise SystemExit("缺少配套脚本：" + relative)
    sys.path.insert(0, str(ROOT / "aliyun-access/scripts"))
    from share_config import load_config
    cfg = load_config()
    print("共享包目录：", ROOT)
    print("配套脚本：齐全；使用 Python 标准库，无项目仓库依赖")
    print("堡垒机账号：", "已填写" if (cfg.get("bastion") or {}).get("user") else "待填写本人账号")
    print("数据库账号：", "已填写" if (cfg.get("database") or {}).get("user") else "待填写本人账号")
    if os.name == "nt":
        print("WSL 程序：", "可找到" if shutil.which("wsl.exe") else "未找到，请安装 WSL2")
    print("仅完成本地结构检查；未验证网络、授权、发行版或远端服务")
    return 0


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help"):
        print("用法：py access.py {ecs|db|put|session} <子命令及参数>")
        print("本地结构检查：py access.py doctor（不连接远端）")
        print("GPU 作业请登录 quant02 后直接使用 `aqh-gpu` 整卡队列 CLI（见 aliyun-gpu-queue/SKILL.md）。")
        return 0
    if argv[0] == "gpu":
        print("GPU 作业已统一由 quant02 上的 `aqh-gpu` 整卡队列调度（禁止 kubectl exec）。请先用 ecs 登录后运行 `aqh-gpu status`。")
        return 2
    if argv[0] == "doctor":
        return doctor()
    name, args = argv[0], argv[1:]
    if name not in TARGETS:
        raise SystemExit("未知入口：" + name)
    script = ROOT / TARGETS[name]
    args = args or ["--help"]
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    if os.name == "nt":
        distro = env.get("AQH_WSL_DISTRO", "").strip()
        python = env.get("AQH_WSL_PYTHON", "").strip() or "python3"
        forwarded = [x for x in env.get("WSLENV", "").split(":") if x]
        for value in ("AQH_BASTION_PASSWORD", "AQH_MFA_CODE", "AQH_DB_PASSWORD", "PYTHONUTF8", "PYTHONDONTWRITEBYTECODE"):
            if value not in [x.split("/", 1)[0] for x in forwarded]:
                forwarded.append(value)
        forwarded = [x for x in forwarded if x.split("/", 1)[0] != "AQH_ACCESS_CONFIG"]
        if env.get("AQH_ACCESS_CONFIG"):
            forwarded.append("AQH_ACCESS_CONFIG/p")
        env["WSLENV"] = ":".join(forwarded)
        cmd = ["wsl.exe"] + (["-d", distro] if distro else [])
        cmd += ["--cd", to_wsl_path(Path.cwd()), "-e", python, "-B", to_wsl_path(script)]
        cmd += [to_wsl_path(a) for a in args]
    else:
        os.umask(0o077)
        cmd = [sys.executable, "-B", str(script), *args]
    try:
        return subprocess.run(cmd, env=env).returncode
    except FileNotFoundError:
        print("无法启动运行环境，请核对 WSL2、Python 与发行版配置")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
