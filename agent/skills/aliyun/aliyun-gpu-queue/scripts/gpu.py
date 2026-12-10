#!/usr/bin/env python3
"""aliyunGPU — 经阿里云堡垒机 → 跳板机 → kubectl exec, 在 ACK 常驻 GPU Pod 上执行命令 (纯 stdlib, 在 WSL 里跑).

  Windows ──wsl.exe──▶ bastion_session 守护进程 (pty⇄ssh) + keepalive (Ctrl-L)
     └─ 堡垒机 (本人账号 + MFA) → koko 选择已授权的资产及目标登录账号
          └─ 前台常驻 aliyunDB/scripts/pgq.py 的 hub (并发执行请求, 每行输出带请求 id)
               └─ 每个 run 是 hub 里的一个子进程:
                    kubectl exec <已核对的Pod> -c openclip -n nffund -- bash -c '<包装>(bash -lc <cmd>)'

与 aliyunDB 共用同一个会话 (默认 rundir /tmp/aqh-team-access/db): 登录一次 (一次 MFA) 之后,
多个窗口可以同时 run / wait / cancel / 查库, 互不干扰 —— 每个请求有随机 id,
只收带自己 id 的输出, 结果文件按 id 命名。

子命令:
  status              会话状态 (down/password/mfa/menu/shell/busy/hub/legacy) + hub 信息
  login [--domain]    重连堡垒机, 送堡垒机密码, 停在 MFA 提示 (会话还活着时拒绝, 免得踢掉别的窗口)
  mfa [CODE]          送 MFA → 选择本人授权资产 → 落 shell → 开 keepalive → 启动 hub
  select              资产匹配不唯一时，修正配置后从已认证菜单继续选机，不重登
  run [opts] -- CMD   在 Pod (默认) 或跳板机 (--host) 上执行 CMD, 结果写 results/run-<id>.txt
  wait ID             继续等一个超时 / --detach 的任务并收齐输出
  cancel ID           中止任务 (Pod 内的进程组 + 跳板机上的 kubectl)
  jobs                hub 上正在跑的任务 (含别的窗口发起的)
  screen              打印当前渲染屏幕 (排障用)
  interrupt           发 Ctrl-C (hub 模式下会杀掉 hub 及所有窗口的任务, 需 --force)
  stop                退出 hub → 离开跳板机 → 关 ssh / keepalive (所有窗口都断开)
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shlex
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
DB_SCRIPTS = os.path.join(os.path.dirname(SKILL), "aliyun-db-readonly", "scripts")
SHARED_SCRIPTS = os.path.join(os.path.dirname(SKILL), "aliyun-access", "scripts")
if os.path.isdir(SHARED_SCRIPTS):
    sys.path.insert(0, SHARED_SCRIPTS)
if os.path.isdir(DB_SCRIPTS):
    sys.path.insert(1, DB_SCRIPTS)
try:
    from share_config import load_config, read_secret
    import bastion_session as bs  # noqa: E402
    import pgq  # noqa: E402
except ModuleNotFoundError as exc:
    raise SystemExit(
        f"[gpu] 缺少同级共享依赖 ({exc.name})；日常 GPU 作业请直接在 quant02 使用 `aqh-gpu` 整卡队列 CLI，"
        "或在完整 aliyun 多技能包下通过 `access.py gpu` 调用。"
    ) from exc

BS = os.path.join(SHARED_SCRIPTS, "bastion_session.py")
RESULTS = os.path.join(SKILL, "results")
DEFAULT_RUN = "/tmp/aqh-team-access/db"  # 仅共享包的 GPU 与数据库共用
MAX_CMD = 32 * 1024  # 请求经 PTY 慢速上行 (约 3 KB/s), 更长的脚本先写到 /lakebase 再执行

CFG = load_config()
BASTION_CFG = CFG.get("bastion") or {}
BASTION_USER = BASTION_CFG.get("user") or ""
BASTION_HOST = BASTION_CFG.get("host") or ""
BASTION_IP = BASTION_CFG.get("ip") or BASTION_HOST
BASTION_PORT = int(BASTION_CFG.get("port", 60022))
ASSET = BASTION_CFG.get("asset") or ""
ASSET_ACCOUNT = BASTION_CFG.get("asset_account") or ""
GPU_CFG = CFG.get("gpu") or {}
POD = GPU_CFG.get("pod") or "nffund-pod-0"
CONTAINER = GPU_CFG.get("container") or "openclip"
NS = GPU_CFG.get("namespace") or "nffund"
DB_CFG = CFG.get("database") or {}
DB_HOST = DB_CFG.get("host") or pgq.DEFAULT_HOST
DB_PORT = int(DB_CFG.get("port", pgq.DEFAULT_PORT))

SHELL_RE = re.compile(r"[\w.-]+@[\w.-]+[^\n]*[#$]\s*$")


def asset_rows(text):
    return [i for i, line in enumerate(text) if ASSET and ASSET in line
            and (not ASSET_ACCOUNT or ASSET_ACCOUNT in line)
            and re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", line)]


def out(msg: str) -> None:
    print(f"[gpu] {msg}", flush=True)


def bsc(run: str, *args: str) -> tuple[int, str]:
    r = subprocess.run([sys.executable, BS, "--run", run, *args],
                       capture_output=True, text=True, errors="replace")
    return r.returncode, r.stdout


def render(run: str) -> tuple[list[str], list[bool], tuple[int, int]]:
    try:
        with open(bs.paths(run)["log"], "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return [], [], (0, 0)
    return bs.render_screen(data)


def print_screen(run: str) -> None:
    text, rev, (cr, _) = render(run)
    for i, line in enumerate(text):
        if line or i == cr:
            print(f"{'>' if i == cr else ' '}{i:>2}| {line}{' [HL]' if rev[i] else ''}")


def hub_state(run: str) -> str:
    return pgq._server_state(pgq._paths(run))


def state(run: str) -> str:
    p = bs.paths(run)
    if not bs.alive(bs.read_pid(p)) or os.path.exists(p["exit"]):
        return "down"
    hs = hub_state(run)
    if hs in ("ready", "starting"):
        return "hub"
    if hs == "legacy":
        return "legacy"
    text, _, (cr, _) = render(run)
    cur = text[cr] if cr < len(text) else ""
    if re.search(r"Mfa Code|Please Input|password:\s*$", cur, re.I):
        if time.time() - os.path.getmtime(p["log"]) > 100:
            return "down"
        return "password" if re.search(r"password:\s*$", cur, re.I) else "mfa"
    if SHELL_RE.search(cur):
        return "shell"
    if asset_rows(text) or any("[Search]" in t or "NUM" in t and "NAME" in t for t in text):
        return "menu"
    return "busy"


def win2wsl(path: str) -> str:
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", path)
    if not m:
        return path
    return f"/mnt/{m.group(1).lower()}/" + m.group(2).replace("\\", "/")


def bastion_password() -> str:
    return read_secret("本人堡垒机密码", "AQH_BASTION_PASSWORD")


def wait_state(run: str, wanted: set[str], timeout: float) -> str:
    deadline = time.time() + timeout
    st = state(run)
    while st not in wanted and time.time() < deadline:
        time.sleep(0.5)
        st = state(run)
    return st


def login_lock(run: str) -> pgq.FileLock:
    os.makedirs(run, exist_ok=True)
    return pgq.FileLock(os.path.join(run, "login.lock"), blocking=False)


# --------------------------------------------------------------------------- #
# 任务记录: <rundir>/jobs/<id>.json, 同一 WSL 下所有窗口共享, 用于 wait / cancel
# --------------------------------------------------------------------------- #
def _rec_path(run: str, rid: str) -> str:
    return os.path.join(run, "jobs", f"{rid}.json")


def save_rec(run: str, rec: dict) -> None:
    os.makedirs(os.path.join(run, "jobs"), exist_ok=True)
    with open(_rec_path(run, rec["id"]), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False)


def load_rec(run: str, rid: str) -> dict | None:
    try:
        with open(_rec_path(run, rid), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def drop_rec(run: str, rid: str) -> None:
    try:
        os.remove(_rec_path(run, rid))
    except OSError:
        pass


def all_recs(run: str) -> list[dict]:
    d = os.path.join(run, "jobs")
    recs = [load_rec(run, n[:-5]) for n in sorted(os.listdir(d)) if n.endswith(".json")] if os.path.isdir(d) else []
    return [r for r in recs if r]


# --------------------------------------------------------------------------- #
def cmd_status(a: argparse.Namespace) -> int:
    p = bs.paths(a.run)
    st = state(a.run)
    ka = bs.alive(bs.read_ka_pid(p))
    nxt = {
        "down": "login；看到 MFA 提示后才由本人终端运行 mfa 输入当前码",
        "password": "先核对提示及是否过期；由本人终端运行 login 完成密码输入",
        "mfa": "本人终端运行 mfa 输入当前验证码；提示过期后先核对 status / screen",
        "menu": "screen 核对资产及目标账号，修正配置后 select；不重登、不重发 MFA",
        "shell": "可以直接 run (首次 run 会自动启动 hub)",
        "busy": "前台被别的命令占着 (旧版 run 还在跑?): screen 查看",
        "hub": "可以直接 run (多个窗口可并发)",
        "legacy": f"跳板机上是旧版串行 pgq server: 先 pgq.py serve --run {a.run} --force 升级为 hub (不需 MFA)",
    }[st]
    out(f"run={a.run} state={st} keepalive={'ON' if ka else 'OFF'}")
    if st == "hub":
        try:
            info = pgq.hub_info(a.run)
            out(f"hub pid={info['pid']} uptime={info['uptime_s']}s requests={info['requests']} "
                f"jobs={info['jobs']} db_auth={info['auth']}")
        except pgq.HubError as exc:
            nxt = f"hub 无回执 ({exc}): screen 查看, 可能被踢回 koko 菜单"
    if st in ("shell", "hub") and not ka:
        nxt += "; keepalive 是 OFF, 先补开: bastion_session.py --run <R> keepalive --interval 60"
    out(f"next: {nxt}")
    return 0


def cmd_login(a: argparse.Namespace) -> int:
    try:
        with login_lock(a.run):
            return _login(a)
    except BlockingIOError:
        out("另一个窗口正在 login / mfa, 等它结束后再 status")
        return 3


def _login(a: argparse.Namespace) -> int:
    run = a.run
    st = state(run)
    if st in ("shell", "busy", "hub", "legacy", "mfa", "menu") and not a.force:
        if st == "mfa":
            out("已停在 MFA 提示 (可能是别的窗口刚 login): 直接向用户要码再 mfa; 提示已超时才加 --force")
        else:
            out(f"会话还活着 (state={st}), 所有窗口共用它, 不重登; 确需重登 (会断开所有窗口) 加 --force")
        return 0
    if not BASTION_USER or not BASTION_HOST or not ASSET:
        out("先在 config.json 填写本人堡垒机账号及已授权的资产名称，不使用作者账号或默认 root")
        return 2
    bsc(run, "stop")
    for rec in all_recs(run):  # 旧会话的任务记录已无意义
        drop_rec(run, rec["id"])
    target = (f"{BASTION_USER}@{BASTION_HOST}" if a.domain
              else f"-o HostKeyAlias={BASTION_HOST} {BASTION_USER}@{BASTION_IP}")
    ssh = (f"ssh -p {BASTION_PORT} -o StrictHostKeyChecking=accept-new -o ConnectTimeout=20 "
           f"-o ServerAliveInterval=30 {target}")
    rc, _ = bsc(run, "start", "--cmd", ssh)
    if rc:
        out("start 失败")
        return 1
    st = wait_state(run, {"password", "mfa", "down"}, 25)
    if st == "password":
        pgq._need_session(pgq._paths(run))
        pgq._write_fifo(pgq._paths(run), bastion_password().encode("utf-8") + b"\r")
        time.sleep(1)
        st = wait_state(run, {"mfa", "password", "down"}, 25)
        if st == "password":
            out("堡垒机密码被拒：请本人核对账号及密码，不自动重试，也不保存到分享包")
            return 1
    if st == "mfa":
        out("已停在 MFA 提示；现在由本人交互终端运行 `mfa` 输入当前验证码（120 秒内，不写进命令参数）")
        return 0
    out(f"没等到 password/MFA 提示 (state={st}), 屏幕:")
    print_screen(run)
    return 1


def cmd_mfa(a: argparse.Namespace) -> int:
    try:
        with login_lock(a.run):
            return _mfa(a)
    except BlockingIOError:
        out("另一个窗口正在 login / mfa, 等它结束后再 status")
        return 3


def _mfa(a: argparse.Namespace) -> int:
    run = a.run
    st = state(run)
    if st != "mfa":
        out(f"当前不在 MFA 提示 (state={st}); 先 status")
        return 1
    bsc(run, "keepalive-stop")
    code = a.code or read_secret("当前 MFA 验证码", "AQH_MFA_CODE")
    pgq._need_session(pgq._paths(run))
    pgq._write_fifo(pgq._paths(run), code.encode("utf-8") + b"\r")
    return select_and_hub(run)


def cmd_select(a):
    try:
        with login_lock(a.run):
            if state(a.run) != "menu":
                out("当前不在资产菜单；先 status / screen，不重发 MFA")
                return 2
            bsc(a.run, "keepalive-stop")
            return select_and_hub(a.run)
    except BlockingIOError:
        out("另一个窗口正在认证或选机，等它结束后再 status")
        return 3


def select_and_hub(run):
    deadline = time.time() + 40
    found = False
    while time.time() < deadline:
        time.sleep(2)
        if not bs.alive(bs.read_pid(bs.paths(run))):
            break
        bsc(run, "key", "ctrl-l")
        time.sleep(1)
        text, _, _ = render(run)
        if asset_rows(text):
            found = True
            break
    if not found:
        out("MFA 后没看到资产菜单 (验证码错 / 已超时?), 屏幕:")
        print_screen(run)
        return 1
    for _ in range(12):
        text, rev, _ = render(run)
        rows = asset_rows(text)
        if len(rows) > 1:
            out("资产匹配不唯一，停止自动选机。核对 screen 后在 config.json 设置 asset_account 或更精确的 asset")
            print_screen(run)
            return 2
        if any(rev[i] for i in rows):
            break
        bsc(run, "send", "j")
        time.sleep(1.2)
        bsc(run, "key", "ctrl-l")
        time.sleep(1)
    else:
        out(f"没能把光标移到 {ASSET}, 屏幕:")
        print_screen(run)
        return 1
    bsc(run, "key", "enter")
    if wait_state(run, {"shell"}, 30) != "shell":
        out("没落到已授权的目标机 shell，屏幕：")
        print_screen(run)
        return 1
    bsc(run, "keepalive", "--interval", "60")
    out("已进已授权的跳板机 shell，keepalive ON；启动 hub ...")
    rc = pgq.ensure_hub(run, host=DB_HOST, port=DB_PORT)
    out("可以 run (多个窗口可并发)" if rc == 0 else "hub 未就绪: screen 查看")
    return rc


# --------------------------------------------------------------------------- #
# run / wait / cancel / jobs
# --------------------------------------------------------------------------- #
def ensure_ready(run: str) -> bool:
    st = state(run)
    if st in ("shell", "hub"):
        return hub_state(run) == "ready" or pgq.ensure_hub(run, host=DB_HOST, port=DB_PORT) == 0
    hint = {
        "legacy": f"跳板机上是旧版串行 pgq server: 先 pgq.py serve --run {run} --force 升级为 hub (不需 MFA)",
        "busy": "前台被别的命令占着: screen 查看",
    }.get(st, "先 status")
    out(f"会话不可用 (state={st}): {hint}")
    return False


def _pod_pidfile(rid: str) -> str:
    return f"/tmp/aqh-job-{rid}.pid"


def wrap_pod(pod: str, container: str, ns: str, rid: str, cmd: str) -> str:
    # 在 Pod 里用 setsid 起新进程组并记下 pid, cancel 时整组 kill (仅断开 kubectl exec 杀不掉 Pod 里的进程)
    f = _pod_pidfile(rid)
    inner = (f"f={f}; S=$(command -v setsid); $S bash -lc {shlex.quote(cmd)} & p=$!; "
             "echo $p > $f; wait $p; rc=$?; rm -f $f; exit $rc")
    return f"kubectl exec {pod} -c {container} -n {ns} -- bash -c {shlex.quote(inner)}"


def pod_kill(pod: str, container: str, ns: str, rid: str) -> str:
    f = _pod_pidfile(rid)
    inner = (f"f={f}; [ -s $f ] || {{ echo 'no pidfile (已结束)'; exit 0; }}; p=$(cat $f); "
             "kill -TERM -- -$p 2>/dev/null || { pkill -TERM -P $p; kill -TERM $p; }; "
             "for i in 1 2 3 4 5; do kill -0 $p 2>/dev/null || break; sleep 1; done; "
             "kill -KILL -- -$p 2>/dev/null; rm -f $f; echo killed pgid=$p")
    return f"kubectl exec {pod} -c {container} -n {ns} -- bash -c {shlex.quote(inner)}"


def follow(run: str, rid: str, offset: int, wait_s: float, ack_s: float | None = None,
           until_started: bool = False) -> dict:
    """从 out.log 的 offset 起收集任务 rid 的输出。status: done / timeout / started。"""
    p = pgq._paths(run)
    tail = pgq.LogTail(p["log"], offset)
    res = {"status": "timeout", "rc": None, "chunks": {}, "fail": None, "pid": None}
    t0, acked = time.time(), ack_s is None
    while True:
        for tag, obj in tail.lines():
            if tag == pgq.MARK_EXIT:
                raise pgq.HubError(f"[gpu] hub 已退出 ({json.dumps(obj)}), 任务 {rid} 的输出已无法收取"
                                   " (Pod 里的进程可能还在, 用 run -- 'ps -eo pid,etime,cmd' 查)")
            if not isinstance(obj, dict) or obj.get("id") != rid:
                continue
            d = obj.get("d") or {}
            if tag == pgq.BEGIN_TAG:
                acked = True
            elif tag == "JOB":
                res["pid"] = d.get("pid")
                if until_started:
                    res["status"] = "started"
                    return res
            elif tag == "OUT":
                res["chunks"][d["s"]] = base64.b64decode(d["b"])
            elif tag == "FAIL":
                res["fail"] = d.get("error")
            elif tag == pgq.END_TAG:
                res["status"], res["rc"] = "done", obj.get("rc")
                return res
        if os.path.exists(p["exit"]) or not pgq._pid_alive(p["pid"]):
            raise pgq.HubError("[gpu] 会话在执行中断开了 → status 后重新登录")
        if not acked and time.time() - t0 > ack_s:
            raise pgq.HubError(f"[gpu] {ack_s:.0f}s 内 hub 无回执: screen 查看 (可能被踢回 koko 菜单 / hub 已死)")
        if time.time() - t0 > wait_s:
            return res
        time.sleep(0.3)


def finish(a: argparse.Namespace, rec: dict, res: dict) -> int:
    elapsed = time.time() - rec["started"]
    chunks = res["chunks"]
    body = b"".join(chunks[k] for k in sorted(chunks))
    head = [f"# id: {rec['id']}", f"# target: {rec['target']}", f"# cmd: {rec['cmd']}"]
    if res["status"] == "done":
        head.append(f"# rc: {res['rc']}  elapsed: {elapsed:.1f}s")
    else:
        head.append(f"# RUNNING after {elapsed:.0f}s, 输出不完整: wait {rec['id']} 继续等 / cancel {rec['id']} 中止")
    if res["fail"]:
        head.append(f"# FAIL: {res['fail']}")
    if chunks and sorted(chunks) != list(range(len(chunks))):
        head.append("# WARN: 输出块不连续, 可能有丢失")
    os.makedirs(os.path.dirname(rec["dest"]), exist_ok=True)
    with open(rec["dest"], "wb") as f:
        f.write(("\n".join(head) + "\n").encode("utf-8"))
        f.write(body)
    if res["status"] != "done":
        out(f"{rec['id']} 等了 {elapsed:.0f}s 还在跑 (已收 {len(body)} 字节 -> {rec['dest']}). "
            f"`wait {rec['id']}` 继续等 / `cancel {rec['id']}` 中止; 长任务请改成 nohup 后台跑")
        return 5
    drop_rec(a.run, rec["id"])
    out(f"{rec['id']} {rec['target']} rc={res['rc']} elapsed={elapsed:.1f}s bytes={len(body)} -> {rec['dest']}")
    if res["fail"]:
        out(f"FAIL: {res['fail']}")
    if a.print:
        sys.stdout.write(body.decode("utf-8", "replace")[-a.print:])
        sys.stdout.flush()
    return 0 if res["rc"] == 0 else 1


def cmd_run(a: argparse.Namespace) -> int:
    run = a.run
    if a.file:
        with open(win2wsl(a.file), encoding="utf-8-sig") as f:
            cmd = f.read().strip()
    else:
        cmd = " ".join(x for x in a.cmd if x != "--").strip()
    if not cmd:
        out("缺少要执行的命令")
        return 2
    if len(cmd.encode("utf-8")) > MAX_CMD:
        out(f"命令 {len(cmd.encode('utf-8'))} 字节, 超过 {MAX_CMD}; 先分段把脚本写到 /lakebase 再 run 执行它")
        return 2
    if not ensure_ready(run):
        return 3
    rid = pgq.new_id()
    if a.host:
        remote, target = cmd, "jump-host"
    else:
        remote, target = wrap_pod(a.pod, a.container, a.ns, rid, cmd), f"pod {a.ns}/{a.pod}:{a.container}"
    dest = win2wsl(a.out) if a.out else os.path.join(RESULTS, f"{a.name or 'run-' + rid}.txt")
    started = time.time()
    offset, nbytes = pgq.send_request(pgq._paths(run), {"id": rid, "action": "exec", "cmd": remote})
    rec = {"id": rid, "offset": offset, "target": target, "cmd": cmd, "host": a.host,
           "pod": [a.pod, a.container, a.ns], "started": started, "dest": dest}
    save_rec(run, rec)
    ack_s = pgq.ack_timeout(nbytes)
    if a.detach:
        res = follow(run, rid, offset, ack_s + 30, ack_s, until_started=True)
        if res["status"] == "started":
            out(f"{rid} 已在 {target} 启动 (跳板机 pid={res['pid']}). `wait {rid}` 收结果 / `cancel {rid}` 中止")
            return 0
        return finish(a, rec, res)
    return finish(a, rec, follow(run, rid, offset, a.timeout, ack_s))


def cmd_wait(a: argparse.Namespace) -> int:
    rec = load_rec(a.run, a.id)
    if rec is None:
        out(f"没有任务 {a.id} 的记录 (已收取过 / 不是在这个 rundir 发起的 / 已重新登录)")
        return 2
    try:
        res = follow(a.run, a.id, rec["offset"], a.timeout)
    except pgq.HubError:
        drop_rec(a.run, a.id)
        raise
    return finish(a, rec, res)


def _exec_text(items: list) -> str:
    chunks = dict((d["s"], base64.b64decode(d["b"])) for t, d in items if t == "OUT")
    return b"".join(chunks[k] for k in sorted(chunks)).decode("utf-8", "replace").strip()


def cmd_cancel(a: argparse.Namespace) -> int:
    p = pgq._paths(a.run)
    pgq._need_session(p)
    rec = load_rec(a.run, a.id)
    if rec and not rec.get("host"):
        items, _ = pgq.request(p, {"action": "exec", "cmd": pod_kill(*rec["pod"], a.id)}, 60)
        out(f"Pod 内: {_exec_text(items) or pgq._fail_text(items)}")
    items, rc = pgq.request(p, {"action": "cancel", "target": a.id}, 30)
    d = next((d for t, d in items if t == "CANCEL"), {})
    if d.get("found"):
        out(f"{a.id} 已中止 (跳板机进程 rc={d.get('rc')}); 发起它的窗口会收到结束, 或用 wait {a.id} 收取已有输出")
    else:
        out(f"hub 上没有正在跑的任务 {a.id} (已结束或 id 不对; jobs 查看)")
    return 0


def cmd_jobs(a: argparse.Namespace) -> int:
    p = pgq._paths(a.run)
    pgq._need_session(p)
    if hub_state(a.run) != "ready":
        out(f"hub 未运行 (state={state(a.run)})")
        return 1
    running = pgq.hub_jobs(a.run)
    recs = dict((r["id"], r) for r in all_recs(a.run))
    out(f"hub 上 {len(running)} 个任务在跑:")
    for j in running:
        r = recs.pop(j["job"], None)
        desc = f"{r['target']}  {r['cmd'][:120]}" if r else j["cmd"]
        print(f"  {j['job']}  {j['age_s']:>6}s  {desc}")
    for r in recs.values():
        print(f"  {r['id']}  已结束未收取 → wait {r['id']}  ({r['target']}  {r['cmd'][:80]})")
    return 0


def cmd_screen(a: argparse.Namespace) -> int:
    print_screen(a.run)
    out(f"state={state(a.run)}")
    return 0


def cmd_interrupt(a: argparse.Namespace) -> int:
    st = state(a.run)
    if st in ("hub", "legacy") and not a.force:
        out("前台是所有窗口共用的 hub, Ctrl-C 会杀掉它和所有任务; 中止单个任务用 cancel ID (jobs 查看). 确需加 --force")
        return 1
    bsc(a.run, "key", "ctrl-c")
    time.sleep(1)
    out(f"已发 Ctrl-C, state={wait_state(a.run, {'shell'}, 10)}")
    return 0


def cmd_stop(a: argparse.Namespace) -> int:
    st = state(a.run)
    if st in ("hub", "legacy"):
        if pgq.hub_shutdown(a.run, a.force):
            return 1
        wait_state(a.run, {"shell"}, 10)
    if state(a.run) == "shell":
        bsc(a.run, "send", "exit", "--enter")
        time.sleep(1)
    _, s = bsc(a.run, "stop")
    out(s.strip())
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default=DEFAULT_RUN, help="bastion_session rundir (WSL 原生路径), 默认与 aliyunDB 共用")
    sub = ap.add_subparsers(dest="action", required=True)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    s = sub.add_parser("login")
    s.add_argument("--domain", action="store_true", help="用域名而不是直连 IP (本机没开 TUN 代理时可用)")
    s.add_argument("--force", action="store_true", help="会话还活着也重登 (断开所有窗口)")
    s.set_defaults(fn=cmd_login)
    s = sub.add_parser("mfa")
    s.add_argument("code", nargs="?", help="建议省略，由本人交互终端输入当前验证码，不回显")
    s.set_defaults(fn=cmd_mfa)
    s = sub.add_parser("run")
    s.add_argument("--host", action="store_true", help="在跳板机本机执行, 不进 Pod")
    s.add_argument("--pod", default=POD)
    s.add_argument("--container", default=CONTAINER)
    s.add_argument("--ns", default=NS)
    s.add_argument("--timeout", type=float, default=180, help="本地等待秒数; 超时任务继续跑, 用 wait 接着收")
    s.add_argument("--detach", action="store_true", help="启动后立即返回 id, 之后 wait 收结果")
    s.add_argument("--name", default="", help="结果文件名 results/<name>.txt (默认 run-<id>)")
    s.add_argument("--out", default="", help="结果文件完整路径 (覆盖 --name)")
    s.add_argument("--print", type=int, default=3000, help="终端回显输出末尾 N 字符, 0 不回显")
    s.add_argument("--file", default="", help="从本地文件读取要执行的命令 (Windows 或 WSL 路径), 免 PowerShell 引号问题")
    s.add_argument("cmd", nargs=argparse.REMAINDER)
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("wait")
    s.add_argument("id")
    s.add_argument("--timeout", type=float, default=180)
    s.add_argument("--print", type=int, default=3000)
    s.set_defaults(fn=cmd_wait)
    s = sub.add_parser("cancel")
    s.add_argument("id")
    s.set_defaults(fn=cmd_cancel)
    sub.add_parser("jobs").set_defaults(fn=cmd_jobs)
    sub.add_parser("screen").set_defaults(fn=cmd_screen)
    sub.add_parser("select").set_defaults(fn=cmd_select)
    s = sub.add_parser("interrupt")
    s.add_argument("--force", action="store_true", help="hub 在前台时也发 Ctrl-C (杀掉 hub 和所有任务)")
    s.set_defaults(fn=cmd_interrupt)
    s = sub.add_parser("stop")
    s.add_argument("--force", action="store_true", help="hub 上还有任务也退出 (中止它们)")
    s.set_defaults(fn=cmd_stop)
    a = ap.parse_args()
    os.umask(0o077)
    try:
        return a.fn(a)
    except pgq.HubError as exc:  # 打到 stdout: PowerShell 会把 wsl 的 stderr 中文解码成乱码
        print(str(exc))
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
