#!/usr/bin/env python3
"""Aliyun Bastion Host orchestrator for AQH cloud ops.

Encodes the *validated* connect recipe on top of the generic persistent PTY
driver ([[bastion_session.py]]):

    login  -> ssh to bastion, stop at the MFA prompt (ask the user for a code)
    mfa    -> feed the MFA code, drive the curses asset menu, land on the shell
    run    -> execute one command on the target host, return its clean stdout+rc
    screen -> render the current terminal screen (curses-aware)
    read / send / key / status / logout -> low-level passthrough

Why a persistent daemon: the bastion is interactive (MFA + a vim-like asset
menu). A one-shot `ssh host cmd` cannot express that. The driver keeps the ssh
session alive in a local pty owned by a detached daemon, so the agent can send
commands and read output across *many* independent tool calls while the same
connection stays active — exactly what remote ops needs.

Config source: config/auto_compute.yaml#aliyuncs.remotes.<remote>.ssh
Session run dir (non-persistent, gitignored): logs/bastion/<remote>/
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
from bastion_session import (  # noqa: E402  (local sibling module)
    KEYS,
    alive,
    clean,
    paths,
    read_pid,
    render_screen,
)

ROOT = _HERE.parents[4]  # scripts -> aliyuncs -> compute -> skills -> agent -> ROOT
CONFIG = ROOT / "config" / "auto_compute.yaml"

# split-string sentinel: the full token never appears in the *typed* command
# (there is a "" seam), only in the command's OUTPUT — so waiting on it can
# never match the echoed command line.
_EOC = "__AQH_EOC__"
_EOC_EMIT = 'echo "__AQH""_EOC__$?"'
_EOC_RE = re.compile(r"__AQH_EOC__(\d+)")
_SHELL_RE = r"\][#$]\s*$|Welcome to Alibaba|Last login:"


# --------------------------------------------------------------------------- #
# config + run dir
# --------------------------------------------------------------------------- #
def load_remote(remote: str) -> dict:
    import yaml

    with open(CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    node = (((cfg.get("aliyuncs") or {}).get("remotes") or {}).get(remote) or {})
    ssh = node.get("ssh") or {}
    if not ssh.get("host"):
        raise SystemExit(f"[bastion] no ssh config for aliyuncs.remotes.{remote} in {CONFIG}")
    return ssh


def default_rundir(remote: str) -> str:
    return str(ROOT / "logs" / "bastion" / remote)


def _write_fifo(rundir: str, data: bytes) -> None:
    p = paths(rundir)
    if not alive(read_pid(p)):
        raise SystemExit("[bastion] no live session — run `login` first")
    with open(p["fifo"], "wb") as f:
        f.write(data)


def _log_size(rundir: str) -> int:
    lp = paths(rundir)["log"]
    return os.path.getsize(lp) if os.path.exists(lp) else 0


def _read_new(rundir: str, offset: int, raw: bool = False) -> str:
    lp = paths(rundir)["log"]
    try:
        with open(lp, "rb") as f:
            f.seek(offset)
            data = f.read()
    except FileNotFoundError:
        return ""
    return data.decode("utf-8", "replace") if raw else clean(data)


def _wait(rundir: str, pattern: str, timeout: float, since: int = 0) -> re.Match | None:
    pat = re.compile(pattern)
    deadline = time.time() + timeout
    while time.time() < deadline:
        m = pat.search(_read_new(rundir, since))
        if m:
            return m
        p = paths(rundir)
        if os.path.exists(p["exit"]):
            return None
        time.sleep(0.3)
    return None


# --------------------------------------------------------------------------- #
# high-level ops
# --------------------------------------------------------------------------- #
def cmd_login(a: argparse.Namespace) -> int:
    ssh = load_remote(a.remote)
    rundir = a.run or default_rundir(a.remote)
    os.makedirs(os.path.dirname(rundir), exist_ok=True)
    host, port, user = ssh["host"], ssh.get("port", 22), ssh.get("user", "root")
    # EnableEscapeCommandline: OpenSSH >=9.2 默认禁用 ~C, 打开以支持运行中动态加 -L 端口转发 (web 隧道验证/接入)
    ssh_cmd = (
        f"ssh -p {port} -o StrictHostKeyChecking=accept-new -o ConnectTimeout=20 "
        f"-o ServerAliveInterval=30 -o EnableEscapeCommandline=yes {user}@{host}"
    )
    # (re)start the session
    os.system(f"{sys.executable} {_HERE/'bastion_session.py'} --run {rundir} stop >/dev/null 2>&1")
    rc = os.system(
        f"{sys.executable} {_HERE/'bastion_session.py'} --run {rundir} start --cmd {_q(ssh_cmd)}"
    )
    if rc != 0:
        return 1
    m = _wait(rundir, r"Mfa Code|Two-Step|Please Input", timeout=25)
    if not m:
        print("[login] did NOT reach MFA prompt in time — check `screen`")
        return 1
    print(f"[login] session live at {rundir}")
    print("[login] >>> MFA prompt is up. Ask the user for the current code, then run:")
    print(f"[login]        bastion.py mfa <CODE> --remote {a.remote}")
    return 0


def cmd_mfa(a: argparse.Namespace) -> int:
    load_remote(a.remote)
    rundir = a.run or default_rundir(a.remote)
    since = _log_size(rundir)
    _write_fifo(rundir, a.code.encode() + b"\r")
    # asset menu
    if not _wait(rundir, r"\[Search\]|NUM +NAME|launch-advisor|instances", timeout=20, since=since):
        print("[mfa] MFA sent but asset menu not detected — check `screen` (code may be wrong/expired)")
        return 1
    print("[mfa] MFA accepted, asset menu is up — selecting asset")
    return _select_asset(rundir, a.line)


def _select_asset(rundir: str, line: int) -> int:
    # validated: `:{line}<Enter>` jumps to that host line and connects.
    since = _log_size(rundir)
    _write_fifo(rundir, f":{line}".encode() + b"\r")
    # the inner bastion->host hop can be slow ("Waiting for connection ...");
    # wait generously for either the shell prompt or that progress marker first.
    if _wait(rundir, _SHELL_RE + r"|Waiting for connection", timeout=15, since=since):
        if _wait(rundir, _SHELL_RE, timeout=25, since=since):
            print(f"[select] landed on target host shell (asset line {line})")
            return 0
    # nothing happened -> jump may have only moved the cursor (multi-asset menu);
    # a single Enter connects. Only reached when NO connection was in progress.
    _write_fifo(rundir, b"\r")
    if _wait(rundir, _SHELL_RE, timeout=25, since=since):
        print(f"[select] landed on target host shell (asset line {line})")
        return 0
    print(f"[select] jumped to line {line} but no shell prompt — check `screen`")
    return 1


def cmd_run(a: argparse.Namespace) -> int:
    rundir = a.run or default_rundir(a.remote)
    since = _log_size(rundir)
    payload = f"{a.command}; {_EOC_EMIT}".encode() + b"\r"
    _write_fifo(rundir, payload)
    _wait(rundir, r"__AQH_EOC__\d+", timeout=a.timeout, since=since)
    new = _read_new(rundir, since)
    sm = _EOC_RE.search(new)
    if not sm:
        print(f"[run] TIMEOUT after {a.timeout}s (no completion sentinel). Partial output:\n")
        print(new[-2000:])
        return 124
    rc = int(sm.group(1))
    body = new[: sm.start()]
    lines = body.split("\n")
    # drop the echoed command line (first) and any trailing empty line
    out = "\n".join(lines[1:]).rstrip("\n")
    sys.stdout.write(out + ("\n" if out and not out.endswith("\n") else ""))
    print(f"\n[run] exit={rc}")
    return 0 if rc == 0 else rc


def cmd_screen(a: argparse.Namespace) -> int:
    rundir = a.run or default_rundir(a.remote)
    lp = paths(rundir)["log"]
    if not os.path.exists(lp):
        print("[screen] no session log")
        return 1
    with open(lp, "rb") as f:
        text, revflag, (cr, cc) = render_screen(f.read())
    print(f"---- screen (cursor row {cr} col {cc}) ----")
    for idx, ln in enumerate(text):
        if not ln and idx != cr:
            continue
        mark = ">" if idx == cr else " "
        hl = " [HL]" if revflag[idx] else ""
        print(f"{mark}{idx:>2}| {ln}{hl}")
    return 0


def cmd_read(a: argparse.Namespace) -> int:
    rundir = a.run or default_rundir(a.remote)
    text = _read_new(rundir, 0, raw=a.raw)
    if a.tail:
        text = "\n".join(text.splitlines()[-a.tail:])
    sys.stdout.write(text + "\n")
    return 0


def cmd_send(a: argparse.Namespace) -> int:
    rundir = a.run or default_rundir(a.remote)
    _write_fifo(rundir, a.text.encode() + (b"\r" if a.enter else b""))
    print(f"[send] {len(a.text)} chars{' +CR' if a.enter else ''}")
    return 0


def cmd_key(a: argparse.Namespace) -> int:
    rundir = a.run or default_rundir(a.remote)
    seq = b""
    for name in a.names.split(","):
        name = name.strip().lower()
        if name not in KEYS:
            raise SystemExit(f"[key] unknown key {name}; known: {', '.join(sorted(KEYS))}")
        seq += KEYS[name]
    _write_fifo(rundir, seq)
    print(f"[key] {a.names}")
    return 0


def cmd_status(a: argparse.Namespace) -> int:
    rundir = a.run or default_rundir(a.remote)
    p = paths(rundir)
    pid = read_pid(p)
    print(f"remote  : {a.remote}")
    print(f"run dir : {rundir}")
    print(f"session : {'ALIVE' if alive(pid) else 'dead'} (daemon pid={pid})")
    if os.path.exists(p["exit"]):
        with open(p["exit"]) as f:
            print(f"child   : exited status={f.read().strip()}")
    return 0


def cmd_logout(a: argparse.Namespace) -> int:
    rundir = a.run or default_rundir(a.remote)
    # try a graceful logout from the target shell + bastion, then kill daemon
    p = paths(rundir)
    if alive(read_pid(p)):
        try:
            _write_fifo(rundir, b"exit\r")
            time.sleep(0.5)
            _write_fifo(rundir, b"exit\r")
            time.sleep(0.5)
        except SystemExit:
            pass
    os.system(f"{sys.executable} {_HERE/'bastion_session.py'} --run {rundir} stop")
    return 0


def _q(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def main() -> int:
    # --remote/--run live on a shared parent so they work AFTER the subcommand
    # (e.g. `bastion.py login --remote panyue`), matching the SKILL examples.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--remote", default="panyue", help="aliyuncs.remotes.<remote> key")
    common.add_argument("--run", default="", help="override session run dir")

    ap = argparse.ArgumentParser(description=__doc__, parents=[common])
    sub = ap.add_subparsers(dest="action", required=True)

    sub.add_parser("login", parents=[common]).set_defaults(fn=cmd_login)

    s = sub.add_parser("mfa", parents=[common])
    s.add_argument("code")
    s.add_argument("--line", type=int, default=1, help="asset menu line to connect")
    s.set_defaults(fn=cmd_mfa)

    s = sub.add_parser("run", parents=[common])
    s.add_argument("command")
    s.add_argument("--timeout", type=float, default=60.0)
    s.set_defaults(fn=cmd_run)

    sub.add_parser("screen", parents=[common]).set_defaults(fn=cmd_screen)

    s = sub.add_parser("read", parents=[common])
    s.add_argument("--tail", type=int, default=0)
    s.add_argument("--raw", action="store_true")
    s.set_defaults(fn=cmd_read)

    s = sub.add_parser("send", parents=[common])
    s.add_argument("text")
    s.add_argument("--enter", action="store_true")
    s.set_defaults(fn=cmd_send)

    s = sub.add_parser("key", parents=[common])
    s.add_argument("names")
    s.set_defaults(fn=cmd_key)

    sub.add_parser("status", parents=[common]).set_defaults(fn=cmd_status)
    sub.add_parser("logout", parents=[common]).set_defaults(fn=cmd_logout)

    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
