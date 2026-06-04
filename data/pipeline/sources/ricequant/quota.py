"""米筐多账号配额管理器 — 封装 rq_quota.py。"""

from __future__ import annotations

import logging
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)
_record_lock = threading.Lock()

_SKILL_SCRIPTS = Path(__file__).resolve().parents[4] / "agent" / "skills" / "data" / "ricequant" / "scripts"
_COMMON = Path(__file__).resolve().parents[4] / "common"
_QUOTA_LOCK = Path(__file__).resolve().parents[4] / ".data" / "raw" / "ricequant" / ".quota" / "quota.lock"


def _ensure_paths():
    for p in (_SKILL_SCRIPTS, _COMMON):
        s = str(p)
        if s not in sys.path:
            sys.path.insert(0, s)


def _load_rq_extensions():
    """注册 rqdatac 可选扩展命名空间。"""
    try:
        import rqdatac_fund  # noqa: F401
    except ImportError:
        logger.debug("rqdatac_fund 未安装，跳过 fund 扩展注册")


@contextmanager
def _quota_file_lock():
    """跨进程保护 rq_quota JSON 读改写。"""
    import fcntl

    _QUOTA_LOCK.parent.mkdir(parents=True, exist_ok=True)
    with _QUOTA_LOCK.open("a+") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


class QuotaManager:
    """多账号 RiceQuant 配额管理。

    封装 rq_quota.py 提供:
    - rq 属性: 延迟初始化 rqdatac 连接
    - check_and_switch(): 检查配额 + 自动切换账号
    - record(): 记录批次消耗
    - should_stop(): 全部账号是否耗尽
    """

    def __init__(self):
        self._rq = None
        self._net_fail_count = 0
        self._NET_FAIL_LIMIT = 5
        _ensure_paths()

    @property
    def rq(self):
        if self._rq is None:
            self._rq = self._init_rq()
        return self._rq

    def _init_rq(self):
        import rqdatac
        from rq_quota import load_license_keys, find_available_account, set_active_account_idx

        _load_rq_extensions()

        keys = load_license_keys()
        if not keys:
            rqdatac.init()
            return rqdatac

        avail = find_available_account()
        if avail is None:
            avail = 0
        set_active_account_idx(avail)
        rqdatac.init("license", keys[avail])
        return rqdatac

    def reinit(self):
        """强制重新初始化连接 (账号切换后调用)。"""
        import rqdatac
        from rq_quota import load_license_keys, get_active_account_idx

        _load_rq_extensions()

        keys = load_license_keys()
        idx = get_active_account_idx()
        if keys and idx < len(keys):
            rqdatac.init("license", keys[idx])
        else:
            rqdatac.init()
        self._rq = rqdatac

    def check_and_switch(self) -> tuple[str, int]:
        """检查配额级别，STOP 时自动切换账号。返回 (level, remaining_bytes)。"""
        from rq_quota import check_level, get_total_remaining_all, try_switch_account

        level = check_level()
        if level == "STOP":
            if try_switch_account():
                self.reinit()
                level = check_level()
        remaining = get_total_remaining_all()
        return level, remaining

    def record(self, api: str, dataset: str, count: int, rows: int, df_bytes: int) -> str:
        """记录一次取数批次的配额消耗。返回当前级别。"""
        from rq_quota import record_batch

        wire_bytes = max(df_bytes // 3, 1024)
        with _record_lock:
            with _quota_file_lock():
                return record_batch(api, dataset, count, rows, wire_bytes)

    def should_stop(self) -> bool:
        """所有账号配额是否已耗尽。"""
        level, _ = self.check_and_switch()
        return level == "STOP"

    def handle_api_quota_error(self) -> bool:
        """API 端返回 Quota exceeded 时: 强制标记 STOP + 尝试切换。返回是否成功继续。"""
        from rq_quota import (
            _load_acct_day, _save_acct_day, get_active_account_idx,
            STOP_THRESHOLD, get_daily_limit_bytes, try_switch_account,
        )

        with _quota_file_lock():
            acct = _load_acct_day()
            limit = get_daily_limit_bytes(acct.get("account_idx", get_active_account_idx()))
            acct["total_bytes"] = int(limit * STOP_THRESHOLD) + 1
            acct["usage_pct"] = STOP_THRESHOLD + 0.01
            _save_acct_day(acct)
        logger.info("API Quota exceeded → acct%d 强制标记 STOP", get_active_account_idx())

        if try_switch_account():
            self.reinit()
            logger.info("切换成功，继续拉取")
            return True
        logger.warning("所有账号已耗尽")
        return False

    def check_network_error(self, e: Exception) -> bool:
        """检测网络错误，累计超限则抛 SystemExit。返回是否为网络错误。"""
        s = str(e).lower()
        is_net = any(k in s for k in (
            "nodename nor servname", "name resolution", "connection refused",
            "network is unreachable", "timed out", "errno 8", "errno 61",
        ))
        if is_net:
            self._net_fail_count += 1
            if self._net_fail_count >= self._NET_FAIL_LIMIT:
                logger.error("网络连续失败 %d 次，停止拉取", self._net_fail_count)
                raise SystemExit(1)
            return True
        self._net_fail_count = 0
        return False

    def is_quota_error(self, e: Exception) -> bool:
        s = str(e).lower()
        return "quota" in s or "exceeded" in s

    def get_all_codes(self, asset_type: str = "CS") -> list[str]:
        """获取全部合约代码，自动处理配额错误。"""
        for _ in range(5):
            try:
                df = self.rq.all_instruments(type=asset_type)
                if df is None or df.empty:
                    return []
                return df["order_book_id"].tolist()
            except Exception as e:
                if self.is_quota_error(e):
                    if not self.handle_api_quota_error():
                        return []
                    self.reinit()
                else:
                    raise
        return []

    def print_status(self):
        from rq_quota import print_status
        print_status()
