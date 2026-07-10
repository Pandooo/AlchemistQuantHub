#!/usr/bin/env python3
"""米筐 RQData 多账号配额管理器。

支持多 license key 接力拉取:
- 每个账号独立追踪每日配额，支持账号级限额覆盖
- 当前账号达 STOP 阈值时自动切换到下一个
- 总可用配额 = 各账号每日限额之和

配额日志结构 (运行态日志, 统一落 logs/ 不污染数据源):
  logs/ricequant/.quota/2026-04-30.json — 全局日志 (所有账号聚合)
  logs/ricequant/.quota/2026-04-30_acct0.json — 账号 0 单独日志
  logs/ricequant/.quota/2026-04-30_acct1.json — 账号 1 单独日志
"""

import json
import sys
import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
# 配额记账属运行态日志, 统一落 logs/ (2026-07-08 从 .data/raw/ricequant/.quota 迁出)
QUOTA_DIR = PROJECT_ROOT / "logs" / "ricequant" / ".quota"
QUOTA_LOCK_PATH = QUOTA_DIR / "quota.lock"

# ─── 跨进程锁 (2026-07 下沉到本模块) ─────────────────────────────────
# record_batch / mark_api_exhausted 是 read-modify-write, 多进程并发会丢更新。
# 锁在本模块内部收口后, pipeline (QuotaManager) 与 rq_fetcher 两套体系自动互斥,
# 调用方不需要 (也不应该) 再自行包锁。
# 重入计数用 threading.local: flock 对同进程内的第二个 fd 同样互斥,
# 同线程嵌套调用 (如未来 record 内部触发 mark) 不加计数会自锁死。

_lock_state = threading.local()


@contextmanager
def _quota_lock():
    """fcntl 跨进程互斥 + 同线程重入。保护 .quota/*.json 的读改写全过程。"""
    import fcntl

    depth = getattr(_lock_state, "depth", 0)
    if depth > 0:
        _lock_state.depth = depth + 1
        try:
            yield
        finally:
            _lock_state.depth -= 1
        return

    QUOTA_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with QUOTA_LOCK_PATH.open("a+") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        _lock_state.depth = 1
        try:
            yield
        finally:
            _lock_state.depth = 0
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)

DAILY_LIMIT_BYTES = 1_073_741_824  # default per-account quota
ACCOUNT_LIMIT_BYTES: list[int] = []
WARN_THRESHOLD = 0.70
STOP_THRESHOLD = 0.90

_license_keys: list[str] = []
_active_account_idx: int = 0


def _load_quota_config():
    global DAILY_LIMIT_BYTES, ACCOUNT_LIMIT_BYTES, WARN_THRESHOLD, STOP_THRESHOLD
    try:
        sys.path.insert(0, str(PROJECT_ROOT / "data" / "pipeline" / "base"))
        from config import get_config
        cfg = get_config()
        v = cfg.get("data_sources", "ricequant", "daily_quota_bytes", default=None)
        if v is not None:
            DAILY_LIMIT_BYTES = int(v)
        v = cfg.get("data_sources", "ricequant", "daily_quota_bytes_by_account", default=None)
        if v:
            if isinstance(v, dict):
                items = sorted((int(k), int(val)) for k, val in v.items())
                max_idx = max(idx for idx, _ in items)
                ACCOUNT_LIMIT_BYTES = [0] * (max_idx + 1)
                for idx, val in items:
                    ACCOUNT_LIMIT_BYTES[idx] = val
            elif isinstance(v, list):
                ACCOUNT_LIMIT_BYTES = [int(val or 0) for val in v]
        v = cfg.get("data_sources", "ricequant", "quota_warn_pct", default=None)
        if v is not None:
            WARN_THRESHOLD = float(v)
        v = cfg.get("data_sources", "ricequant", "quota_stop_pct", default=None)
        if v is not None:
            STOP_THRESHOLD = float(v)
    except Exception:
        pass


