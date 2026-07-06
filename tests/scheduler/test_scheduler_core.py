"""quant_core.scheduler 核心单测 — config 加载 / planner 组批 / journal 记账 (隔离 sqlite)。"""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine

from quant_core.scheduler.config import Line, load_config
from quant_core.scheduler.planner import build_plan


@pytest.fixture()
def isolated_state_db(tmp_path, monkeypatch):
    """把统一状态库 engine 换成临时 sqlite, 避免测试写真实库。"""
    from quant_core.state_index import db as state_db

    engine = create_engine(f"sqlite:///{tmp_path / 'state.sqlite'}")
    monkeypatch.setattr(state_db, "_engine", engine)
    monkeypatch.setattr(state_db, "_session_factory", None)
    yield engine


def test_load_config_example():
    cfg = load_config()
    assert cfg.patience_minutes == 20
    names = [ln.name for ln in cfg.lines]
    assert "t1-sweep" in names and "cn-eq-postmarket" in names
    sweep = cfg.line("t1-sweep")
    assert sweep.at == "08:00" and sweep.backtest is True
    window = cfg.line("cn-eq-postmarket")
    assert window.window_tuple() == ("16:00", "18:30") and window.backtest is False


def test_build_plan_sweep(monkeypatch):
    from quant_core.scheduler import planner

    monkeypatch.setattr(planner.dag, "stale_matrices", lambda names=None: ["m_a", "m_b"])
    line = Line(name="x", window="16:00-18:30", factor=True, backtest=False)
    plan = build_plan(line)
    assert plan.matrix_tasks == ["m_a", "m_b"]
    assert plan.factor_stage is True and plan.backtest_stage is False
    assert plan.line == "x" and plan.mode == "sweep"


def test_journal_roundtrip(isolated_state_db):
    from quant_core.scheduler import journal

    journal.ensure_tables()
    run_id = journal.create_run("t1-sweep", "sweep")
    task_id = journal.add_task(run_id, 1, "matrix", "m_a")
    journal.task_started(task_id)
    journal.task_finished(task_id, True, "ok tail")
    journal.finish_run(run_id, "success", {"wave1": {"total": 1, "failed": 0}})

    runs = journal.list_runs()
    assert runs[0]["status"] == "success" and runs[0]["line"] == "t1-sweep"
    detail = journal.get_run(run_id)
    assert detail["tasks"][0]["status"] == "success"
    assert detail["stats"]["wave1"]["total"] == 1

    tid = journal.request_trigger("test", None)
    pending = journal.pending_triggers()
    assert [t["id"] for t in pending] == [tid]
    journal.consume_trigger(tid)
    assert journal.pending_triggers() == []
