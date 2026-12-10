"""matrix skill 独立路径与云上布局解析（零依赖 quant_core，支持任意目录分发）。"""

from __future__ import annotations

import getpass
import os
from pathlib import Path
from typing import Any

import yaml


def _discover_repo_root() -> Path:
    """自动发现所在项目根目录；若被独立分发到非 AQH 目录，则优雅退回当前工作目录。"""
    markers = ("config/lakebase_layout.yaml", "config/settings.yaml", "pyproject.toml")
    search_bases = [Path.cwd().resolve(), Path(__file__).resolve().parent]
    for base in search_bases:
        for candidate in (base, *base.parents):
            if any((candidate / marker).is_file() for marker in markers):
                return candidate
    return Path.cwd().resolve()


REPO_ROOT = _discover_repo_root()


def _render_user_placeholder(obj: Any, user: str) -> Any:
    if isinstance(obj, str):
        return obj.replace("<user>", user)
    if isinstance(obj, dict):
        return {k: _render_user_placeholder(v, user) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_render_user_placeholder(v, user) for v in obj]
    return obj


def resolve_user(user: str | None = None) -> str:
    """解析当前用户名（入参 > 环境变量 > settings.yaml > 系统登录名）。"""
    if user:
        return user
    env_user = os.environ.get("AQH__PROJECT__USER") or os.environ.get("AQH_USER")
    if env_user:
        return env_user
    settings_path = REPO_ROOT / "config" / "settings.yaml"
    if settings_path.is_file():
        try:
            cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
            proj_user = (cfg.get("project") or {}).get("user")
            if proj_user:
                return str(proj_user)
        except Exception:
            pass
    try:
        return getpass.getuser()
    except Exception:
        return "researcher"


def lakebase_layout(user: str | None = None) -> dict[str, Any]:
    """读取 ``config/lakebase_layout.yaml`` 并渲染 ``<user>`` 占位符（无配置文件时使用标准布局）。"""
    resolved_user = resolve_user(user)
    layout_path = REPO_ROOT / "config" / "lakebase_layout.yaml"
    if layout_path.is_file():
        raw = yaml.safe_load(layout_path.read_text(encoding="utf-8")) or {}
        return _render_user_placeholder(raw, resolved_user)
    return {
        "public": {
            "root": "/lakebase/public",
            "current": "/lakebase/public/current",
            "releases": "/lakebase/public/releases",
            "matrix": "/lakebase/public/matrix",
            "data": "/lakebase/public/data",
            "raw": "/lakebase/public/raw",
        },
        "private": {
            "root": f"/lakebase/{resolved_user}/private",
            "matrix": f"/lakebase/{resolved_user}/private/matrix",
            "pools": f"/lakebase/{resolved_user}/private/pools",
            "features": f"/lakebase/{resolved_user}/private/features",
        },
        "workspace": {
            "root": f"/lakebase/{resolved_user}/workspace/aqh",
        },
    }


def factor_result_root() -> Path:
    """解析因子 score 结果根目录（优先读 settings.yaml，缺省 `.data/factor/result`）。"""
    settings_path = REPO_ROOT / "config" / "settings.yaml"
    if settings_path.is_file():
        try:
            cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
            p = ((cfg.get("paths") or {}).get("factor") or {}).get("result")
            if p:
                path = Path(str(p))
                return path if path.is_absolute() else (REPO_ROOT / path)
        except Exception:
            pass
    return REPO_ROOT / ".data" / "factor" / "result"