def load_license_keys() -> list[str]:
    """加载所有 license key (license_key + license_keys 合并去重)。"""
    global _license_keys
    if _license_keys:
        return _license_keys

    import os
    keys = []

    env_key = os.environ.get("AQH__RICEQUANT__LICENSE_KEY", "")
    if env_key:
        keys.append(env_key)

    try:
        sys.path.insert(0, str(PROJECT_ROOT / "data" / "pipeline" / "base"))
        from config import get_config
        cfg = get_config()
        single = cfg.get("data_sources", "ricequant", "license_key", default="") or ""
        if single and single not in keys:
            keys.append(single)
        multi = cfg.get("data_sources", "ricequant", "license_keys", default=[]) or []
        if isinstance(multi, str):
            multi = [multi]
        for k in multi:
            if k and k not in keys:
                keys.append(k)
    except Exception:
        pass

    _license_keys = keys
    return keys


def get_account_count() -> int:
    return len(load_license_keys())


def get_active_account_idx() -> int:
    return _active_account_idx


def set_active_account_idx(idx: int):
    global _active_account_idx
    _active_account_idx = idx


def key_label(idx: int) -> str:
    """账号标识 (key 前 8 字符)，用于日志显示。"""
    keys = load_license_keys()
    if idx < len(keys):
        return keys[idx][:8] + "..."
    return f"acct{idx}"


# ─── 日志读写 ──────────────────────────────────────────────────────

_load_quota_config()


def _today_str():
    return date.today().isoformat()


def get_daily_limit_bytes(acct_idx: int = None) -> int:
    if acct_idx is None:
        acct_idx = _active_account_idx
    if 0 <= acct_idx < len(ACCOUNT_LIMIT_BYTES) and ACCOUNT_LIMIT_BYTES[acct_idx] > 0:
        return ACCOUNT_LIMIT_BYTES[acct_idx]
    return DAILY_LIMIT_BYTES


def get_total_daily_limit_bytes() -> int:
    n = get_account_count() or 1
    return sum(get_daily_limit_bytes(i) for i in range(n))


def _ensure_dir():
    QUOTA_DIR.mkdir(parents=True, exist_ok=True)


def _acct_log_path(day: str = None, acct_idx: int = None) -> Path:
    if acct_idx is None:
        acct_idx = _active_account_idx
    return QUOTA_DIR / f"{day or _today_str()}_acct{acct_idx}.json"


def _global_log_path(day: str = None) -> Path:
    return QUOTA_DIR / f"{day or _today_str()}.json"


def _load_acct_day(acct_idx: int = None, day: str = None) -> dict:
    if acct_idx is None:
        acct_idx = _active_account_idx
    p = _acct_log_path(day, acct_idx)
    if p.exists():
        data = json.loads(p.read_text("utf-8"))
    else:
        data = {
            "date": day or _today_str(),
            "account_idx": acct_idx,
            "key_label": key_label(acct_idx),
            "batches": [],
            "total_bytes": 0,
            "quota_limit": get_daily_limit_bytes(acct_idx),
            "usage_pct": 0.0,
        }
    limit = get_daily_limit_bytes(acct_idx)
    data["quota_limit"] = limit
    data["usage_pct"] = round(data.get("total_bytes", 0) / limit, 4) if limit > 0 else 0.0
    return data


def _save_acct_day(data: dict):
    _ensure_dir()
    p = _acct_log_path(data.get("date"), data.get("account_idx", _active_account_idx))
    _atomic_write(p, data)


def _atomic_write(path: Path, data: dict):
    """原子写入 JSON，防止并发写入导致文件损坏。

    tmp 名用 mkstemp 唯一化: 固定 `.tmp` 名在多进程并发时会互相覆盖半成品。
    """
    import os
    import tempfile

    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.stem}_", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _load_day(day: str = None) -> dict:
    """加载全局日志 (向后兼容: 如果没有分账号日志, 直接读旧格式)。"""
    p = _global_log_path(day)
    if p.exists():
        return json.loads(p.read_text("utf-8"))
    return {
        "date": day or _today_str(),
        "batches": [],
        "total_bytes": 0,
        "quota_limit": DAILY_LIMIT_BYTES,
        "usage_pct": 0.0,
    }


