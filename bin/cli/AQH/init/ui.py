"""ui — init 交互原语 (纯 input(); -y 非交互取默认值, 必填缺失报错退出)。仅标准库。"""
from __future__ import annotations

from AQH.init.context import InitError

C_BOLD, C_DIM = "\033[1m", "\033[2m"
C_OK, C_WARN, C_BAD, C_END = "\033[32m", "\033[33m", "\033[31m", "\033[0m"


def banner(version: str, root) -> None:
    print(f"{C_BOLD}AQH init v{version}{C_END} — 研究环境一键引导 (幂等可重跑 / 断点续跑)")
    print(f"{C_DIM}工作区: {root}{C_END}")


def step_header(idx: int, total: int, name: str, title: str) -> None:
    print(f"\n{C_BOLD}[{idx}/{total}] {name}{C_END} — {title}")


def ok(msg: str) -> None:
    print(f"  {C_OK}✓{C_END} {msg}")


def warn(msg: str) -> None:
    print(f"  {C_WARN}⚠{C_END} {msg}")


def bad(msg: str) -> None:
    print(f"  {C_BAD}✗{C_END} {msg}")


def skip(reason: str) -> None:
    print(f"  → 跳过: {reason}")


def done_mark() -> None:
    print(f"  {C_OK}✓{C_END} 已完成 (跳过)")


def ask(prompt: str, default: str = "", *, yes: bool = False, required: bool = False, name: str = "") -> str:
    """交互问答; -y 模式取默认值, 必填缺失 → InitError 报错退出。"""
    if yes:
        if default:
            return default
        if required:
            raise InitError(f"非交互模式缺少必填项: {name or prompt} (用 CLI flag 或 --answers 文件提供)")
        return ""
    suffix = f" [{default}]" if default else ""
    val = input(f"  {prompt}{suffix}: ").strip() or default
    if required and not val:
        raise InitError(f"必填项为空: {name or prompt}")
    return val


def confirm(prompt: str, default: bool = False, *, yes: bool = False) -> bool:
    if yes:
        return default
    hint = "Y/n" if default else "y/N"
    val = input(f"  {prompt} [{hint}]: ").strip().lower()
    if not val:
        return default
    return val in ("y", "yes")
