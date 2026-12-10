#!/usr/bin/env python3
"""Aliyun Bastion Host orchestrator for AQH cloud ops — 长连接版。

一次认证 (堡垒机密码 + MFA), 之后跨任意多次工具调用 / 多个任务复用, 不再重输:

    connect -> 幂等入口 (login 是它的别名)。按当前状态只做必要的事:
               已在目标机 shell        -> 直接返回 CONNECTED
               掉回 koko 资产菜单      -> 自动重新选机 (不要认证)
               会话没了但主连接还在    -> 借 ControlMaster 开新会话 -> 选机 (不要认证)
               全断了                  -> 拉起新 ssh, 停在 password / MFA 提示符, 退出码告诉
                                          调用方该向用户要什么
    auth    -> 送当前提示符要的东西 (堡垒机密码或 MFA 码; mfa 是它的别名), 自动推进:
               密码 -> 等 MFA 提示符; MFA -> 资产菜单 -> 选机 -> 落 shell -> 开 keepalive
    run     -> 在目标机执行一条命令, 回收干净 stdout + 退出码 (掉回菜单先自动选机)
    status  -> 各层状态 + 一行结论 (CONNECTED / MENU / RECONNECTABLE / NEED_PASSWORD /
               NEED_MFA / BUSY / DOWN)
    select / screen / read / send / key / keepalive / keepalive-stop / logout

长连接靠三层:
  1. bastion_session 守护进程把 ssh 持在本地 pty 里, 跨工具调用存活;
  2. keepalive 守护进程每 60s 向交互通道注入 Ctrl-L, 防 koko 空闲回收 (落到 shell 即自动开,
     选机时自动关 —— Ctrl-L 会插进菜单按键序列中间);
  3. ssh ControlMaster + ControlPersist: 认证过的 TCP 连接由后台 master 进程持有。交互会话
     掉了 (守护进程被杀 / 在菜单里误退出) 时 connect 复用它开新会话; scp/sftp/rsync 加
     `-o ControlPath=<status 打印的路径>` 也能复用, 都不再认证。

断开 (需要重新密码 + MFA) 只发生在: WSL 关闭 / Windows 睡眠或断网超过 ~2 分钟 / logout。

共享包配置：根目录 config.json，仅包含连接地址与本人账号，不含凭据。
会话目录：/tmp/aqh-team-access/<remote>/，与个人原有技能的会话隔离。
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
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
    read_ka_pid,
    read_pid,
    render_screen,
)

ROOT = _HERE.parents[2] if len(_HERE.parents) > 2 else _HERE.parent
from share_config import load_config, read_secret

# split-string sentinel: the full token never appears in the *typed* command
# (there is a "" seam), only in the command's OUTPUT — so waiting on it can
# never match the echoed command line.
_EOC = "__AQH_EOC__"
_EOC_EMIT = 'echo "__AQH""_EOC__$?"'
_EOC_ECHOED = '__AQH""_EOC__'
_EOC_RE = re.compile(r"__AQH_EOC__(\d+)")
# 链路偶发整段吞掉命令正文, 远端只回显 `; echo 哨兵` (提示符在发送前已入日志, 故新输出以分号开头)
# -> bash 语法错误, 什么都没执行, 可安全重发
_DROPPED_RE = re.compile(r"(?:\A|[#$] )\s*; echo \"__AQH\"\"_EOC__\$\?\"")
ECHO_WAIT = 6  # 发出命令后等回显的秒数, 超时视为卡在链路里
_SHELL_RE = r"\][#$]\s*$|Welcome to Alibaba|Last login:"

# 状态判定 (作用于清洗后的会话尾部)
_PROMPT_LINE = re.compile(r"\w@[\w.-]+.*[#$]$")          # [root@iZuf6... ~]#  /  u@h:~$
_PASS_LINE = re.compile(r"password:$", re.I)
_MFA_RE = re.compile(r"Mfa Code|Two-Step|Please Input|[Vv]erification [Cc]ode|验证码")
_MENU_RE = re.compile(r'\[Search\]|NUM\s+NAME|Quit: Use ":q')
_DEAD_RE = re.compile(r"userauth timeout|Connection closed|Connection reset|Broken pipe", re.I)
_IP_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")

KA_INTERVAL = 60          # keepalive 注入间隔 (koko 空闲回收窗口 ~5-6 min)
PROMPT_FRESH = 100        # password/MFA 提示符超过这么多秒视为过期 (koko 认证超时 ~120s)
TAIL = 256 * 1024         # 判状态 / 渲染屏幕只看会话日志尾部
CM_DIR = "/tmp/aqh-team-cm"    # 共享包独立的 ControlMaster 目录，必须落在原生文件系统

RC_OK, RC_ERR, RC_PASSWORD, RC_MFA, RC_BUSY = 0, 1, 3, 4, 5


# --------------------------------------------------------------------------- #
# config + run dir + ssh
# --------------------------------------------------------------------------- #
def load_remote(remote: str) -> dict:
    ssh = dict(load_config().get("bastion") or {})
    if not ssh.get("host") or not ssh.get("user"):
        raise SystemExit("[bastion] 请先复制 config.example.json 为 config.json，填写本人堡垒机账号")
    return ssh


def default_rundir(remote: str) -> str:
    return f"/tmp/aqh-team-access/{remote}"


def control_path(remote: str) -> str:
    return f"{CM_DIR}/{remote}.sock"


def _target(ssh: dict) -> list[str]:
    return ["-p", str(ssh.get("port", 22)), f"{ssh.get('user', 'root')}@{ssh['host']}"]


def _ssh_cmd(ssh: dict, remote: str) -> str:
    # AQH_BASTION_SSH: 整条替换 ssh 命令 (离线测试 / 特殊网络); 正常不设
    override = os.environ.get("AQH_BASTION_SSH", "").strip()
    if override:
        return override
    port, user, host = ssh.get("port", 60022), ssh["user"], ssh["host"]
    alias = f"-o HostKeyAlias={host} " if ssh.get("ip") else ""
    host = ssh.get("ip") or host
    return (
        f"ssh -p {port} -o StrictHostKeyChecking=accept-new -o ConnectTimeout=20 "
        f"-o ServerAliveInterval=30 -o ServerAliveCountMax=4 "
        f"-o ControlMaster=auto -o ControlPath={control_path(remote)} -o ControlPersist=yes "
        f"{alias}{user}@{host}"
    )


def _mux(ssh: dict, remote: str, op: str) -> bool:
    cp = control_path(remote)
    if not os.path.exists(cp):
        return False
    try:
        r = subprocess.run(["ssh", "-O", op, "-o", f"ControlPath={cp}", *_target(ssh)],
                           capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def master_alive(ssh: dict, remote: str) -> bool:
    """后台 ssh master (已认证的 TCP 连接) 是否还在。"""
    return _mux(ssh, remote, "check")


def _session(rundir: str, *args: str, quiet: bool = False) -> int:
    out = subprocess.DEVNULL if quiet else None
    return subprocess.run(
        [sys.executable, str(_HERE / "bastion_session.py"), "--run", rundir, *args],
        stdout=out, stderr=out,
    ).returncode


def _ka_on(rundir: str) -> None:
    p = paths(rundir)
    legacy = os.path.join(p["dir"], "keepalive.sh")
    if os.path.exists(legacy):
        # 旧版 Windows wrapper 的 echo 心跳 (共用 keepalive.pid): 换成 Ctrl-L 保活
        _session(rundir, "keepalive-stop", quiet=True)
        os.remove(legacy)
    if not alive(read_ka_pid(p)):
        _session(rundir, "keepalive", "--interval", str(KA_INTERVAL))


def _ka_off(rundir: str) -> None:
    if alive(read_ka_pid(paths(rundir))):
        _session(rundir, "keepalive-stop", quiet=True)


# --------------------------------------------------------------------------- #
# session log helpers (bput.py 也在用 _log_size/_write_fifo/_wait/_read_new)
# --------------------------------------------------------------------------- #
def _write_fifo(rundir: str, data: bytes) -> None:
    p = paths(rundir)
    if not alive(read_pid(p)):
        raise SystemExit("[bastion] no live session — run `connect` first")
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


def _tail(rundir: str, n: int = TAIL) -> bytes:
    try:
        with open(paths(rundir)["log"], "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - n))
            return f.read()
    except FileNotFoundError:
        return b""


def _since_clear(data: bytes) -> bytes:
    """从最后一次清屏开始 (curses 重绘 / bash Ctrl-L 都会清屏), 渲染更快更准。"""
    k = max(data.rfind(b"\x1b[2J"), data.rfind(b"\x1b[H\x1b[J"))
    return data[k:] if k > 0 else data


def _last_lines(text: str, k: int) -> list[str]:
    return [ln.rstrip() for ln in text.split("\n") if ln.strip()][-k:]


def session_state(rundir: str) -> tuple[str, str]:
    """-> (state, 光标所在行)。state: down / stale / password / mfa / shell / menu / busy。

    以会话输出为准, 不以守护进程 pid 为准 (pid 活着而远端早已超时的「假活」见 SKILL §7)。
    """
    p = paths(rundir)
    if not alive(read_pid(p)) or os.path.exists(p["exit"]):
        return "down", ""
    data = _tail(rundir)
    lines = _last_lines(clean(data), 3)
    last = lines[-1] if lines else ""
    if _PROMPT_LINE.search(last):
        return "shell", last
    if _PASS_LINE.search(last) or any(_MFA_RE.search(ln) for ln in lines[-2:]):
        age = time.time() - os.path.getmtime(p["log"])
        if age > PROMPT_FRESH:
            return "stale", last
        return ("password" if _PASS_LINE.search(last) else "mfa"), last
    if any(_DEAD_RE.search(ln) for ln in lines[-2:]):
        return "stale", last
    if _MENU_RE.search(clean(_since_clear(data))):
        return "menu", last
    return "busy", last


def _wait_state(rundir: str, want: tuple[str, ...], timeout: float) -> str:
    deadline = time.time() + timeout
    st = "busy"
    while time.time() < deadline:
        st, _ = session_state(rundir)
        if st in want or st in ("down", "stale"):
            return st
        time.sleep(0.5)
    return st


def _print_tail(rundir: str, n: int = 12) -> None:
    for ln in _last_lines(_read_new(rundir, max(0, _log_size(rundir) - 8192)), n):
        print(f"    | {ln}")


# --------------------------------------------------------------------------- #
# asset menu
# --------------------------------------------------------------------------- #
def _menu_view(rundir: str) -> tuple[list[str], list[bool]]:
    text, rev, _ = render_screen(_since_clear(_tail(rundir)))
    return text, rev


def _select_asset(rundir: str, line: int) -> int:
    """j/k 逐行移动高亮到第 `line` 台资产 (每步 Ctrl-L 重绘 + 渲染核对), 再 Enter。

    不用 `:N` 跳转: 多资产时它只移动不连接, 半途残留的冒号命令模式还会吞掉后续按键。
    不输数字: 数字进 [Search] 搜索框。调用前必须已关 keepalive。
    """
    if line is None or line < 1:
        print("[select] 已在资产菜单。先 screen 核对资产及目标登录账号，再 select --line N；不自动选择首行")
        return RC_ERR
    target = ""
    for _ in range(16):
        _write_fifo(rundir, KEYS["ctrl-l"])
        time.sleep(0.8)
        text, rev = _menu_view(rundir)
        rows = [t for t in text if t.strip()]
        if rows and rows[-1].lstrip().startswith(":"):
            _write_fifo(rundir, b"\r")  # 冒号命令模式残留: 只有提交空命令能退出
            time.sleep(0.8)
            continue
        assets = [i for i, t in enumerate(text) if _IP_RE.search(t)]
        if len(assets) < line:
            _write_fifo(rundir, b"j")
            time.sleep(0.5)
            continue
        tgt = assets[line - 1]
        target = " ".join(text[tgt].split())
        hl = [i for i in assets if rev[i]]
        if hl and hl[0] == tgt:
            break
        _write_fifo(rundir, b"k" if hl and hl[0] > tgt else b"j")
        time.sleep(0.5)
    else:
        print(f"[select] 没能把高亮移到第 {line} 台资产 — 用 `screen` 查看")
        return RC_ERR
    print(f"[select] 连接资产: {target}")
    _write_fifo(rundir, b"\r")
    st = _wait_state(rundir, ("shell",), timeout=45)
    if st == "shell":
        return RC_OK
    print("[select] 45s 内没见到目标机 shell 提示符。目标机不可达时会掉进 clone 视图 "
          "(`key enter` 回菜单), 失败原因看下面的会话尾部:")
    _print_tail(rundir)
    return RC_ERR


def _select_and_finish(rundir: str, line: int) -> int:
    _ka_off(rundir)
    rc = _select_asset(rundir, line)
    if rc == RC_OK:
        _ka_on(rundir)
        print("[connect] CONNECTED — 已在目标机 shell, keepalive 已开; 之后直接 run, 不需要再认证")
    return rc


def _need(st: str) -> int:
    if st == "password":
        print("[connect] NEED_PASSWORD — 停在堡垒机密码提示符 (约 2 分钟内有效)。"
              "由本人交互终端执行 access.py ecs auth 安全输入密码，不写进命令参数")
        return RC_PASSWORD
    print("[connect] NEED_MFA — 停在 MFA 提示符 (SMS/Email 验证码此刻才下发, 约 2 分钟内有效)。"
          "由本人交互终端执行 access.py ecs auth 输入当前验证码，不写进命令参数")
    return RC_MFA


# --------------------------------------------------------------------------- #
# high-level ops
# --------------------------------------------------------------------------- #
def cmd_connect(a: argparse.Namespace) -> int:
    ssh = load_remote(a.remote)
    rundir = a.run or default_rundir(a.remote)
    st, last = session_state(rundir)
    if a.fresh and st != "down":
        print("[connect] --fresh: 丢弃现有会话与主连接")
        _ka_off(rundir)
        _session(rundir, "stop", quiet=True)
        _mux(ssh, a.remote, "exit")
        st = "down"
    if st == "shell":
        _ka_on(rundir)
        print("[connect] CONNECTED — 会话仍在目标机 shell, 无需任何认证")
        return RC_OK
    if st == "menu":
        print("[connect] 会话停在 koko 资产菜单 (目标机 shell 退出或超时), 重新选机, 无需认证")
        return _select_and_finish(rundir, a.line)
    if st in ("password", "mfa"):
        return _need(st)
    if st == "busy":
        print(f"[connect] BUSY — 会话活着, 但不在 shell / 菜单 / 认证提示符: {last!r}")
        print("[connect] 可能有前台程序在跑; 用 `screen` 看, 确认可丢弃再 connect --fresh")
        return RC_BUSY
    if st == "stale":
        print("[connect] 会话已失效 (提示符过期或远端已断开), 重拉 ssh")
    return _spawn(ssh, rundir, a)


def _spawn(ssh: dict, rundir: str, a: argparse.Namespace) -> int:
    _session(rundir, "stop", quiet=True)
    os.makedirs(CM_DIR, mode=0o700, exist_ok=True)
    os.makedirs(os.path.dirname(rundir), exist_ok=True)
    reuse = master_alive(ssh, a.remote)
    if _session(rundir, "start", "--cmd", _ssh_cmd(ssh, a.remote), quiet=True) != 0:
        print(f"[connect] 会话守护进程起不来 (rundir={rundir})")
        return RC_ERR
    print(f"[connect] ssh 已拉起: "
          f"{'复用已认证的主连接, 不需要密码/验证码' if reuse else '新连接, 需要认证'}")
    st = _wait_state(rundir, ("password", "mfa", "menu", "shell"), timeout=30)
    if st == "menu":
        return _select_and_finish(rundir, a.line)
    if st == "shell":
        _ka_on(rundir)
        print("[connect] CONNECTED — 已在目标机 shell, keepalive 已开")
        return RC_OK
    if st in ("password", "mfa"):
        return _need(st)
    print(f"[connect] 30s 内没等到认证提示符或资产菜单 (state={st}), 会话尾部:")
    _print_tail(rundir)
    return RC_ERR


def cmd_auth(a: argparse.Namespace) -> int:
    load_remote(a.remote)
    rundir = a.run or default_rundir(a.remote)
    st, _ = session_state(rundir)
    if st not in ("password", "mfa"):
        print(f"[auth] 会话不在密码/MFA 提示符 (state={st}); 先跑 connect 看需要什么")
        return RC_ERR
    secret = a.secret or read_secret("堡垒机密码" if st == "password" else "当前 MFA 验证码",
                                    "AQH_BASTION_PASSWORD" if st == "password" else "AQH_MFA_CODE")
    since = _log_size(rundir)
    _write_fifo(rundir, secret.encode() + b"\r")
    deadline = time.time() + 30
    while time.time() < deadline:
        time.sleep(0.5)
        new = _read_new(rundir, since)
        now, _ = session_state(rundir)
        if now == "down":
            print("[auth] ssh 已断开 (认证失败 / 超时), 会话尾部:")
            _print_tail(rundir)
            return RC_ERR
        if now == "shell":
            _ka_on(rundir)
            print("[auth] CONNECTED — 已在目标机 shell, keepalive 已开")
            return RC_OK
        if _MENU_RE.search(new):
            time.sleep(1.0)  # 让菜单画完
            print("[auth] 认证通过，进入资产菜单；按本人核对的 --line 选机，未指定则等待")
            return _select_and_finish(rundir, a.line)
        if _PASS_LINE.search(new.rstrip()):
            print("[auth] 又出现密码提示符；请本人核对密码后在交互终端重新 ecs auth，不写进命令参数")
            return RC_PASSWORD
        if _MFA_RE.search(new):
            if st == "password":
                print("[auth] 密码通过。NEED_MFA — 验证码此刻才下发, 向用户要当前验证码, "
                      "由本人交互终端执行 access.py ecs auth 输入，不写进命令参数")
            else:
                print("[auth] 又出现 MFA 提示符 — 验证码错误或已过期, 向用户要新码再 auth")
            return RC_MFA
    print("[auth] 30s 内没有进展, 会话尾部:")
    _print_tail(rundir)
    return RC_ERR


def cmd_select(a: argparse.Namespace) -> int:
    rundir = a.run or default_rundir(a.remote)
    st, _ = session_state(rundir)
    if st != "menu":
        print(f"[select] 会话不在资产菜单 (state={st})")
        return RC_ERR
    return _select_and_finish(rundir, a.line)


def cmd_run(a: argparse.Namespace) -> int:
    rundir = a.run or default_rundir(a.remote)
    st, _ = session_state(rundir)
    if st in ("down", "stale", "password", "mfa"):
        print(f"[run] 会话不可用 (state={st}) — 先 `connect`")
        return RC_ERR
    if st == "menu":
        print("[run] 会话掉回 koko 资产菜单, 先自动重新选机 (不需要认证)")
        if _select_and_finish(rundir, a.line) != RC_OK:
            return RC_ERR
    if a.file:
        a.command = Path(a.file).read_text(encoding="utf-8-sig").strip()
    if not a.command:
        raise SystemExit("[run] 需要命令或 --file 命令文件")
    if "\n" in a.command or len(a.command.encode()) > 3500:
        raise SystemExit("[run] 交互 PTY 仅支持短单行命令；长脚本先 bput 上传，再 run 执行")
    payload = f"{a.command}; {_EOC_EMIT}".encode() + b"\r"
    # 实测偶发: 输入卡在链路里不回显, 直到下一次 keepalive Ctrl-L 才放行, 且放行时正文被吞。
    # 几秒内不见回显就主动 Ctrl-L 放行; 只在确认正文被吞 (远端什么都没执行) 时重发, 见正文回显则照常等。
    head = a.command.strip().split("\n")[0][:16]
    seen = rf"{re.escape(head)}|{_DROPPED_RE.pattern}"
    for attempt in range(3):
        since = _log_size(rundir)
        _write_fifo(rundir, payload)
        if head and not _wait(rundir, seen, timeout=ECHO_WAIT, since=since):
            _write_fifo(rundir, KEYS["ctrl-l"])
            _wait(rundir, seen, timeout=15, since=since)
        _wait(rundir, rf"__AQH_EOC__\d+|{_DROPPED_RE.pattern}", timeout=a.timeout, since=since)
        new = _read_new(rundir, since)
        if not (_DROPPED_RE.search(new) and head) or attempt == 2:
            break
        print("[run] 命令正文在链路上被吞 (远端只收到哨兵, 未执行任何东西), 自动重发")
        time.sleep(1.5)  # 等语法错误和新提示符刷完
    sm = _EOC_RE.search(new)
    if not sm:
        print(f"[run] TIMEOUT after {a.timeout}s (no completion sentinel). Partial output:\n")
        print(new[-2000:])
        return 124
    rc = int(sm.group(1))
    body = new[: sm.start()]
    # 去掉命令回显 (可能因折行占多行): 截到回显里那段拆开的哨兵所在行之后
    k = body.find(_EOC_ECHOED)
    if k >= 0:
        nl = body.find("\n", k)
        body = body[nl + 1:] if nl >= 0 else ""
    else:
        body = "\n".join(body.split("\n")[1:])
    out = body.replace("^L", "").strip("\n")  # keepalive 的 Ctrl-L 在命令运行时被回显成 ^L
    sys.stdout.write(out + ("\n" if out and not out.endswith("\n") else ""))
    print(f"\n[run] exit={rc}")
    return 0 if rc == 0 else rc


def cmd_status(a: argparse.Namespace) -> int:
    ssh = load_remote(a.remote)
    rundir = a.run or default_rundir(a.remote)
    p = paths(rundir)
    pid, kp = read_pid(p), read_ka_pid(p)
    st, last = session_state(rundir)
    master = master_alive(ssh, a.remote)
    print(f"remote    : {a.remote}")
    print(f"run dir   : {rundir}")
    print(f"session   : {'ALIVE' if alive(pid) else 'dead'} (daemon pid={pid})")
    print(f"keepalive : {'ON pid=%s' % kp if alive(kp) else 'off'}")
    print(f"master    : {'ALIVE' if master else 'none'} ({control_path(a.remote)})")
    print(f"screen    : {st}  {last[-100:]!r}")
    verdict = {
        "shell": "CONNECTED — 直接 run, 不需要任何认证",
        "menu": "MENU — screen 核对后 select --line N，不需要重新认证",
        "password": "NEED_PASSWORD — 本人交互终端运行 ecs auth 安全输入密码",
        "mfa": "NEED_MFA — 本人交互终端运行 ecs auth 输入当前验证码",
        "busy": "BUSY — 前台有程序在跑或屏幕状态不明, 先 screen",
    }.get(st)
    if verdict is None:
        verdict = ("RECONNECTABLE — connect 借主连接开新会话, 不需要认证" if master
                   else "DOWN — connect 后需要堡垒机密码 + MFA")
    print(f"verdict   : {verdict}")
    return 0


def cmd_screen(a: argparse.Namespace) -> int:
    rundir = a.run or default_rundir(a.remote)
    if not os.path.exists(paths(rundir)["log"]):
        print("[screen] no session log")
        return 1
    text, revflag, (cr, cc) = render_screen(_since_clear(_tail(rundir)))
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


def cmd_logout(a: argparse.Namespace) -> int:
    ssh = load_remote(a.remote)
    rundir = a.run or default_rundir(a.remote)
    # stop keepalive first, then gracefully logout from target shell + bastion
    _ka_off(rundir)
    p = paths(rundir)
    if alive(read_pid(p)):
        try:
            _write_fifo(rundir, b"exit\r")
            time.sleep(0.5)
            _write_fifo(rundir, b"exit\r")
            time.sleep(0.5)
        except SystemExit:
            pass
    _session(rundir, "stop")
    if a.keep_master:
        print("[logout] 保留主连接: 之后 connect 不需要认证 (koko 约 5-6 分钟后会回收空闲连接)")
    elif _mux(ssh, a.remote, "exit"):
        print("[logout] 主连接已关闭; 下次 connect 需要密码 + MFA")
    return 0


def cmd_keepalive(a: argparse.Namespace) -> int:
    rundir = a.run or default_rundir(a.remote)
    return 0 if _session(rundir, "keepalive", "--interval", str(a.interval)) == 0 else 1


def cmd_keepalive_stop(a: argparse.Namespace) -> int:
    rundir = a.run or default_rundir(a.remote)
    _session(rundir, "keepalive-stop")
    return 0


def main() -> int:
    # --remote/--run live on a shared parent so they work AFTER the subcommand
    # (e.g. `bastion.py connect --remote team`), matching the SKILL examples.
    #
    # 陷: parents 复用意味着同名选项在全局和子解析器里各声明一次, 而子解析器的默认值会
    # **覆盖**已在全局位置解析到的值。所以 `bastion.py --run /tmp/x run 'cmd'` 会把 a.run 清成
    # 空串 → 回落 default_rundir() → 误报 "no live session" (而不是报参数位置错)。
    # 只能写成 `bastion.py run --run /tmp/x 'cmd'`。
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--remote", default="team", help="本地会话名称，不代表远端登录账号")
    common.add_argument("--run", default="", help="override session run dir")
    line = argparse.ArgumentParser(add_help=False)
    line.add_argument("--line", type=int, default=None, help="经 screen 核对后的资产菜单行号")

    ap = argparse.ArgumentParser(description=__doc__, parents=[common],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="action", required=True)

    for name in ("connect", "login"):
        s = sub.add_parser(name, parents=[common, line])
        s.add_argument("--fresh", action="store_true",
                       help="discard the current session AND master, re-authenticate")
        s.set_defaults(fn=cmd_connect)

    for name in ("auth", "mfa"):
        s = sub.add_parser(name, parents=[common, line])
        s.add_argument("secret", nargs="?", help="建议省略，由本人交互终端安全输入当前提示符所需的密码或验证码")
        s.set_defaults(fn=cmd_auth)

    sub.add_parser("select", parents=[common, line]).set_defaults(fn=cmd_select)

    s = sub.add_parser("run", parents=[common, line])
    s.add_argument("command", nargs="?")
    s.add_argument("--file", default="", help="从文件读取短单行命令，避免 PowerShell 引号问题")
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

    s = sub.add_parser("logout", parents=[common])
    s.add_argument("--keep-master", action="store_true",
                   help="close the session but keep the authenticated master connection")
    s.set_defaults(fn=cmd_logout)

    s = sub.add_parser("keepalive", parents=[common])
    s.add_argument("--interval", type=int, default=KA_INTERVAL,
                   help="seconds between Ctrl-L injections (koko idle window ~5-6 min)")
    s.set_defaults(fn=cmd_keepalive)

    sub.add_parser("keepalive-stop", parents=[common]).set_defaults(fn=cmd_keepalive_stop)

    a = ap.parse_args()
    os.umask(0o077)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
