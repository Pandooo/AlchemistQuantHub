"""strategy construct run_checkpoints 的轮次归属测试.

场景: 预计算面板 + strategy.py 查表两段架构下, exploration 脚本先把面板写入
rounds/r1/results/panel/, run_checkpoints 必须能用 --round r1 复用该轮写
CONSTRUCT_LOG.md, 而不是 next_round_dir 开到 r2 造成产物割裂.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "agent" / "skills" / "strategy" / "construct" / "scripts" / "run_checkpoints.py"


@pytest.fixture(scope="module")
def mod():
    spec = importlib.util.spec_from_file_location("strategy_construct_run_checkpoints", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _cp(label: str) -> dict:
    return {
        "label": label, "status": "PASS", "elapsed": 0.1,
        "portfolio_rows": 5, "trades": 2, "nav_end": 1.01,
        "total_returns": 0.01, "error": None,
    }


def _make_strategy_dir(tmp_path: Path) -> Path:
    sdir = tmp_path / "strategy" / "tester" / "rotation" / "demo"
    (sdir / "exploration").mkdir(parents=True)
    (sdir / "SPEC.md").write_text("# SPEC\n", encoding="utf-8")
    (sdir / "exploration" / "strategy.py").write_text("# stub\n", encoding="utf-8")
    return sdir


def test_write_log_reuses_explicit_round(mod, tmp_path):
    """--round 指定时复用该轮写 CONSTRUCT_LOG, 不新开轮, latest 指回该轮."""
    sdir = _make_strategy_dir(tmp_path)
    r1 = sdir / "rounds" / "r1"
    (r1 / "results" / "panel").mkdir(parents=True)
    (r1 / "results" / "panel" / "panel.parquet").write_bytes(b"stub")

    log_path = mod.write_log(
        sdir, _cp("CP1"), _cp("CP2"), _cp("CP3"),
        passed=True, issues=[], strategy_code="DEMO", round_dir=r1,
    )

    assert log_path == r1 / "CONSTRUCT_LOG.md"
    assert log_path.exists()
    assert not (sdir / "rounds" / "r2").exists()
    latest = sdir / "rounds" / "latest"
    assert latest.is_symlink() and latest.resolve() == r1.resolve()
    meta = json.loads((r1 / "_metadata.json").read_text(encoding="utf-8"))
    assert meta["round"] == 1
    assert meta["phases"]["construct"] == "done"


def test_write_log_default_opens_new_round(mod, tmp_path):
    """缺省保持 next_round_dir 现行为: 已有 r1 时开 r2."""
    sdir = _make_strategy_dir(tmp_path)
    (sdir / "rounds" / "r1").mkdir(parents=True)

    log_path = mod.write_log(
        sdir, _cp("CP1"), _cp("CP2"), _cp("CP3"),
        passed=True, issues=[], strategy_code="DEMO",
    )

    r2 = sdir / "rounds" / "r2"
    assert log_path == r2 / "CONSTRUCT_LOG.md"
    assert log_path.exists()
    latest = sdir / "rounds" / "latest"
    assert latest.is_symlink() and latest.resolve() == r2.resolve()


def test_main_rejects_missing_round(mod, tmp_path, monkeypatch):
    """--round 指向不存在的轮次时, 跑 CP 之前就报错退出."""
    sdir = _make_strategy_dir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["run_checkpoints.py", str(sdir), "--round", "r9"])
    assert mod.main() == 1


def test_main_rejects_bad_round_format(mod, tmp_path, monkeypatch):
    """--round 非 r{N} 格式直接拒绝."""
    sdir = _make_strategy_dir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["run_checkpoints.py", str(sdir), "--round", "latest"])
    assert mod.main() == 1
