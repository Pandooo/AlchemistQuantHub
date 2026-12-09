"""cli — argparse 组装 + dispatch (bin/aqh 与 python -m AQH 共用入口)。"""
from __future__ import annotations

import argparse

from AQH.commands.artifacts import cmd_artifacts
from AQH.commands.data import cmd_data
from AQH.commands.doctor import cmd_doctor
from AQH.commands.misc import cmd_submit, cmd_upgrade
from AQH.commands.plugin import cmd_plugin
from AQH.commands.smoke import cmd_smoke
from AQH.init import run_init
from AQH.workspace import _reexec_in_venv


def main() -> int:
    ap = argparse.ArgumentParser(prog="aqh", description="AQH 研究员工作区 CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="初始化工作区 (10 步状态机, 幂等可续跑)")
    p.add_argument("--user", help="研究员标识 (factor/<author>/ 隔离)")
    p.add_argument("--pool", help="数据池路径 (覆盖云端配置 data_pool.remote)")
    p.add_argument("--cloud-root", dest="cloud_root", help="云端配置根 (含 aqh/bootstrap/init_config.yaml)")
    p.add_argument("--profile", choices=["workstation", "pool"], help="安装形态 (默认取云端 defaults.profile)")
    p.add_argument("--answers", help="非交互应答文件 (YAML 扁平键值: user/pool/cloud_root/profile)")
    p.add_argument("-y", "--yes", action="store_true", help="非交互 (必填缺失即报错)")
    p.add_argument("--force", action="store_true", help="强制重渲染 settings.yaml / auto_compute.yaml")
    p.add_argument("--fresh", action="store_true", help="清空 .aqh/init_state.json 从头执行")
    p.add_argument("--no-cloud", dest="no_cloud", action="store_true",
                   help="离线模式 (跳过云端配置, settings 走 example 文本替换)")
    p.add_argument("--no-plugins", action="store_true", help="跳过 public plugins 安装")
    p.add_argument("--probe", action="store_true", help="machines 步逐机 ssh 探测 (best-effort)")
    p.add_argument("--from-step", dest="from_step", metavar="NAME", help="从指定步骤开始 (之前步骤本轮不碰)")
    p.add_argument("--only-steps", dest="only_steps", metavar="a,b", help="只跑指定步骤 (逗号分隔)")
    p.set_defaults(func=run_init)

    p = sub.add_parser("doctor", help="环境自检")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("data", help="数据池同步")
    p.add_argument("action", choices=["pull", "push-registry"])
    p.add_argument("--core", action="store_true", help="拉核心 matrix 集 (含注册层)")
    p.add_argument("--matrix", nargs="*", help="指定 matrix 名")
    p.add_argument("--standard", action="store_true", help="同步 factor|strategy 两域 (code+result)")
    p.add_argument("--registry", action="store_true", help="同步 matrix 注册层 (回放契约)")
    p.add_argument("--raw", nargs="*", help="拉 raw 数据集只读镜像 (自建 matrix 输入)")
    p.set_defaults(func=cmd_data)

    p = sub.add_parser("smoke", help="冒烟测试")
    p.set_defaults(func=cmd_smoke)

    p = sub.add_parser("plugin", help="插件市场")
    p.add_argument("action", choices=["list", "install", "publish"])
    p.add_argument("target", nargs="?")
    p.set_defaults(func=cmd_plugin)

    p = sub.add_parser("submit", help="产物投稿 (P2)")
    p.add_argument("kind", choices=["factor", "strategy", "experience"])
    p.add_argument("path")
    p.set_defaults(func=cmd_submit)

    p = sub.add_parser("upgrade", help="升级托管区")
    p.add_argument("-y", "--yes", action="store_true")
    p.set_defaults(func=cmd_upgrade)

    p = sub.add_parser("artifacts", help="Artifacts 路由微服务 (start / check / list)")
    p.add_argument("action", choices=["start", "check", "list"], nargs="?", default="list")
    p.add_argument("--host", help="监听地址 (默认 127.0.0.1)")
    p.add_argument("--port", type=int, help="监听端口 (默认 8800)")
    p.set_defaults(func=cmd_artifacts)

    args = ap.parse_args()
    if args.cmd not in ("init",):  # init 阶段可能还没 venv
        _reexec_in_venv()
    return args.func(args)
