"""workspace — aqh CLI 共享底座 (路径常量 / venv 重入 / settings 合并 / 输出工具)。

设计约束: 仅标准库 + (venv 内) yaml; init 阶段无 venv 时只做文本替换。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

# bin/cli/AQH/workspace.py → parents: [0]=AQH [1]=cli [2]=bin [3]=repo 根
ROOT = Path(__file__).resolve().parents[3]
PKG_PARENT = ROOT / "bin" / "cli"  # AQH 包所在目录 (PYTHONPATH 兜底用)
VENV_PY = ROOT / ".venv" / "bin" / "python"
DEFAULT_PLUGINS_REPO = "git@github.com:Pandooo/aqh-plugins.git"
DEFAULT_DIST_REPO = "git@github.com:Pandooo/aqh-dist.git"

C_OK, C_BAD, C_END = "\033[32m", "\033[31m", "\033[0m"


def _reexec_in_venv() -> None:
    """venv 存在且当前解释器不是它 → 用 venv python 重启自身 (yaml 等依赖可用)。"""
    if VENV_PY.exists() and Path(sys.executable).resolve() != VENV_PY.resolve():
        # 兜底旧 venv 无 editable AQH 包: 把包所在目录 (bin/cli) 挂上 PYTHONPATH 再重入
        old = os.environ.get("PYTHONPATH", "")
        os.environ["PYTHONPATH"] = str(PKG_PARENT) + (os.pathsep + old if old else "")
        os.execv(str(VENV_PY), [str(VENV_PY), "-m", "AQH", *sys.argv[1:]])


def _settings() -> dict:
    import yaml  # venv 内

    merged: dict = {}
    for fname in ("settings.example.yaml", "settings.yaml"):
        p = ROOT / "config" / fname
        if p.exists():
            cfg = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            for k, v in cfg.items():
                if isinstance(v, dict) and isinstance(merged.get(k), dict):
                    merged[k] = {**merged[k], **v}
                else:
                    merged[k] = v
    return merged


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(ROOT), **kw)


def _ok(msg: str) -> None:
    print(f"  {C_OK}✓{C_END} {msg}")


def _bad(msg: str) -> None:
    print(f"  {C_BAD}✗{C_END} {msg}")
