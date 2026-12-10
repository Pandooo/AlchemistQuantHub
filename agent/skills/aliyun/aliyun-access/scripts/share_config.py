"""共享包本地配置与交互输入；不读取原工作区或个人技能凭据。"""
from pathlib import Path
import getpass
import json
import os
import sys

SKILL_DIR = Path(__file__).resolve().parent.parent
ROOT = SKILL_DIR.parent

_DEFAULT_CONFIG = {
    "bastion": {
        "host": "cnlindvhpy-public.bastionhost.aliyuncs.com",
        "ip": "47.116.142.27",
        "port": 60022,
        "user": "",
        "asset": "quant02",
        "asset_account": "",
    },
    "gpu": {
        "pod": "nffund-pod-0",
        "container": "openclip",
        "namespace": "nffund",
    },
    "database": {
        "host": "pc-uf648l6ngzk0e1a8c.rwlb.rds.aliyuncs.com",
        "port": 1521,
        "user": "",
        "default_db": "gogoal",
    },
}


def load_config():
    custom = os.environ.get("AQH_ACCESS_CONFIG", "").strip()
    if custom:
        path = Path(custom).expanduser()
        if not path.exists():
            raise SystemExit("AQH_ACCESS_CONFIG 指定的配置文件不存在")
    else:
        candidates = (
            Path.cwd() / "config.json",
            SKILL_DIR / "config.json",
            ROOT / "config.json",
            SKILL_DIR / "config.example.json",
            ROOT / "config.example.json",
        )
        path = next((p for p in candidates if p.is_file()), None)
        if path is None:
            return json.loads(json.dumps(_DEFAULT_CONFIG))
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
