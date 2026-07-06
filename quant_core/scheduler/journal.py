"""journal — 调度运行记账 (统一状态库三表: schedule_run / schedule_task / schedule_trigger)。

P12: 唯一状态入口是状态库; 重型日志 (子进程输出全文) 落 logs/runs/, 表内只存尾部摘要。
"""
from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import Column, Integer, Text, select

from quant_core.state_index.db import Base, ensure_db, get_session


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class ScheduleRun(Base):
    __tablename__ = "schedule_run"

    id = Column(Integer, primary_key=True, autoincrement=True)
    line = Column(Text, nullable=False)                # 调度线名 / "manual"
    mode = Column(Text, nullable=False, default="sweep")
    status = Column(Text, nullable=False, default="running")  # running/success/partial/failed
    started_at = Column(Text, nullable=False)
    finished_at = Column(Text)
    stats_json = Column(Text)                          # {"stale": N, "built": N, "quarantined": [...]}


class ScheduleTask(Base):
    __tablename__ = "schedule_task"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(Integer, nullable=False, index=True)
    wave = Column(Integer, nullable=False)             # 1=matrix 2=factor 3=backtest
    kind = Column(Text, nullable=False)                # matrix/factor/backtest
    name = Column(Text, nullable=False)
    status = Column(Text, nullable=False, default="pending")  # pending/running/success/failed
    attempts = Column(Integer, nullable=False, default=0)
    started_at = Column(Text)
    finished_at = Column(Text)
    detail = Column(Text)                              # 输出尾部摘要 (完整日志在 logs/runs/)


class ScheduleTrigger(Base):
    __tablename__ = "schedule_trigger"

    id = Column(Integer, primary_key=True, autoincrement=True)
    requested_by = Column(Text, nullable=False, default="cli")
    line = Column(Text)                                # 指定线; 空 = manual sweep
    payload_json = Column(Text)
    status = Column(Text, nullable=False, default="pending")  # pending/consumed
    created_at = Column(Text, nullable=False)
    consumed_at = Column(Text)


def ensure_tables() -> None:
    ensure_db()


# ---------------------------------------------------------------- run/task 记账
def create_run(line: str, mode: str) -> int:
    with get_session() as s:
        run = ScheduleRun(line=line, mode=mode, started_at=_now())
        s.add(run)
        s.commit()
        return int(run.id)


def finish_run(run_id: int, status: str, stats: dict | None = None) -> None:
    with get_session() as s:
        run = s.get(ScheduleRun, run_id)
        if run is None:
            return
        run.status = status
        run.finished_at = _now()
        if stats is not None:
            run.stats_json = json.dumps(stats, ensure_ascii=False)
        s.commit()


def add_task(run_id: int, wave: int, kind: str, name: str) -> int:
    with get_session() as s:
        task = ScheduleTask(run_id=run_id, wave=wave, kind=kind, name=name)
        s.add(task)
        s.commit()
        return int(task.id)


def task_started(task_id: int) -> None:
    with get_session() as s:
        t = s.get(ScheduleTask, task_id)
        if t is not None:
            t.status, t.started_at, t.attempts = "running", _now(), t.attempts + 1
            s.commit()


def task_finished(task_id: int, ok: bool, detail: str = "") -> None:
    with get_session() as s:
        t = s.get(ScheduleTask, task_id)
        if t is not None:
            t.status, t.finished_at, t.detail = ("success" if ok else "failed"), _now(), detail[-2000:]
            s.commit()


# ---------------------------------------------------------------- trigger 队列
def request_trigger(requested_by: str, line: str | None, payload: dict | None = None) -> int:
    ensure_tables()
    with get_session() as s:
        trg = ScheduleTrigger(
            requested_by=requested_by, line=line,
            payload_json=json.dumps(payload or {}, ensure_ascii=False), created_at=_now(),
        )
        s.add(trg)
        s.commit()
        return int(trg.id)


def pending_triggers() -> list[dict]:
    with get_session() as s:
        rows = s.execute(
            select(ScheduleTrigger).where(ScheduleTrigger.status == "pending").order_by(ScheduleTrigger.id)
        ).scalars().all()
        return [_trigger_dict(r) for r in rows]


def consume_trigger(trigger_id: int) -> None:
    with get_session() as s:
        trg = s.get(ScheduleTrigger, trigger_id)
        if trg is not None:
            trg.status, trg.consumed_at = "consumed", _now()
            s.commit()


# ---------------------------------------------------------------- web 查询面
def _trigger_dict(r: ScheduleTrigger) -> dict:
    return {
        "id": r.id, "requested_by": r.requested_by, "line": r.line,
        "status": r.status, "created_at": r.created_at, "consumed_at": r.consumed_at,
    }


def run_dict(r: ScheduleRun) -> dict:
    return {
        "id": r.id, "line": r.line, "mode": r.mode, "status": r.status,
        "started_at": r.started_at, "finished_at": r.finished_at,
        "stats": json.loads(r.stats_json) if r.stats_json else {},
    }


def task_dict(t: ScheduleTask) -> dict:
    return {
        "id": t.id, "run_id": t.run_id, "wave": t.wave, "kind": t.kind, "name": t.name,
        "status": t.status, "attempts": t.attempts,
        "started_at": t.started_at, "finished_at": t.finished_at, "detail": t.detail,
    }


def list_runs(limit: int = 50) -> list[dict]:
    ensure_tables()
    with get_session() as s:
        rows = s.execute(select(ScheduleRun).order_by(ScheduleRun.id.desc()).limit(limit)).scalars().all()
        return [run_dict(r) for r in rows]


def get_run(run_id: int) -> dict | None:
    ensure_tables()
    with get_session() as s:
        run = s.get(ScheduleRun, run_id)
        if run is None:
            return None
        tasks = s.execute(
            select(ScheduleTask).where(ScheduleTask.run_id == run_id).order_by(ScheduleTask.id)
        ).scalars().all()
        out = run_dict(run)
        out["tasks"] = [task_dict(t) for t in tasks]
        return out


def last_run_of_line(line: str) -> dict | None:
    ensure_tables()
    with get_session() as s:
        row = s.execute(
            select(ScheduleRun).where(ScheduleRun.line == line).order_by(ScheduleRun.id.desc()).limit(1)
        ).scalars().first()
        return run_dict(row) if row else None
