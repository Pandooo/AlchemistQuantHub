#!/usr/bin/env python3
"""米筐多账号多进程并发基建 — 账号槽位分配 / worker 绑定 / 重绑。

背景 (2026-07-07 实测): 多进程取数时所有 worker 都 `rqdatac.init` 到同一账号
(acct0), 单账号并发连接数堆叠触发服务端 "connection number exceeds"。
本模块提供 per-worker 账号绑定:

    父进程:  slots = build_account_slots(n_workers)      # round-robin
             queue 预填 slots → ProcessPoolExecutor(initializer=pool_initializer)
    worker:  pool_initializer 领取 account_idx → 写 env PINNED_ACCOUNT
             get_worker_quota() 池级连接单例 (整池生命周期复用, 禁 per-task 重连)
    耗尽:    rebind_account(ordinal) 在可用账号集内确定性打散重绑;
             返回 None = 全部耗尽 → worker 对后续任务一律返 quota_stopped

env 穿透: `AQH__RICEQUANT__PINNED_ACCOUNT` — worker 内任何嵌套代码路径
(如 pipeline_pit 分支新建的 QuotaManager) 无需逐层传参即自动继承绑定。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

PINNED_ACCOUNT_ENV = "AQH__RICEQUANT__PINNED_ACCOUNT"

_PINNED_ACCOUNT: int | None = None
_WORKER_ORDINAL: int | None = None
_WORKER_QUOTA = None  # 池级 QuotaManager 单例


def resolve_parallel_config() -> dict:
    """读 settings `data_sources.ricequant.parallel` 段, 返回有效并发配置。

    settings 缺省时: workers_per_account=2, max_workers=0 (=账号数×per)。
    """
    from rq_quota import PROJECT_ROOT, get_account_count

    workers_per_account = 2
    max_workers = 0
    try:
        sys.path.insert(0, str(PROJECT_ROOT / "data" / "pipeline" / "base"))
        from config import get_config

        cfg = get_config()
        v = cfg.get("data_sources", "ricequant", "parallel", "workers_per_account", default=None)
        if v is not None:
            workers_per_account = int(v)
        v = cfg.get("data_sources", "ricequant", "parallel", "max_workers", default=None)
        if v is not None:
            max_workers = int(v)
    except Exception:
        pass

    n_accounts = get_account_count() or 1
    natural = n_accounts * workers_per_account
    effective = min(max_workers, natural) if max_workers > 0 else natural
    return {
        "n_accounts": n_accounts,
        "workers_per_account": workers_per_account,
        "max_workers": max(1, effective),
    }


def build_account_slots(n_workers: int) -> list[int]:
    """round-robin 账号槽位: worker i → acct (i % n_accounts)。

    配额不均 (acct0 20G vs 其余 1G) 本期不做加权 — 小账号耗尽后 worker
    经 rebind_account 自然回流到剩余账号 (通常是 acct0)。
    """
    from rq_quota import get_account_count

    n_accounts = get_account_count() or 1
    return [i % n_accounts for i in range(n_workers)]


def pool_initializer(slot_queue) -> None:
    """ProcessPoolExecutor initializer: 领取槽位并绑定账号 (env 穿透)。

    slot_queue: multiprocessing.Manager().Queue, 父进程预填
    (ordinal, account_idx) 元组。
    """
    global _PINNED_ACCOUNT, _WORKER_ORDINAL
    ordinal, account_idx = slot_queue.get()
    _WORKER_ORDINAL = int(ordinal)
    _PINNED_ACCOUNT = int(account_idx)
    os.environ[PINNED_ACCOUNT_ENV] = str(account_idx)


def pinned_account() -> int | None:
    """当前进程绑定的账号 idx (initializer 或 env 注入)。"""
    if _PINNED_ACCOUNT is not None:
        return _PINNED_ACCOUNT
    raw = os.environ.get(PINNED_ACCOUNT_ENV, "")
    return int(raw) if raw.isdigit() else None


def worker_ordinal() -> int:
    if _WORKER_ORDINAL is not None:
        return _WORKER_ORDINAL
    return pinned_account() or 0


def get_worker_quota():
    """池级 QuotaManager 连接单例 — 每 worker 进程 init 一次整池复用。

    消除 per-task 新建 QuotaManager 重连的连接 churn (连接数超限的另一诱因)。
    """
    global _WORKER_QUOTA
    if _WORKER_QUOTA is None:
        from data.pipeline.sources.ricequant.quota import QuotaManager

        _WORKER_QUOTA = QuotaManager(account_idx=pinned_account())
    return _WORKER_QUOTA


def rebind_account(ordinal: int | None = None) -> int | None:
    """账号耗尽后重绑: 在未耗尽账号集内按 ordinal 确定性打散。

    返回新 account_idx; None = 全部耗尽 (worker 应对后续任务返 quota_stopped)。
    成功重绑同时刷新 env 与模块态, 嵌套代码路径自动跟随。
    """
    global _PINNED_ACCOUNT
    from rq_quota import list_available_accounts

    available = list_available_accounts()
    if not available:
        return None
    idx = available[(ordinal if ordinal is not None else worker_ordinal()) % len(available)]
    _PINNED_ACCOUNT = idx
    os.environ[PINNED_ACCOUNT_ENV] = str(idx)
    return idx