def _save_global_day(day: str = None):
    """聚合所有账号日志写入全局日志。"""
    _ensure_dir()
    d = day or _today_str()
    n = get_account_count() or 1
    total_bytes = 0
    total_batches = 0
    accounts_summary = []
    for i in range(n):
        acct = _load_acct_day(i, d)
        total_bytes += acct["total_bytes"]
        total_batches += len(acct["batches"])
        accounts_summary.append({
            "idx": i,
            "key_label": key_label(i),
            "total_bytes": acct["total_bytes"],
            "quota_limit": get_daily_limit_bytes(i),
            "usage_pct": acct["usage_pct"],
            "level": _acct_level(acct),
            "est_level": _check_level_for_pct(acct["usage_pct"]),
            "api_exhausted": bool(acct.get("api_exhausted")),
            "batch_count": len(acct["batches"]),
        })

    total_limit = get_total_daily_limit_bytes()
    data = {
        "date": d,
        "active_account_idx": _active_account_idx,
        "account_count": n,
        "accounts": accounts_summary,
        "total_bytes": total_bytes,
        "total_limit": total_limit,
        "usage_pct": round(total_bytes / total_limit, 4) if total_limit > 0 else 0,
        "batch_count": total_batches,
    }
    p = _global_log_path(d)
    _atomic_write(p, data)


# ─── 配额检查 ──────────────────────────────────────────────────────
# ★ 2026-06-12 语义变更: 账号之间官方配额差异大 (4×1G + 1×20G), 本地按
#   df_bytes//3 估算的限额 gate 会产生"假到量" (估算偏差累积 / 与官方口径脱节)。
#   现在账号耗尽的唯一事实源是 API 真实返回 Quota exceeded 后的显式标记
#   (api_exhausted, 由 mark_api_exhausted 写入)。估算记账仅保留为观测参考,
#   不再触发 WARN/STOP 预防性停止。


def _check_level_for_pct(pct: float) -> str:
    """估算用量分级 — 仅展示参考, 不参与 gate (见上方语义变更注记)。"""
    if pct >= STOP_THRESHOLD:
        return "EST_HIGH"
    if pct >= WARN_THRESHOLD:
        return "EST_WARN"
    return "INFO"


def _acct_level(acct: dict) -> str:
    """账号 gate 级别: 仅 api_exhausted 产生 STOP。"""
    return "STOP" if acct.get("api_exhausted") else "INFO"


def mark_api_exhausted(acct_idx: int = None):
    """API 端确认 Quota exceeded → 显式标记该账号当日耗尽 (gate 唯一事实源)。"""
    with _quota_lock():
        acct = _load_acct_day(acct_idx)
        acct["api_exhausted"] = True
        acct["api_exhausted_at"] = datetime.now().isoformat(timespec="seconds")
        _save_acct_day(acct)
        _save_global_day()


def record_batch(api: str, dataset: str, symbols_count: int,
                 rows_fetched: int, bytes_estimated: int):
    """记录一次取数批次的配额消耗 (记到当前活跃账号)。"""
    with _quota_lock():
        data = _load_acct_day()
        limit = get_daily_limit_bytes(data.get("account_idx", _active_account_idx))
        batch = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "api": api,
            "dataset": dataset,
            "symbols_count": int(symbols_count),
            "rows_fetched": int(rows_fetched),
            "bytes_estimated": int(bytes_estimated),
            "cumulative_bytes": int(data["total_bytes"] + bytes_estimated),
        }
        data["batches"].append(batch)
        data["total_bytes"] += bytes_estimated
        data["quota_limit"] = limit
        data["usage_pct"] = round(data["total_bytes"] / limit, 4) if limit > 0 else 0.0
        _save_acct_day(data)
        _save_global_day()
        return check_level()


