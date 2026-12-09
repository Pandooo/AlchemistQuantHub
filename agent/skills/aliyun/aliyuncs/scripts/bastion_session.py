#!/usr/bin/env python3
"""Persistent interactive PTY session driver (Python stdlib only).

Holds an interactive command (e.g. `ssh` to an Aliyun Bastion Host) inside a
LOCAL pty owned by a detached daemon, so that *separate* process invocations can
drive the SAME live session: send keystrokes, read output, wait for prompts.

This is what lets an agent keep sending commands / receiving output across many
independent tool calls during a single active connection — the daemon (and the
ssh child) survive between calls; each CLI sub-command just talks to it over a
FIFO + a rolling log file on disk.

IPC layout (under --run <rundir>, default: ./_session):
  in.fifo     keystrokes written here are fed to the pty master
  out.log     everything the pty emits, appended raw (with ANSI)
  daemon.pid  daemon pid
  child.exit  written with the child exit status once ssh dies

Sub-commands:
  start          --cmd "<shell command>" [--run DIR] [--rows R] [--cols C]
  send           "<text>" [--enter] [--run DIR]        # literal text (+optional CR)
  key            <name>[,<name>...] [--run DIR]         # named keys: enter,ctrl-c,up,...
  read           [--tail N] [--raw] [--run DIR]         # cleaned (default) or raw output
  wait           "<regex>" [--timeout S] [--raw] [--run DIR]
  status         [--run DIR]
  stop           [--run DIR]
  keepalive      [--interval S] [--run DIR]             # detached: defeat koko idle recycling
  keepalive-stop [--run DIR]

Why keepalive: an Aliyun bastion (koko) recycles a connection when its
*interactive channel* (the session channel — the asset menu / target shell) sees
no activity for a few minutes. It does NOT count sftp/scp data-channel traffic
multiplexed over the same connection. So a big transfer can be saturating the
link and still get its master connection killed (~5-6 min). `ServerAliveInterval`
is transport-layer and cannot reset koko's application-layer idle timer. The
fix: a detached daemon that periodically injects a harmless Ctrl-L (screen
redraw) into the session channel, resetting koko's idle timer for the whole life
of the transfer.

Caveat (2026-08, 实测): Ctrl-L 只在会话处于**稳定态**(shell 提示符 / 菜单静置) 时无害。
若此时正在往交互通道送**多键序列**(koko 菜单的 `:1`、vim 命令、交互确认), 注入的
Ctrl-L 会插进序列中间把指令打烂 (屏上表现为 `:^L^L^L:1`, 命令无声失效)。
所以驱动 TUI / 选资产前先 `keepalive-stop`, 落到 shell 后再开。
"""
from __future__ import annotations

import argparse
import errno
import os
import re
import select
import signal
import struct
import sys
import time

