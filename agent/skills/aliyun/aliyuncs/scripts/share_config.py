"""共享包本地配置与交互输入；不读取原工作区或个人技能凭据。"""
from pathlib import Path
import getpass
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[2]


def load_config():
    custom = os.environ.get("AQH_ACCESS_CONFIG", "").strip()
    path = Path(custom).expanduser() if custom else ROOT / "config.json"
    if not path.exists():
        if custom:
            raise SystemExit("AQH_ACCESS_CONFIG 指定的配置文件不存在")
        path = ROOT / "config.example.json"
    try:
        cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise SystemExit("读取共享包配置失败：" + str(exc))
    if not isinstance(cfg, dict):
        raise SystemExit("共享包配置必须为 JSON 对象")
    return cfg


def read_secret(label, env_name):
    secret = os.environ.get(env_name, "")
    if secret:
        return secret
    if not sys.stdin.isatty():
        raise SystemExit("请在本人交互终端输入" + label + "，或通过临时环境变量提供；不要写进命令、文档或日志")
    return getpass.getpass(label + "（不回显）：")
