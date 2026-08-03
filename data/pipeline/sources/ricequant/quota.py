"""米筐多账号配额管理器 — 封装 rq_quota.py。

并发安全: .quota/*.json 的读改写锁已下沉到 rq_quota 模块内部
(record_batch / mark_api_exhausted 自带 fcntl 跨进程互斥),
本模块与 rq_fetcher 两套体系自动受保护, 调用方不需要再自行包锁。
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

_SKILL_SCRIPTS = Path(__file__).resolve().parents[4] / "agent" / "skills" / "data" / "ricequant" / "scripts"
_COMMON = Path(__file__).resolve().parents[2] / "base"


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
    try:
        import rqdatac_news  # noqa: F401
    except ImportError:
        logger.debug("rqdatac_news 未安装，跳过 news 扩展注册")


class QuotaManager:
    """多账号 RiceQuant 配额管理。

    封装 rq_quota.py 提供:
    - rq 属性: 延迟初始化 rqdatac 连接
    - check_and_switch(): 检查配额 + 自动切换账号
    - record(): 记录批次消耗
    - should_stop(): 全部账号是否耗尽
    """

    def __init__(self, account_idx: int | None = None):
        """account_idx: 显式绑定账号 (多进程 worker pin); None 时读
        env ``AQH__RICEQUANT__PINNED_ACCOUNT`` 兜底 (rq_parallel 穿透),
        都没有则保持旧行为 (find_available_account 自选)。"""
        import os

        self._rq = None
        self._net_fail_count = 0
        self._NET_FAIL_LIMIT = 5
        if account_idx is None:
            raw = os.environ.get("AQH__RICEQUANT__PINNED_ACCOUNT", "")
            account_idx = int(raw) if raw.isdigit() else None
        self._pinned_idx = account_idx
        _ensure_paths()

    @property
    def rq(self):
        if self._rq is None:
            self._rq = self._init_rq()
        return self._rq

    def _init_rq(self):
        import rqdatac
        from rq_quota import (
            find_available_account,
            load_license_keys,
            set_active_account_idx,
        )

        _load_rq_extensions()

        keys = load_license_keys()
        if not keys:
            rqdatac.init()
            return rqdatac

        if self._pinned_idx is not None and self._pinned_idx < len(keys):
            # worker 绑定账号: 不走 find_available_account (否则全部 worker
            # 涌向首个可用账号 → 单账号连接数超限)
            set_active_account_idx(self._pinned_idx)
            rqdatac.init("license", keys[self._pinned_idx])
            return rqdatac

        avail = find_available_account()
        if avail is None:
            avail = 0
        set_active_account_idx(avail)
        rqdatac.init("license", keys[avail])
        return rqdatac

    def reinit(self):
        """强制重新初始化连接 (账号切换/重绑后调用)。"""
        import rqdatac
        from rq_quota import (
            get_active_account_idx,
            load_license_keys,
            set_active_account_idx,
        )

        _load_rq_extensions()

        keys = load_license_keys()
        idx = self._pinned_idx if self._pinned_idx is not None else get_active_account_idx()
        if keys and idx < len(keys):
            set_active_account_idx(idx)  # record/check_level 记到正确账号
            rqdatac.init("license", keys[idx])
        else:
            rqdatac.init()
        self._rq = rqdatac

    def check_and_switch(self) -> tuple[str, int]:
        """检查配额级别，STOP 时自动切换/重绑账号。返回 (level, remaining_bytes)。"""
        from rq_quota import check_level, get_total_remaining_all, try_switch_account

        level = check_level()
        if level == "STOP":
            if self._pinned_idx is not None:
                if self._try_rebind():
                    level = check_level()
            elif try_switch_account():
                self.reinit()
                level = check_level()
        remaining = get_total_remaining_all()
        return level, remaining

    def record(self, api: str, dataset: str, count: int, rows: int, df_bytes: int) -> str:
        """记录一次取数批次的配额消耗。返回当前级别。"""
        from rq_quota import record_batch

        wire_bytes = max(df_bytes // 3, 1024)
        return record_batch(api, dataset, count, rows, wire_bytes)

    def should_stop(self) -> bool:
        """所有账号配额是否已耗尽。"""
        level, _ = self.check_and_switch()
        return level == "STOP"

    def handle_api_quota_error(self) -> bool:
        """API 端返回 Quota exceeded 时: 显式标记当日耗尽 + 账号接力。返回是否成功继续。

        ★ 账号耗尽的唯一事实源是 api_exhausted 标记 (API 真实报错驱动);
          本地估算记账不再产生预防性 STOP — 账号官方配额差异大 (4×1G + 1×20G),
          估算 gate 会假到量。
        """
        from rq_quota import get_active_account_idx, mark_api_exhausted, try_switch_account

        mark_api_exhausted()
        logger.info("API Quota exceeded → acct%d 标记 api_exhausted", get_active_account_idx())

        if self._pinned_idx is not None:
            return self._try_rebind()

        if try_switch_account():
            self.reinit()
            logger.info("切换成功，继续拉取")
            return True
        logger.warning("所有账号已耗尽")
        return False

    def _try_rebind(self) -> bool:
        """pinned worker 账号重绑: 可用账号集内确定性打散, 避免全部涌向同一账号。"""
        try:
            import rq_parallel

            new_idx = rq_parallel.rebind_account()
        except Exception:  # noqa: BLE001 — 基建不可用时退化为顺位重绑
            from rq_quota import list_available_accounts

            available = list_available_accounts()
            new_idx = available[self._pinned_idx % len(available)] if available else None
        if new_idx is None:
            logger.warning("所有账号已耗尽 (pinned worker)")
            return False
        self._pinned_idx = new_idx
        self.reinit()
        logger.info("重绑到 acct%d，继续拉取", new_idx)
        return True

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
