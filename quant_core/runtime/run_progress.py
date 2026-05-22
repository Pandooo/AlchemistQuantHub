"""RunProgress — 长跑任务进度追踪.

Web 端 Run 按钮触发的后台 (claude session / pipeline) 通过 checkpoint() 上报进度;
前端轮询 get_progress() 显示进度条与最新事件.

存储:
    logs/runs/<run_id>.json   — append-only 事件流 + 状态字段

★ 落 logs/ 而不是 .data/: 这是运行态日志, **不持久化**, 不入 git (logs/ 整目录 gitignore),
不走 OSS 同步. 任何代码不应假定历史 run 一直存在.

run_id 由 start_run() 返回 (md5(label + isoformat + nonce)[:16]); caller 把
该 id 传给 data/pipeline 各阶段的 checkpoint() 调用, 也传给前端用于轮询.

设计选择:
- 落盘 JSON 是为了让前端和后台跨进程共享 (不上 Redis 减少依赖)
- 写入 atomic: 整文件 read → mutate → write_tmp → os.replace
- 不引入锁: 单 run 通常单线程; 并发写偶发覆盖也可接受 (这是进度展示, 非事务)
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNS_DIR = REPO_ROOT / "logs" / "runs"


def _ensure_dir() -> None:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)


def _run_path(run_id: str) -> Path:
    return RUNS_DIR / f"{run_id}.json"


def _atomic_write(path: Path, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_state(run_id: str) -> dict | None:
    p = _run_path(run_id)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _make_run_id(label: str) -> str:
    seed = f"{label}|{datetime.now().isoformat(timespec='microseconds')}|{os.getpid()}"
    return hashlib.md5(seed.encode("utf-8")).hexdigest()[:16]


@dataclass
class RunEvent:
    ts: str
    step_key: str
    message: str
    payload: dict = field(default_factory=dict)
    progress: int = 0  # 累计步数 (caller 维护)


def start_run(
    label: str,
    *,
    expected_steps: int,
    context: dict | None = None,
) -> str:
    """注册一个新 run.

    Args:
        label: 人类可读标签 (eg. "factor:NP_TTM_YOY:run")
        expected_steps: 预期断点总数 (用于计算进度百分比)
        context: 任意附加上下文 (factor_code / session_id / worktree 等)

    Returns:
        run_id (16 hex)
    """
    _ensure_dir()
    run_id = _make_run_id(label)
    state = {
        "run_id": run_id,
        "label": label,
        "status": "running",   # running | done | failed
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "expected_steps": int(expected_steps),
        "steps_done": 0,
        "last_message": "",
        "context": context or {},
        "events": [],
    }
    _atomic_write(_run_path(run_id), state)
    return run_id


def checkpoint(
    run_id: str,
    step_key: str,
    *,
    message: str = "",
    payload: dict | None = None,
    increment: int = 1,
) -> None:
    """在关键节点上报一个进度事件.

    多次相同 step_key 会都追加进 events; steps_done 累加 increment.
    """
    state = _read_state(run_id)
    if state is None:
        # run 不存在, 静默 — 避免污染主流程
        return
    if state.get("status") != "running":
        return
    ev = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "step_key": step_key,
        "message": message,
        "payload": payload or {},
    }
    state["events"].append(ev)
    state["steps_done"] = int(state.get("steps_done", 0)) + int(increment)
    state["last_message"] = message or step_key
    _atomic_write(_run_path(run_id), state)


def complete_run(
    run_id: str,
    *,
    status: str = "done",
    message: str = "",
    payload: dict | None = None,
) -> None:
    """标记 run 终态. status ∈ {done, failed, cancelled}."""
    state = _read_state(run_id)
    if state is None:
        return
    state["status"] = status
    state["finished_at"] = datetime.now().isoformat(timespec="seconds")
    if message:
        state["last_message"] = message
    if payload:
        state.setdefault("result", {}).update(payload)
    _atomic_write(_run_path(run_id), state)


def get_progress(run_id: str) -> dict | None:
    """读取 run 状态. None 表示 run_id 不存在."""
    return _read_state(run_id)


def list_runs(limit: int = 50) -> list[dict]:
    """列出最近的 run (按 mtime 倒序). 仅供调试/Web 端展示."""
    _ensure_dir()
    files = sorted(RUNS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    out: list[dict] = []
    for fp in files[:limit]:
        try:
            s = json.loads(fp.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        out.append({
            "run_id": s.get("run_id", fp.stem),
            "label": s.get("label", ""),
            "status": s.get("status", "unknown"),
            "steps_done": s.get("steps_done", 0),
            "expected_steps": s.get("expected_steps", 0),
            "started_at": s.get("started_at", ""),
            "finished_at": s.get("finished_at", ""),
        })
    return out