# ---------------------------------------------------------------------------
# ANSI / control cleaning (for human-readable reads and prompt matching)
# ---------------------------------------------------------------------------
_CSI = re.compile(rb"\x1b\[[0-9;?]*[ -/]*[@-~]")
_OSC = re.compile(rb"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_ESC_MISC = re.compile(rb"\x1b[()#][0-9A-Za-z]|\x1b[=>Mc78]")
_CTRL = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]")  # keep \t(09) \n(0a) \r(0d)


def clean(data: bytes) -> str:
    data = _OSC.sub(b"", data)
    data = _CSI.sub(b"", data)
    data = _ESC_MISC.sub(b"", data)
    data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    data = _CTRL.sub(b"", data)
    return data.decode("utf-8", "replace")


KEYS = {
    "enter": b"\r",
    "return": b"\r",
    "tab": b"\t",
    "space": b" ",
    "esc": b"\x1b",
    "escape": b"\x1b",
    "up": b"\x1b[A",
    "down": b"\x1b[B",
    "right": b"\x1b[C",
    "left": b"\x1b[D",
    "backspace": b"\x7f",
    "ctrl-c": b"\x03",
    "ctrl-d": b"\x04",
    "ctrl-z": b"\x1a",
    "ctrl-s": b"\x13",
    "ctrl-l": b"\x0c",
    "colon": b":",
    "slash": b"/",
}


# ---------------------------------------------------------------------------
# paths
# ---------------------------------------------------------------------------
def paths(rundir: str) -> dict[str, str]:
    d = os.path.abspath(rundir)
    return {
        "dir": d,
        "fifo": os.path.join(d, "in.fifo"),
        "log": os.path.join(d, "out.log"),
        "pid": os.path.join(d, "daemon.pid"),
        "exit": os.path.join(d, "child.exit"),
        "ka_pid": os.path.join(d, "keepalive.pid"),
        "ka_stop": os.path.join(d, "keepalive.stop"),
    }


def read_pid(p: dict[str, str]) -> int | None:
    try:
        with open(p["pid"]) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def read_ka_pid(p: dict[str, str]) -> int | None:
    try:
        with open(p["ka_pid"]) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# daemon
# ---------------------------------------------------------------------------
def _daemonize() -> None:
    if os.fork() > 0:
        os._exit(0)
    os.setsid()
    if os.fork() > 0:
        os._exit(0)
    devnull = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(devnull, fd)


def run_daemon(rundir: str, cmd: list[str], rows: int, cols: int) -> None:
    import pty

    p = paths(rundir)
    os.makedirs(p["dir"], exist_ok=True)
    if os.path.exists(p["fifo"]):
        os.remove(p["fifo"])
    os.mkfifo(p["fifo"])
    for stale in (p["exit"],):
        if os.path.exists(stale):
            os.remove(stale)

    _daemonize()

    with open(p["pid"], "w") as f:
        f.write(str(os.getpid()))

    child_pid, master_fd = pty.fork()
    if child_pid == 0:
        # child: exec the interactive command against the slave pty
        os.environ["TERM"] = "xterm-256color"
        try:
            os.execvp(cmd[0], cmd)
        except Exception:
            os._exit(127)

    # parent daemon: set window size so curses UIs render fully
    try:
        winsz = struct.pack("HHHH", rows, cols, 0, 0)
        import fcntl
        import termios

        fcntl.ioctl(master_fd, termios.TIOCSWINSZ, winsz)
    except Exception:
        pass

    # O_RDWR keeps a writer open so the fifo never signals EOF on select
    fifo_fd = os.open(p["fifo"], os.O_RDWR | os.O_NONBLOCK)
    log_fd = os.open(p["log"], os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)

    def record_exit(status: int) -> None:
        # written ONLY when the child truly dies — its presence == session over
        fd = os.open(p["exit"], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        os.write(fd, str(status).encode())
        os.close(fd)

    # Writes into the pty are NON-blocking with a pending buffer: a blocking write
    # of a large paste stalls once the slave's input queue fills; meanwhile we stop
    # draining the master, the child blocks on echoing, stops reading input ->
    # deadlock. Keep draining output while input trickles in.
    os.set_blocking(master_fd, False)
    pending = b""
    while True:
        rlist = [master_fd] + ([fifo_fd] if len(pending) < (1 << 20) else [])
        try:
            r, w, _ = select.select(rlist, [master_fd] if pending else [], [], 30)
        except InterruptedError:
            continue
        if master_fd in r:
            try:
                data = os.read(master_fd, 65536)
            except BlockingIOError:
                data = None
            except OSError as e:
                if e.errno == errno.EIO:  # child exited (macOS/Linux)
                    data = b""
                else:
                    raise
            if data == b"":
                break
            if data:
                os.write(log_fd, data)
        if fifo_fd in r:
            try:
                keys = os.read(fifo_fd, 65536)
            except OSError as e:
                if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                    keys = b""
                else:
                    raise
            pending += keys
        if pending and master_fd in w:
            try:
                n = os.write(master_fd, pending[:4096])
                pending = pending[n:]
            except BlockingIOError:
                pass
            except OSError as e:
                if e.errno == errno.EIO:
                    break
                raise

    # child produced EOF on the pty -> it has exited; reap for real status
    try:
        _, wstatus = os.waitpid(child_pid, 0)
        record_exit(wstatus)
    except ChildProcessError:
        record_exit(-1)

    for fd in (master_fd, fifo_fd, log_fd):
        try:
            os.close(fd)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# client sub-commands
# ---------------------------------------------------------------------------
def cmd_start(a: argparse.Namespace) -> int:
    p = paths(a.run)
    pid = read_pid(p)
    if alive(pid):
        print(f"[start] session already alive (daemon pid {pid}) at {p['dir']}")
        return 0
    # fresh log
    os.makedirs(p["dir"], exist_ok=True)
    open(p["log"], "w").close()
    import shlex

    cmd = shlex.split(a.cmd)
    # spawn daemon in a fresh process so this CLI returns immediately
    child = os.fork()
    if child == 0:
        run_daemon(a.run, cmd, a.rows, a.cols)
        os._exit(0)
    # parent: wait briefly for pid file
    for _ in range(50):
        if alive(read_pid(p)):
            break
        time.sleep(0.05)
    pid = read_pid(p)
    print(f"[start] daemon pid {pid}  run={p['dir']}\n[start] cmd: {a.cmd}")
    return 0 if alive(pid) else 1


def _require_alive(p: dict[str, str]) -> int:
    pid = read_pid(p)
    if not alive(pid):
        print("[error] no live session (daemon not running). run `start` first.")
        return 1
    return 0


def cmd_send(a: argparse.Namespace) -> int:
    p = paths(a.run)
    if _require_alive(p):
        return 1
    payload = a.text.encode("utf-8")
    if a.enter:
        payload += b"\r"
    with open(p["fifo"], "wb") as f:
        f.write(payload)
    print(f"[send] {len(payload)} bytes{' +CR' if a.enter else ''}")
    return 0


def cmd_key(a: argparse.Namespace) -> int:
    p = paths(a.run)
    if _require_alive(p):
        return 1
    seq = b""
    for name in a.names.split(","):
        name = name.strip().lower()
        if name not in KEYS:
            print(f"[error] unknown key: {name}. known: {', '.join(sorted(KEYS))}")
            return 1
        seq += KEYS[name]
    with open(p["fifo"], "wb") as f:
        f.write(seq)
    print(f"[key] sent: {a.names}")
    return 0


def _read_log(p: dict[str, str], raw: bool) -> str:
    try:
        with open(p["log"], "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return ""
    return data.decode("utf-8", "replace") if raw else clean(data)


def cmd_read(a: argparse.Namespace) -> int:
    p = paths(a.run)
    text = _read_log(p, a.raw)
    if a.tail:
        lines = text.splitlines()
        text = "\n".join(lines[-a.tail:])
    sys.stdout.write(text)
    if not text.endswith("\n"):
        sys.stdout.write("\n")
    pid = read_pid(p)
    exit_note = ""
    if os.path.exists(p["exit"]):
        with open(p["exit"]) as f:
            exit_note = f" | child exited (status={f.read().strip()})"
    print(f"\n[read] daemon {'alive' if alive(pid) else 'DEAD'} pid={pid}{exit_note}")
    return 0


def cmd_wait(a: argparse.Namespace) -> int:
    p = paths(a.run)
    pat = re.compile(a.pattern)
    deadline = time.time() + a.timeout
    last_len = 0
    while time.time() < deadline:
        text = _read_log(p, a.raw)
        m = pat.search(text)
        if m:
            # show a little context around the match
            start = max(0, m.start() - 200)
            print(text[start:m.end() + 200])
            print(f"\n[wait] MATCHED /{a.pattern}/ after "
                  f"{a.timeout - (deadline - time.time()):.1f}s")
            return 0
        last_len = len(text)
        if os.path.exists(p["exit"]):
            print(text[-1000:])
            print(f"\n[wait] child EXITED before match /{a.pattern}/")
            return 2
        time.sleep(0.3)
    text = _read_log(p, a.raw)
    print(text[-1200:])
    print(f"\n[wait] TIMEOUT after {a.timeout}s waiting for /{a.pattern}/ "
          f"(log len={last_len})")
    return 1


def render_screen(data: bytes, rows: int = 50, cols: int = 200) -> tuple[list[str], list[bool], tuple[int, int]]:
    """Minimal VT100 replay -> (text rows, per-row 'has reverse-video' flags, cursor).

    Enough of the protocol to reconstruct a curses list UI: CUP/CUU/CUD/CUF/CUB,
    ED/EL erases, SGR reverse (7/27/0), CR/LF/BS. Colors other than reverse ignored.
    LF on the bottom row scrolls (rows matches the pty size set by `start`), so a
    prompt printed after long output is not overlaid onto stale text.
    """
    grid = [[" "] * cols for _ in range(rows)]
    rev = [[False] * cols for _ in range(rows)]
    r = c = 0
    reverse = False
    i, n = 0, len(data)

    def clampr(x):
        return max(0, min(rows - 1, x))

    def clampc(x):
        return max(0, min(cols - 1, x))

    while i < n:
        b = data[i]
        if b == 0x1B:  # ESC
            if i + 1 < n and data[i + 1] == ord("["):  # CSI
                j = i + 2
                while j < n and data[j] not in range(0x40, 0x7F):
                    j += 1
                if j >= n:
                    break
                params = data[i + 2:j].decode("latin1")
                final = chr(data[j])
                nums = [int(p) for p in params.replace("?", "").split(";") if p.isdigit()]
                p0 = nums[0] if nums else 0
                if final in "Hf":
                    r = clampr((nums[0] - 1) if len(nums) >= 1 and nums[0] else 0)
                    c = clampc((nums[1] - 1) if len(nums) >= 2 and nums[1] else 0)
                elif final == "A":
                    r = clampr(r - max(1, p0))
                elif final == "B":
                    r = clampr(r + max(1, p0))
                elif final == "C":
                    c = clampc(c + max(1, p0))
                elif final == "D":
                    c = clampc(c - max(1, p0))
                elif final == "d":
                    r = clampr((p0 - 1) if p0 else 0)
                elif final == "G":
                    c = clampc((p0 - 1) if p0 else 0)
                elif final == "J":
                    if p0 == 2:
                        grid = [[" "] * cols for _ in range(rows)]
                        rev = [[False] * cols for _ in range(rows)]
                    elif p0 == 1:
                        for rr in range(r):
                            grid[rr] = [" "] * cols
                            rev[rr] = [False] * cols
                        for cc in range(c + 1):
                            grid[r][cc] = " "
                            rev[r][cc] = False
                    else:
                        for cc in range(c, cols):
                            grid[r][cc] = " "
                            rev[r][cc] = False
                        for rr in range(r + 1, rows):
                            grid[rr] = [" "] * cols
                            rev[rr] = [False] * cols
                elif final == "K":
                    if p0 == 2:
                        grid[r] = [" "] * cols
                        rev[r] = [False] * cols
                    elif p0 == 1:
                        for cc in range(c + 1):
                            grid[r][cc] = " "
                            rev[r][cc] = False
                    else:
                        for cc in range(c, cols):
                            grid[r][cc] = " "
                            rev[r][cc] = False
                elif final == "m":
                    for code in (nums or [0]):
                        if code == 0:
                            reverse = False
                        elif code == 7:
                            reverse = True
                        elif code == 27:
                            reverse = False
                i = j + 1
                continue
            elif i + 1 < n and data[i + 1] == ord("]"):  # OSC ... BEL/ST
                j = i + 2
                while j < n and data[j] not in (0x07, 0x1B):
                    j += 1
                if j < n and data[j] == 0x1B:
                    j += 1
                i = j + 1
                continue
            else:
                i += 2
                continue
        elif b == 0x0D:  # CR
            c = 0
        elif b == 0x0A:  # LF
            if r == rows - 1:
                grid.pop(0)
                rev.pop(0)
                grid.append([" "] * cols)
                rev.append([False] * cols)
            else:
                r += 1
        elif b == 0x08:  # BS
            c = clampc(c - 1)
        elif b == 0x09:  # TAB
            c = clampc((c // 8 + 1) * 8)
        elif b >= 0x20:
            try:
                ch = bytes([b]).decode("utf-8")
            except UnicodeDecodeError:
                # collect a utf-8 multibyte
                k = i + 1
                while k < n and (data[k] & 0xC0) == 0x80:
                    k += 1
                try:
                    ch = data[i:k].decode("utf-8")
                except UnicodeDecodeError:
                    ch = "?"
                grid[r][c] = ch
                rev[r][c] = reverse
                c = clampc(c + 1)
                i = k
                continue
            grid[r][c] = ch
            rev[r][c] = reverse
            c = clampc(c + 1)
        i += 1

    text = ["".join(row).rstrip() for row in grid]
    revflag = [any(rev[rr][cc] and grid[rr][cc] != " " for cc in range(cols)) for rr in range(rows)]
    return text, revflag, (r, c)


def cmd_screen(a: argparse.Namespace) -> int:
    p = paths(a.run)
    try:
        with open(p["log"], "rb") as f:
            data = f.read()
    except FileNotFoundError:
        print("[screen] no log yet")
        return 1
    text, revflag, (cr, cc) = render_screen(data)
    print(f"---- rendered screen (cursor at row {cr}, col {cc}) ----")
    for idx, line in enumerate(text):
        if not line and not (idx == cr):
            continue
        mark = ">" if idx == cr else " "
        hl = " [HL]" if revflag[idx] else ""
        print(f"{mark}{idx:>2}| {line}{hl}")
    pid = read_pid(p)
    print(f"---- daemon {'alive' if alive(pid) else 'DEAD'} ----")
    return 0


def cmd_status(a: argparse.Namespace) -> int:
    p = paths(a.run)
    pid = read_pid(p)
    print(f"run dir : {p['dir']}")
    print(f"daemon  : {'ALIVE' if alive(pid) else 'dead'} (pid={pid})")
    print(f"log     : {p['log']} "
          f"({os.path.getsize(p['log']) if os.path.exists(p['log']) else 0} bytes)")
    if os.path.exists(p["exit"]):
        with open(p["exit"]) as f:
            print(f"child   : exited status={f.read().strip()}")
    return 0


# ---------------------------------------------------------------------------
# keepalive daemon (defeat koko idle recycling on the interactive channel)
# ---------------------------------------------------------------------------
def run_keepalive_daemon(rundir: str, interval: int) -> None:
    """Detached daemon: inject Ctrl-L into the session FIFO every `interval` s.

    Ctrl-L (0x0c, form-feed) only redraws the current screen — harmless while the
    session sits *idle* at the koko asset menu or on the target shell — but it is
    real traffic on the *interactive* channel, which is what koko watches to
    decide idleness (sftp/scp data traffic does NOT count). Exits on its own when
    the session dies or a keepalive.stop flag appears.

    NOT harmless mid-input: an injection landing between the keys of a multi-key
    sequence (`:1` in the asset menu, vim commands, interactive confirms) splits
    that sequence and the command silently fails. Stop keepalive while driving a
    TUI, restart it once back at a shell prompt. See SKILL §6/§7.
    """
    p = paths(rundir)
    _daemonize()
    with open(p["ka_pid"], "w") as f:
        f.write(str(os.getpid()))
    try:
        while True:
            if os.path.exists(p["ka_stop"]) or os.path.exists(p["exit"]):
                break
            if not alive(read_pid(p)):
                break
            try:
                # session daemon holds the fifo O_RDWR, so a writer always opens
                fd = os.open(p["fifo"], os.O_WRONLY | os.O_NONBLOCK)
                try:
                    os.write(fd, KEYS["ctrl-l"])
                finally:
                    os.close(fd)
            except OSError:
                pass
            for _ in range(max(1, interval)):
                if os.path.exists(p["ka_stop"]):
                    break
                time.sleep(1)
    finally:
        for f in (p["ka_pid"], p["ka_stop"]):
            try:
                os.remove(f)
            except OSError:
                pass


def cmd_keepalive(a: argparse.Namespace) -> int:
    p = paths(a.run)
    if not alive(read_pid(p)):
        print("[keepalive] no live session (daemon not running). run `start` first.")
        return 1
    if alive(read_ka_pid(p)):
        print(f"[keepalive] already running (pid {read_ka_pid(p)}) at {p['dir']}")
        return 0
    try:
        os.remove(p["ka_stop"])  # clear any stale stop flag
    except OSError:
        pass
    child = os.fork()
    if child == 0:
        run_keepalive_daemon(a.run, a.interval)
        os._exit(0)
    for _ in range(50):
        if alive(read_ka_pid(p)):
            break
        time.sleep(0.05)
    kp = read_ka_pid(p)
    ok = alive(kp)
    print(f"[keepalive] {'started' if ok else 'FAILED'} pid={kp} interval={a.interval}s "
          f"(injects Ctrl-L to defeat koko idle recycling)")
    return 0 if ok else 1


def cmd_keepalive_stop(a: argparse.Namespace) -> int:
    p = paths(a.run)
    kp = read_ka_pid(p)
    if not alive(kp):
        print("[keepalive] not running")
        return 0
    open(p["ka_stop"], "w").close()  # graceful stop flag
    time.sleep(1.3)
    if alive(kp):
        try:
            os.kill(kp, signal.SIGTERM)
        except OSError:
            pass
    print(f"[keepalive] stopped pid={kp}")
    return 0


def cmd_stop(a: argparse.Namespace) -> int:
    p = paths(a.run)
    # tear down the keepalive daemon first (it is tied to this session)
    kp = read_ka_pid(p)
    if alive(kp):
        try:
            os.kill(kp, signal.SIGTERM)
        except OSError:
            pass
    pid = read_pid(p)
    if not alive(pid):
        print("[stop] no live daemon")
        return 0
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    time.sleep(0.3)
    if alive(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    print(f"[stop] daemon {pid} terminated")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", default="./_session", help="session run dir")
    sub = ap.add_subparsers(dest="action", required=True)

    s = sub.add_parser("start")
    s.add_argument("--cmd", required=True)
    s.add_argument("--rows", type=int, default=50)
    s.add_argument("--cols", type=int, default=200)
    s.set_defaults(fn=cmd_start)

    s = sub.add_parser("send")
    s.add_argument("text")
    s.add_argument("--enter", action="store_true")
    s.set_defaults(fn=cmd_send)

    s = sub.add_parser("key")
    s.add_argument("names")
    s.set_defaults(fn=cmd_key)

    s = sub.add_parser("read")
    s.add_argument("--tail", type=int, default=0)
    s.add_argument("--raw", action="store_true")
    s.set_defaults(fn=cmd_read)

    s = sub.add_parser("wait")
    s.add_argument("pattern")
    s.add_argument("--timeout", type=float, default=20.0)
    s.add_argument("--raw", action="store_true")
    s.set_defaults(fn=cmd_wait)

    s = sub.add_parser("screen")
    s.set_defaults(fn=cmd_screen)

    s = sub.add_parser("status")
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("stop")
    s.set_defaults(fn=cmd_stop)

    s = sub.add_parser("keepalive")
    s.add_argument("--interval", type=int, default=60,
                   help="seconds between Ctrl-L injections (koko idle window ~5-6 min)")
    s.set_defaults(fn=cmd_keepalive)

    s = sub.add_parser("keepalive-stop")
    s.set_defaults(fn=cmd_keepalive_stop)

    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