def check_level(data: dict = None) -> str:
    """返回当前活跃账号的 gate 级别: INFO / STOP (仅 api_exhausted 产生 STOP)。"""
    if data is not None:
        return _acct_level(data)
    return _acct_level(_load_acct_day())


def get_remaining_bytes(acct_idx: int = None) -> int:
    acct = _load_acct_day(acct_idx)
    limit = get_daily_limit_bytes(acct_idx if acct_idx is not None else acct.get("account_idx", _active_account_idx))
    return max(0, limit - acct["total_bytes"])


def get_total_remaining_all() -> int:
    """所有账号的剩余配额合计。"""
    n = get_account_count() or 1
    total = 0
    for i in range(n):
        total += get_remaining_bytes(i)
    return total


def find_available_account() -> int | None:
    """找到第一个未被 API 标记耗尽的账号。返回 idx 或 None。"""
    available = list_available_accounts()
    return available[0] if available else None


def list_available_accounts() -> list[int]:
    """全部未被 API 标记耗尽的账号 idx (升序); 多 worker 重绑打散用。"""
    n = get_account_count() or 1
    return [i for i in range(n) if not _load_acct_day(i).get("api_exhausted")]


def try_switch_account() -> bool:
    """当前账号达 STOP 时尝试切换。返回是否成功切换。"""
    available = find_available_account()
    if available is not None and available != _active_account_idx:
        old = _active_account_idx
        set_active_account_idx(available)
        print(f"  🔄 账号切换: acct{old} ({key_label(old)}) → acct{available} ({key_label(available)})")
        return True
    return False


# ─── 展示 ─────────────────────────────────────────────────────────

