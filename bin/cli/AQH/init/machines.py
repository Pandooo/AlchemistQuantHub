"""machines — init_config.machines → config/auto_compute.yaml 渲染 + ssh 探测 (best-effort)。

machines 结构与 config/auto_compute.yaml 一致, 原样落盘 (不做语义改写)。
模块级仅标准库 — yaml 只在函数体内 import。
"""
from __future__ import annotations

import subprocess

from AQH.init import ui

AUTO_COMPUTE_HEADER = (
    "# 本文件由 `python -m AQH init` 生成 (init_config.machines 原样落盘)\n"
    "# 手工修改后 init 不会覆盖 (--force 才重渲染)\n"
)


def render_auto_compute(machines: dict) -> str:
    import yaml  # venv 内 (machines 步在 venv 步之后)

    return AUTO_COMPUTE_HEADER + yaml.safe_dump(
        machines or {}, allow_unicode=True, sort_keys=False, default_flow_style=False
    )


def iter_ssh_targets(machines: dict, prefix: str = ""):
    """深度遍历 machines 树, 产出 (定位名, ssh dict); 兼容 featurize/aliyuncs 等嵌套结构。"""
    if not isinstance(machines, dict):
        return
    for key, val in machines.items():
        path = f"{prefix}.{key}".lstrip(".")
        if key == "ssh" and isinstance(val, dict) and val.get("host"):
            yield prefix or "?", val
        elif isinstance(val, dict):
            yield from iter_ssh_targets(val, path)


def probe_ssh(machines: dict, timeout: int = 5) -> list:
    """逐机 `ssh -o ConnectTimeout=5` 探测 (best-effort, 失败仅警告)。返回警告清单。"""
    warnings: list = []
    targets = list(iter_ssh_targets(machines))
    if not targets:
        print("  → machines 中无可探测的 ssh 端点")
        return warnings
    for name, ssh in targets:
        host = str(ssh.get("host") or "").strip()
        port = str(ssh.get("port") or 22)
        user = str(ssh.get("user") or "").strip()
        target = f"{user}@{host}" if user else host
        cmd = [
            "ssh", "-o", f"ConnectTimeout={timeout}", "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=accept-new", "-p", port, target, "true",
        ]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 10)
            if r.returncode == 0:
                ui.ok(f"ssh 可达: {name} ({target}:{port})")
            else:
                msg = f"ssh 探测失败: {name} ({target}:{port}) — {(r.stderr or '').strip()[:80]}"
                ui.warn(msg)
                warnings.append(msg)
        except (subprocess.TimeoutExpired, OSError) as exc:
            msg = f"ssh 探测异常: {name} ({target}:{port}) — {str(exc)[:80]}"
            ui.warn(msg)
            warnings.append(msg)
    return warnings
