"""daemon — 常驻调度循环: 触发队列 + 时间窗 + patience 去抖。

单实例锁: logs/runs/scheduler/daemon.lock (fcntl); systemd Restart=always 托管。
patience 语义: 窗口内 stale 集合首次出现后持续观察, 集合连续 patience 分钟
不再变化 (raw 到货收敛) 才发车; 集合每变化一次计时重置 (合并相邻到货)。
"""
from __future__ import annotations

import fcntl
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

from quant_core.scheduler import dag, journal
from quant_core.scheduler.config import Line, SchedulerConfig, load_config
from quant_core.scheduler.engine import LOG_ROOT, execute_plan
from quant_core.scheduler.planner import build_plan


def _now_hm() -> str:
    return datetime.now().strftime("%H:%M")


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _in_window(line: Line) -> bool:
    win = line.window_tuple()
    if win is None:
        return False
    start, end = win
    return start <= _now_hm() <= end


def _log(msg: str) -> None:
    line = f"[{datetime.now().isoformat(timespec='seconds')}] {msg}"
    print(line, flush=True)


class Daemon:
    def __init__(self, cfg: SchedulerConfig | None = None) -> None:
        self.cfg = cfg or load_config()
        # patience 状态: line -> (stale 集合签名, 首见时间)
        self._pending: dict[str, tuple[str, datetime]] = {}
        # at 线当日已触发记录: line -> date
        self._fired_at: dict[str, str] = {}
        # window 线当日已发车记录 (一窗一批): line -> date
        self._fired_window: dict[str, str] = {}

    # ------------------------------------------------------------ 触发消费
    def _consume_triggers(self) -> None:
        for trg in journal.pending_triggers():
            journal.consume_trigger(trg["id"])
            line = self.cfg.line(trg["line"]) if trg["line"] else None
            _log(f"trigger #{trg['id']} by {trg['requested_by']} → line={trg['line'] or 'manual'}")
            self._dispatch(line)

    # ------------------------------------------------------------ 线检查
    def _check_lines(self) -> None:
        for line in self.cfg.lines:
            if line.at:
                if _now_hm() >= line.at and self._fired_at.get(line.name) != _today():
                    self._fired_at[line.name] = _today()
                    _log(f"line {line.name}: 定点 {line.at} 触发")
                    self._dispatch(line)
                continue
            if not _in_window(line):
                self._pending.pop(line.name, None)
                continue
            if self._fired_window.get(line.name) == _today():
                continue  # 本窗已发车
            stale = dag.stale_matrices()
            if not stale:
                self._pending.pop(line.name, None)
                continue
            sig = ",".join(stale)
            pending = self._pending.get(line.name)
            if pending is None or pending[0] != sig:
                self._pending[line.name] = (sig, datetime.now())
                _log(f"line {line.name}: stale={len(stale)} 进入 patience 观察")
                continue
            if datetime.now() - pending[1] >= timedelta(minutes=self.cfg.patience_minutes):
                self._pending.pop(line.name, None)
                self._fired_window[line.name] = _today()
                _log(f"line {line.name}: patience 收敛 (stale={len(stale)}) 发车")
                self._dispatch(line)

    def _dispatch(self, line: Line | None) -> None:
        plan = build_plan(line)
        _log(f"plan: {json.dumps(plan.to_dict(), ensure_ascii=False)}")
        stats = execute_plan(plan, self.cfg)
        _log(f"run #{stats.get('run_id')} → {stats.get('status')}")

    # ------------------------------------------------------------ 主循环
    def loop_forever(self) -> None:
        LOG_ROOT.mkdir(parents=True, exist_ok=True)
        lock_path = LOG_ROOT / "daemon.lock"
        lock_fh = open(lock_path, "w", encoding="utf-8")
        try:
            fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise SystemExit("另一个 scheduler daemon 已在运行 (daemon.lock 被持有)") from exc
        lock_fh.write(str(Path("/proc/self").resolve().name if Path("/proc/self").exists() else ""))
        lock_fh.flush()
        journal.ensure_tables()
        _log(f"daemon up: poll={self.cfg.poll_seconds}s patience={self.cfg.patience_minutes}min "
             f"lines={[ln.name for ln in self.cfg.lines]}")
        while True:
            try:
                self._consume_triggers()
                self._check_lines()
            except Exception as exc:  # 守护进程不因单轮异常退出
                _log(f"!! loop error: {exc!r}")
            time.sleep(self.cfg.poll_seconds)