def estimate_bytes(api: str, symbols: int, days: int, frequency: str = "1d") -> dict:
    freq_multiplier = {
        "1d": 1, "1w": 0.2, "1m": 240, "5m": 48,
        "15m": 16, "30m": 8, "60m": 4, "tick": 4800,
    }
    bytes_per_row = {
        "get_price": 80, "get_pit_financials_ex": 200, "get_factor": 50,
        "get_factor_exposure": 120, "index_weights": 40, "fund.get_nav": 60,
        "fund.get_holdings": 100, "get_dominant_price": 80,
        "options.get_greeks": 100, "convertible.get_indicators": 150,
        "consensus.get_comp_indicators": 200,
    }
    bpr = bytes_per_row.get(api, 80)
    mult = freq_multiplier.get(frequency, 1)
    total_rows = symbols * days * mult
    raw_bytes = int(total_rows * bpr)
    wire_bytes = int(raw_bytes / 3)
    n = get_account_count() or 1
    total_remaining = get_total_remaining_all()
    total_daily = get_total_daily_limit_bytes()
    days_needed = max(1, wire_bytes // int(total_daily * STOP_THRESHOLD) + 1)

    return {
        "api": api, "symbols": symbols, "days": days, "frequency": frequency,
        "estimated_rows": int(total_rows),
        "estimated_wire_bytes": wire_bytes,
        "estimated_wire_mb": round(wire_bytes / 1024 / 1024, 1),
        "account_count": n,
        "daily_quota_mb": round(total_daily / 1024 / 1024, 1),
        "remaining_today_mb": round(total_remaining / 1024 / 1024, 1),
        "usage_pct_of_daily": round(wire_bytes / total_daily * 100, 1),
        "suggested_days_to_complete": days_needed,
    }


def print_status():
    n = get_account_count() or 1
    total_used = 0
    total_limit = get_total_daily_limit_bytes()

    print(f"\n📊 配额状态 ({n} 个账号, 总配额 {total_limit / 1024 / 1024:.0f} MB/天)")
    print(f"  日期: {_today_str()}")
    print(f"  活跃: acct{_active_account_idx} ({key_label(_active_account_idx)})")
    print()

    for i in range(n):
        acct = _load_acct_day(i)
        used = acct["total_bytes"]
        total_used += used
        limit = get_daily_limit_bytes(i)
        pct = acct["usage_pct"]
        exhausted = bool(acct.get("api_exhausted"))
        icon = "🔴" if exhausted else "🟢"
        gate = "EXHAUSTED(api)" if exhausted else "OK"
        active = " ← 活跃" if i == _active_account_idx else ""
        print(f"  {icon} acct{i} ({key_label(i)}): "
              f"估算 {used / 1024 / 1024:.1f} MB (参考限额 {limit / 1024 / 1024:.0f} MB, {pct * 100:.1f}%) "
              f"[{gate}]{active}")

    total_pct = total_used / total_limit * 100 if total_limit > 0 else 0
    print(f"\n  合计: {total_used / 1024 / 1024:.1f} / {total_limit / 1024 / 1024:.0f} MB ({total_pct:.1f}%)")
    print(f"  剩余: {(total_limit - total_used) / 1024 / 1024:.1f} MB")


def print_history(days: int = 7):
    n = get_account_count() or 1
    print(f"\n📊 最近 {days} 天配额使用记录 ({n} 账号):")
    header = f"{'日期':<14}"
    for i in range(n):
        header += f" {'acct' + str(i):>10}"
    header += f" {'合计(MB)':>10} {'级别':>6}"
    print(header)
    print("-" * (14 + 12 * n + 20))

    for d in range(days):
        day = (date.today() - timedelta(days=d)).isoformat()
        row = f"{day:<14}"
        total = 0
        worst_level = "INFO"
        for i in range(n):
            acct = _load_acct_day(i, day)
            mb = acct["total_bytes"] / 1024 / 1024
            total += acct["total_bytes"]
            lvl = _check_level_for_pct(acct["usage_pct"])
            if lvl == "STOP":
                worst_level = "STOP"
            elif lvl == "WARN" and worst_level != "STOP":
                worst_level = "WARN"
            row += f" {mb:>10.1f}"
        row += f" {total / 1024 / 1024:>10.1f} {worst_level:>6}"
        print(row)


def print_estimate(api: str, symbols: int, days: int, frequency: str = "1d"):
    est = estimate_bytes(api, symbols, days, frequency)
    print(f"\n📐 配额预估:")
    print(f"  API: {est['api']}, 标的: {est['symbols']}, 天数: {est['days']}")
    print(f"  预估传输: {est['estimated_wire_mb']} MB")
    print(f"  账号数: {est['account_count']}, 日总额: {est['daily_quota_mb']} MB")
    print(f"  今日剩余: {est['remaining_today_mb']} MB")
    print(f"  建议 {est['suggested_days_to_complete']} 天完成")


def sync_from_api():
    try:
        import rqdatac
        quota = rqdatac.user.get_quota()
        acct = _load_acct_day()
        limit = get_daily_limit_bytes(acct.get("account_idx", _active_account_idx))
        if "bytes_used" in quota:
            acct["api_bytes_used"] = quota["bytes_used"]
            acct["api_bytes_limit"] = quota.get("bytes_limit", limit)
            acct["api_remaining_days"] = quota.get("remaining_days")
            acct["api_license_type"] = quota.get("license_type")
            with _quota_lock():
                _save_acct_day(acct)
        return quota
    except Exception as e:
        return {"error": str(e)}


def main():
    import argparse
    parser = argparse.ArgumentParser(description="米筐多账号配额管理")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("status", help="查看今日配额状态")
    sub.add_parser("sync", help="从 API 同步真实配额")

    p_est = sub.add_parser("estimate", help="预估取数消耗")
    p_est.add_argument("--api", required=True)
    p_est.add_argument("--symbols", type=int, required=True)
    p_est.add_argument("--days", type=int, required=True)
    p_est.add_argument("--frequency", default="1d")

    p_hist = sub.add_parser("history", help="查看历史配额")
    p_hist.add_argument("--days", type=int, default=7)

    args = parser.parse_args()

    if args.cmd == "status":
        print_status()
    elif args.cmd == "sync":
        result = sync_from_api()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        print_status()
    elif args.cmd == "estimate":
        print_estimate(args.api, args.symbols, args.days, args.frequency)
    elif args.cmd == "history":
        print_history(args.days)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
