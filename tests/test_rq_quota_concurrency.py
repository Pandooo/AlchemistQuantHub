"""rq_quota 并发记账契约: fcntl 锁下沉后多进程 read-modify-write 无丢失 (隔离 QUOTA_DIR)。

4 进程 × 各 25 次并发 record_batch (模拟 pipeline QuotaManager 与 rq_fetcher
两套体系同时记账) → acct JSON batches 恰 100 行, total_bytes = 逐笔和,
全局 JSON 聚合一致, 无 JSONDecodeError; mark_api_exhausted 与 record 并发不丢标记;
单线程嵌套加锁不死锁。
"""

from __future__ import annotations

import json
import multiprocessing as mp
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "agent" / "skills" / "data" / "ricequant" / "scripts"


def _patched_rq_quota(quota_dir: Path):
    """导入 rq_quota 并把 QUOTA_DIR 重定向到隔离目录。"""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import rq_quota

    rq_quota.QUOTA_DIR = quota_dir
    rq_quota.QUOTA_LOCK_PATH = quota_dir / "quota.lock"
    # 隔离账号配置, 避免读取真实 settings
    rq_quota._license_keys = ["k0" * 8, "k1" * 8]
    return rq_quota


def _record_worker(quota_dir: str, n: int, bytes_each: int):
    rq = _patched_rq_quota(Path(quota_dir))
    for _ in range(n):
        rq.record_batch("get_price", "syn_dataset", 10, 100, bytes_each)


def _mark_worker(quota_dir: str):
    rq = _patched_rq_quota(Path(quota_dir))
    rq.mark_api_exhausted(1)


def test_concurrent_record_no_lost_update(tmp_path):
    quota_dir = tmp_path / ".quota"
    quota_dir.mkdir()
    n_procs, n_each, bytes_each = 4, 25, 1000

    ctx = mp.get_context("spawn")
    procs = [
        ctx.Process(target=_record_worker, args=(str(quota_dir), n_each, bytes_each))
        for _ in range(n_procs)
    ]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=120)
        assert p.exitcode == 0

    rq = _patched_rq_quota(quota_dir)
    acct = rq._load_acct_day(0)
    assert len(acct["batches"]) == n_procs * n_each, "并发 record 丢更新"
    assert acct["total_bytes"] == n_procs * n_each * bytes_each

    # 全局聚合 JSON 可解析且与账号日志一致
    global_log = json.loads((quota_dir / f"{rq._today_str()}.json").read_text("utf-8"))
    assert global_log["total_bytes"] == acct["total_bytes"]
    assert global_log["batch_count"] == n_procs * n_each


def test_mark_exhausted_concurrent_with_record(tmp_path):
    quota_dir = tmp_path / ".quota"
    quota_dir.mkdir()
    ctx = mp.get_context("spawn")
    recorders = [
        ctx.Process(target=_record_worker, args=(str(quota_dir), 15, 500)) for _ in range(2)
    ]
    marker = ctx.Process(target=_mark_worker, args=(str(quota_dir),))
    for p in recorders + [marker]:
        p.start()
    for p in recorders + [marker]:
        p.join(timeout=120)
        assert p.exitcode == 0

    rq = _patched_rq_quota(quota_dir)
    assert rq._load_acct_day(1).get("api_exhausted") is True, "并发下标记丢失"
    assert len(rq._load_acct_day(0)["batches"]) == 30
    assert rq.list_available_accounts() == [0]
    assert rq.find_available_account() == 0


def test_lock_reentrant_no_deadlock(tmp_path):
    rq = _patched_rq_quota(tmp_path / ".quota")
    (tmp_path / ".quota").mkdir(exist_ok=True)

    import threading

    done = threading.Event()

    def nested():
        with rq._quota_lock():
            with rq._quota_lock():  # 同线程嵌套
                rq.record_batch("get_price", "syn", 1, 1, 100)
        done.set()

    t = threading.Thread(target=nested, daemon=True)
    t.start()
    t.join(timeout=30)
    assert done.is_set(), "同线程嵌套加锁死锁"


def test_atomic_write_unique_tmp(tmp_path):
    """mkstemp 唯一 tmp 名: 目标文件写后无 .tmp 残留。"""
    rq = _patched_rq_quota(tmp_path / ".quota")
    (tmp_path / ".quota").mkdir(exist_ok=True)
    rq.record_batch("get_price", "syn", 1, 1, 100)
    residues = list((tmp_path / ".quota").glob("*.tmp"))
    assert residues == []
