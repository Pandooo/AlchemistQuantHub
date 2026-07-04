"""mounts — init_config.mounts 声明式挂载 (幂等 symlink + 占位符展开 + dst 白名单)。

硬约束: dst 必须是 `.data/` 下一级子目录 (拒绝 .data 本体 / 更深层 / 任意其他路径);
本版不删任何数据 — 非空实体目录一律警告跳过 (--force-mounts 未来支持)。
仅标准库。
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from AQH.init import ui
from AQH.init.context import InitError

_PLACEHOLDER = re.compile(r"\{([A-Za-z0-9_.]+)\}")


def expand_placeholders(text: str, values: dict) -> str:
    """展开 `{data_pool.remote}` 型占位符; 缺值 → InitError。"""

    def _sub(m: "re.Match") -> str:
        key = m.group(1)
        val = str(values.get(key, "")).strip()
        if not val:
            raise InitError(f"mounts 占位符无法展开: {{{key}}} (缺 {key}, 检查数据池配置)")
        return val

    return _PLACEHOLDER.sub(_sub, str(text))


def validate_dst(dst: str) -> Path:
    """dst 白名单: 必须形如 `.data/<sub>` (相对路径, 恰一级)。返回相对 Path。"""
    p = Path(str(dst))
    if p.is_absolute() or ".." in p.parts:
        raise InitError(f"mounts.dst 非法 (不允许绝对路径 / ..): {dst}")
    if len(p.parts) != 2 or p.parts[0] != ".data":
        raise InitError(f"mounts.dst 必须是 .data/ 下一级子目录 (如 .data/raw), 拒绝: {dst}")
    return p


def _resolve(root: Path, mount: dict, values: dict) -> "tuple[Path, Path, bool]":
    """单条 mount 声明 → (src 绝对, dst 绝对, optional)。含 mode/dst 校验。"""
    mode = str(mount.get("mode") or "symlink")
    if mode != "symlink":
        raise InitError(f"mounts.mode 仅支持 symlink, 拒绝: {mode}")
    src = Path(expand_placeholders(mount.get("src") or "", values)).expanduser()
    rel = validate_dst(mount.get("dst") or "")
    return src, Path(root) / rel, bool(mount.get("optional"))


def apply_mounts(root: Path, mounts_cfg: list, values: dict) -> list:
    """逐条幂等挂载; 返回警告清单 (记入 summary)。非法声明 → InitError。"""
    warnings: list = []

    def _warn(msg: str) -> None:
        ui.warn(msg)
        warnings.append(msg)

    for mount in mounts_cfg or []:
        src, dst, optional = _resolve(root, mount, values)
        rel = dst.relative_to(root)
        if dst.is_symlink():
            current = Path(os.readlink(str(dst)))
            if current == src:
                ui.ok(f"{rel} → {src} (已挂载)")
            else:
                _warn(f"{rel} 已是 symlink 但指向 {current} ≠ {src} — 跳过 (请手动处理)")
            continue
        if dst.exists():
            if dst.is_dir() and not any(dst.iterdir()):
                dst.rmdir()  # 空实体目录 → 替换为 symlink (未删除任何数据)
            else:
                _warn(f"{rel} 是非空实体目录 — 跳过不动 (本版不删任何数据; --force-mounts 未来支持)")
                continue
        if not src.exists():
            if optional:
                _warn(f"可选挂载源不存在, 跳过: {src}")
                continue
            _warn(f"挂载源不存在: {src} — 仍创建 symlink (数据池挂载后自动生效)")
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(str(src), str(dst))
        ui.ok(f"{rel} → {src}")
    return warnings


def check_mounts(root: Path, mounts_cfg: list, values: dict) -> bool:
    """check 门: 每条 dst 已是指向 src 的 symlink (可选源缺失且未挂载视为满足); 声明为空 → True。"""
    if not mounts_cfg:
        return True
    try:
        for mount in mounts_cfg:
            src, dst, optional = _resolve(root, mount, values)
            if dst.is_symlink() and Path(os.readlink(str(dst))) == src:
                continue
            if optional and not src.exists() and not dst.exists():
                continue
            return False
    except InitError:
        return False
    return True
