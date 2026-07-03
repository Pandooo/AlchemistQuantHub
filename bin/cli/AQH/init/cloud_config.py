"""cloud_config — 云端引导配置获取 + 三重门校验 (sha256 sidecar / schema_version / min_cli_version)。

云盘布局 (示例见 config/examples/cloud/):
    <cloud_root>/aqh/bootstrap/init_config.yaml (+.sha256)
    <cloud_root>/aqh/config/project_config.yaml (+.sha256)

模块级仅标准库 — yaml 只在函数体内 import (venv 步之后才会执行到)。
校验失败 / 半写 / 版本门不过 → InitError 报错停 (状态已落盘, 可续跑)。
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from AQH.init.context import InitError

INIT_CONFIG_RELPATH = Path("aqh") / "bootstrap" / "init_config.yaml"
DEFAULT_PROJECT_CONFIG_RELPATH = "config/project_config.yaml"


def validate_cloud_root(cloud_root: str) -> None:
    """cloud_root 形态门: oss:// 前缀 v2 再支持, 当前仅本地/SMB 挂载路径。"""
    if str(cloud_root).strip().startswith("oss://"):
        raise InitError("cloud_root 暂不支持 oss:// 前缀 (v2 计划支持) — 当前请用本地/SMB 挂载路径")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_sidecar(path: Path) -> str:
    """读同名 .sha256 sidecar; 内容为 hex digest (允许 'digest  filename' 两段式)。"""
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.exists():
        raise InitError(f"缺少 sha256 sidecar: {sidecar} (管理员侧: shasum -a 256 生成)")
    text = sidecar.read_text(encoding="utf-8").strip()
    if not text:
        raise InitError(f"sha256 sidecar 为空: {sidecar}")
    digest = text.split()[0].lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise InitError(f"sidecar 内容不是合法 sha256 hex: {sidecar}")
    return digest


def load_verified_yaml(path: Path) -> "tuple[dict, str]":
    """读云端 yaml 并过 sha256 门; 返回 (data, digest)。"""
    path = Path(path)
    if not path.exists():
        raise InitError(f"云端配置不存在: {path} (cloud_root 是否正确 / 云盘是否已挂载?)")
    raw = path.read_bytes()
    digest = sha256_bytes(raw)
    expected = _read_sidecar(path)
    if digest != expected:
        raise InitError(
            f"sha256 校验失败 (半写或被篡改?): {path}\n"
            f"    实际 {digest}\n    期望 {expected}"
        )
    import yaml  # venv 内 (cloud 步在 venv 步之后)

    try:
        data = yaml.safe_load(raw.decode("utf-8")) or {}
    except yaml.YAMLError as exc:
        raise InitError(f"云端配置 YAML 解析失败: {path} ({exc})") from exc
    if not isinstance(data, dict):
        raise InitError(f"云端配置顶层必须是 mapping: {path}")
    return data, digest


def _ver_tuple(s: str) -> tuple:
    """宽松版本解析: 取前三段数字 (2.1.0 → (2,1,0)); 无数字 → (0,)。"""
    parts = re.findall(r"\d+", str(s))[:3]
    if not parts:
        return (0,)
    return tuple(int(x) for x in parts)


def fetch_init_config(cloud_root: Path, cli_version: str) -> "tuple[dict, str]":
    """三重门: sha256 sidecar → schema_version==1 → min_cli_version <= CLI 版本。"""
    path = Path(cloud_root) / INIT_CONFIG_RELPATH
    data, digest = load_verified_yaml(path)
    sv = data.get("schema_version")
    try:
        sv_int = int(sv)
    except (TypeError, ValueError):
        sv_int = -1
    if sv_int != 1:
        raise InitError(f"init_config schema_version={sv!r} 不支持 (期望 1) — 升级 aqh CLI 或联系管理员")
    minv = str(data.get("min_cli_version") or "0")
    if _ver_tuple(minv) > _ver_tuple(cli_version):
        raise InitError(f"CLI 版本过低: init_config 要求 >= {minv}, 当前 {cli_version} — 先跑 `aqh upgrade`")
    return data, digest


def fetch_project_config(cloud_root: Path, relpath: str = DEFAULT_PROJECT_CONFIG_RELPATH) -> "tuple[dict, str]":
    """项目级配置 (settings_overlay + secrets_overlay); sha256 + schema_version 门。"""
    path = Path(cloud_root) / "aqh" / relpath
    data, digest = load_verified_yaml(path)
    sv = data.get("schema_version")
    try:
        sv_int = int(sv)
    except (TypeError, ValueError):
        sv_int = -1
    if sv_int != 1:
        raise InitError(f"project_config schema_version={sv!r} 不支持 (期望 1)")
    return data, digest
