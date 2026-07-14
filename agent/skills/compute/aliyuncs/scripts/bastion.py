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
_SHELL_RE = r"[#$]\s*$"
_K8S_NAME_RE = re.compile(r"^[a-z0-9](?:[-a-z0-9.]*[a-z0-9])?$")

# Linux N_TTY canonical input commonly caps one line at 4096 bytes.  Keep the
# complete base64 append command comfortably below that boundary; a 4096-char
# *chunk* is already too large once shell syntax and the completion sentinel
# are added.  PTY upload remains a small-bundle fallback because every chunk
# costs an interactive round trip.  Medium/large files belong on Bastionhost
# SFTP (documented in SKILL.md).
_PTY_CANONICAL_LINE_LIMIT = 4096
_PTY_UPLOAD_CHUNK_SIZE = 3072  # base64-aligned and leaves ~1 KiB headroom
_PTY_UPLOAD_MAX_ARCHIVE_BYTES = 4 * 1024 * 1024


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


def load_lakebase() -> dict:
    """Load lakebase storage config (mount paths, personal namespace, shared data dir)."""
    import yaml

    with open(CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    lb = (cfg.get("aliyuncs") or {}).get("lakebase") or {}
    return {
        "cloud_host_mount": lb.get("cloud_host_mount", "/lakebase"),
        "gpu_pod_mount": lb.get("gpu_pod_mount", "/lakebase"),
        "personal_ns": lb.get("personal_ns", "panyue"),
        "shared_data_dir": lb.get("shared_data_dir", "data"),
    }


def load_gpu_k8s() -> dict:
    """Load GPU K8s config (preferred pod, namespace, container name)."""
    import yaml

    with open(CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    k8s = (cfg.get("aliyuncs") or {}).get("gpu_k8s") or {}
    return {
        "pod": k8s.get("pod") or k8s.get("default_pod", ""),
        "namespace": k8s.get("namespace", "nffund"),
        "container": k8s.get("container", "demo"),
    }


def _k8s_name(value: str, label: str) -> str:
    """Reject shell syntax in Kubernetes resource names before PTY injection."""
    if not value or len(value) > 253 or not _K8S_NAME_RE.fullmatch(value):
        raise SystemExit(f"[gpu] invalid Kubernetes {label}: {value!r}")
    return value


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
    # The curses menu consumes command-mode input one terminal event at a time.
    # Sending `:{line}<Enter>` as one FIFO write is racy: on the real bastion it
    # can leave the cursor on the asset without connecting.  Feed the sequence
    # as a human terminal would, then use a second Enter when the first one only
    # applied the jump.
    if line < 1:
        raise SystemExit(f"[select] asset line must be >= 1, got {line}")
    since = _log_size(rundir)
    _write_fifo(rundir, b":")
    time.sleep(0.2)
    _write_fifo(rundir, str(line).encode())
    time.sleep(0.2)
    _write_fifo(rundir, b"\r")

    # Some menu versions connect immediately; most only highlight the selected
    # asset after this first Enter.  Do not wait 15 seconds before confirming it.
    if _wait(rundir, _SHELL_RE, timeout=2, since=since):
        print(f"[select] landed on target host shell (asset line {line})")
        return 0
    if re.search(r"Waiting for connection", _read_new(rundir, since)):
        if _wait(rundir, _SHELL_RE, timeout=25, since=since):
            print(f"[select] landed on target host shell (asset line {line})")
            return 0
        print(f"[select] connection started for asset line {line}, but shell prompt timed out")
        return 1

    # The jump highlighted the asset; a deliberate second Enter starts the hop.
    time.sleep(0.5)
    _write_fifo(rundir, b"\r")
    if _wait(rundir, _SHELL_RE, timeout=40, since=since):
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
        # A foreground command that outlives the local wait must not poison the
        # shared PTY for every subsequent operation.  Long jobs belong under
        # nohup; ordinary timed-out commands are interrupted and the shell is
        # recovered before returning control.
        _write_fifo(rundir, b"\x03")
        _wait(rundir, _SHELL_RE, timeout=5, since=since)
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


def _discover_gpu_pod(rundir: str, namespace: str, timeout: float) -> str:
    """Discover exactly one Running pod only when no known pod exists."""
    since = _log_size(rundir)
    find_cmd = (
        f"kubectl get pod -n {namespace} --field-selector=status.phase=Running "
        r"-o jsonpath='{range .items[*]}{.metadata.name}{\"\n\"}{end}'"
    )
    payload = f"{find_cmd}; {_EOC_EMIT}".encode() + b"\r"
    _write_fifo(rundir, payload)
    _wait(rundir, r"__AQH_EOC__\d+", timeout=timeout, since=since)
    new = _read_new(rundir, since)
    sm = _EOC_RE.search(new)
    if not sm:
        print("[gpu] TIMEOUT discovering a Running pod — check `screen`")
        return ""
    rc = int(sm.group(1))
    body = new[: sm.start()]
    if rc != 0:
        print(f"[gpu] Pod discovery failed (rc={rc}). Output:\n{body}")
        return ""
    candidates = []
    for line in body.split("\n")[1:]:
        name = line.strip()
        if name and _K8S_NAME_RE.fullmatch(name) and name not in candidates:
            candidates.append(name)
    if not candidates:
        print("[gpu] Discovery returned no Running pod; provide --pod when the name is known")
        return ""
    if len(candidates) != 1:
        print(f"[gpu] Discovery is ambiguous ({len(candidates)} Running pods):")
        for name in candidates:
            print(f"[gpu]   {name}")
        print("[gpu] Refusing to select .items[0]; rerun with --pod <exact-name>")
        return ""
    print(f"[gpu] Discovered sole Running pod: {candidates[0]}")
    return candidates[0]


def cmd_gpu(a: argparse.Namespace) -> int:
    """Enter the preferred GPU Pod; discovery is an explicit fallback only."""
    rundir = a.run or default_rundir(a.remote)
    k8s = load_gpu_k8s()
    ns = _k8s_name(k8s["namespace"], "namespace")
    ctr = _k8s_name(k8s["container"], "container")
    timeout = float(getattr(a, "timeout", 30.0))

    cli_pod = getattr(a, "pod", "")
    discover = bool(getattr(a, "discover", False))
    pod_name = "" if discover else (cli_pod or k8s.get("pod", ""))
    if pod_name:
        pod_name = _k8s_name(pod_name, "pod")
        source = "CLI" if cli_pod else "config"
        print(f"[gpu] Using {source} pod directly (no kubectl get): {pod_name}")
    else:
        pod_name = _discover_gpu_pod(rundir, ns, min(timeout, 20.0))
        if not pod_name:
            return 1
        pod_name = _k8s_name(pod_name, "pod")

    # Keep this exact interactive entry shape.  A known pod must never depend
    # on list permission/API latency or be replaced by the first item returned.
    since = _log_size(rundir)
    exec_cmd = f"kubectl exec -it {pod_name} -c {ctr} -n {ns} -- bash"
    _write_fifo(rundir, exec_cmd.encode() + b"\r")

    # A failed kubectl exec also returns to a `#` prompt on the cloud host.  A
    # prompt alone is therefore insufficient proof that we entered the pod.
    if not _wait(rundir, r"[#\$]\s*$", timeout=timeout, since=since):
        _write_fifo(rundir, b"\x03")
        _wait(rundir, _SHELL_RE, timeout=5, since=since)
        print("[gpu] Did not reach a shell prompt after exact kubectl exec — check `screen`")
        print("[gpu] Timed-out kubectl was interrupted so the cloud-host shell remains usable")
        return 1
    probe_since = _log_size(rundir)
    probe = (
        f"if [ \"$(hostname)\" = \"{pod_name}\" ]; then "
        'echo "__AQH_GPU""_READY__$(hostname)"; else '
        'echo "__AQH_GPU""_WRONG_SHELL__$(hostname)"; fi'
    )
    _write_fifo(rundir, probe.encode() + b"\r")
    _wait(rundir, r"__AQH_GPU_(?:READY|WRONG_SHELL)__[^\s]+", timeout=8, since=probe_since)
    probe_out = _read_new(rundir, probe_since)
    ready = re.search(r"__AQH_GPU_READY__([^\s]+)", probe_out)
    wrong = re.search(r"__AQH_GPU_WRONG_SHELL__([^\s]+)", probe_out)
    if ready:
        print(f"[gpu] Entered GPU pod: {pod_name}")
        print("[gpu] Use `run` to execute commands inside the pod")
        print("[gpu] To exit: `send 'exit' --enter` or `key ctrl-d`")
        return 0
    if wrong:
        print(f"[gpu] kubectl exec returned to non-pod shell: {wrong.group(1)}")
    else:
        print("[gpu] Shell reached but pod identity probe timed out")
    print("[gpu] Exact command was used; inspect `screen` for the kubectl error")
    return 1


def cmd_tunnel(a: argparse.Namespace) -> int:
    """Open an explicitly targeted, experimental SSH local forward via ~C.

    The forwarding target is resolved from the outer bastion SSH transport,
    not from the interactively selected asset shell.  Therefore localhost:22
    is *not* a proven route to that asset and is intentionally rejected.
    """
    rundir = a.run or default_rundir(a.remote)
    lb = load_lakebase()
    target_host = getattr(a, "target_host", "")
    if not target_host:
        print("[tunnel] disabled without --target-host: outer localhost is the bastion, not the selected asset")
        print("[tunnel] use `upload` for the current deployment; only use a verified reachable asset address")
        return 2
    if not re.fullmatch(r"[A-Za-z0-9.-]+", target_host):
        raise SystemExit(f"[tunnel] invalid target host: {target_host!r}")
    since = _log_size(rundir)

    # ~C must be at start of line; send Enter first, then ~C
    _write_fifo(rundir, b"\r")
    time.sleep(0.5)
    _write_fifo(rundir, b"~C")
    time.sleep(0.5)

    if not _wait(rundir, r"ssh>\s*", timeout=5, since=since):
        print("[tunnel] no ssh> escape prompt — is the session on the cloud host shell?")
        print("[tunnel] (the ~C escape only works on the SSH client, not inside kubectl exec)")
        return 1

    fwd = f"-L {a.local_port}:{target_host}:{a.remote_port}"
    _write_fifo(rundir, fwd.encode() + b"\r")
    time.sleep(1)
    print(f"[tunnel] port forward sent: {fwd}")
    print("[tunnel] experimental transport only; target SSH authentication must still be verified")
    print("[tunnel] now in another terminal:")
    lakebase = lb["cloud_host_mount"]
    ns = lb["personal_ns"]
    print(f"  rsync -avz -e 'ssh -p {a.local_port} -o StrictHostKeyChecking=no root@localhost' \\")
    print(f"    <local_path>/ root@localhost:{lakebase}/{ns}/aqh/<remote_path>/")
    return 0


def _build_upload_archive(path_args: list[str]) -> tuple[bytes, list[tuple[Path, str]]]:
    """Build an archive whose members retain paths relative to the AQH root.

    ``basename`` is intentionally forbidden here: uploading two files named
    ``SKILL.md`` from different skills would otherwise overwrite one another
    at the remote root.  Inputs outside AQH are also rejected so extraction
    can never escape or smuggle an unrelated local file into the deployment.
    """
    import io
    import tarfile

    root = ROOT.resolve(strict=True)
    sources: list[tuple[Path, str]] = []
    seen: set[str] = set()
    for raw in path_args:
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = ROOT / candidate
        try:
            source = candidate.resolve(strict=True)
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"upload path not found: {raw}") from exc
        try:
            relative = source.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"upload path must stay inside AQH root: {raw}") from exc
        arcname = relative.as_posix()
        if arcname in {"", "."}:
            raise ValueError("uploading the entire AQH root is not allowed; name explicit paths")
        if arcname in seen:
            raise ValueError(f"duplicate upload path: {arcname}")
        seen.add(arcname)
        sources.append((source, arcname))

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for source, arcname in sources:
            tar.add(source, arcname=arcname)
    return buf.getvalue(), sources


def _upload_chunk_payload(chunk: str) -> bytes:
    """Build one canonical-PTY-safe base64 append command."""
    if not chunk or len(chunk) > _PTY_UPLOAD_CHUNK_SIZE:
        raise ValueError(f"invalid upload chunk length: {len(chunk)}")
    if not re.fullmatch(r"[A-Za-z0-9+/=]+", chunk):
        raise ValueError("upload chunk is not base64")
    payload = (
        f"printf %s '{chunk}' >> /tmp/_aqh_upload.b64; {_EOC_EMIT}".encode()
        + b"\r"
    )
    if len(payload) >= _PTY_CANONICAL_LINE_LIMIT:
        raise ValueError(
            "upload command exceeds canonical PTY line limit: "
            f"{len(payload)} >= {_PTY_CANONICAL_LINE_LIMIT}"
        )
    return payload


def cmd_upload(a: argparse.Namespace) -> int:
    """Upload local code to lakebase via tar+base64 through the PTY session.

    Packs the specified local paths into a tar.gz, base64-encodes, and sends
    in chunks through the active PTY session. It works through the interactive
    bastion without assuming an unverified direct SSH route to the asset.
    """
    import base64
    import hashlib

    rundir = a.run or default_rundir(a.remote)
    lb = load_lakebase()
    lakebase = lb["cloud_host_mount"]
    ns = lb["personal_ns"]
    remote_path = a.dest or f"{lakebase}/{ns}/aqh"

    # 1. Create tar.gz while preserving AQH-root-relative paths.  Missing or
    # out-of-root inputs fail closed; a partial deployment is never uploaded.
    try:
        archive, sources = _build_upload_archive(a.paths)
    except (FileNotFoundError, ValueError) as exc:
        print(f"[upload] REFUSED: {exc}")
        return 2
    for source, arcname in sources:
        print(f"[upload] added: {source} -> {arcname}")
    raw_size = len(archive)
    archive_sha256 = hashlib.sha256(archive).hexdigest()
    print(f"[upload] tar.gz={raw_size} bytes, sha256={archive_sha256} -> {remote_path}")

    # Fail before base64 expansion or any PTY write.  Large archives turn into
    # thousands of round trips and can wedge the shared interactive session;
    # Alibaba Bastionhost SFTP is the verified transport for those files.
    if raw_size > _PTY_UPLOAD_MAX_ARCHIVE_BYTES:
        print(
            "[upload] REFUSED: compressed archive exceeds the small-bundle "
            f"limit ({raw_size} > {_PTY_UPLOAD_MAX_ARCHIVE_BYTES} bytes)."
        )
        print("[upload] Use the Bastionhost SFTP recipe in aliyuncs/SKILL.md.")
        return 2

    b64 = base64.b64encode(archive).decode()
    print(f"[upload] base64={len(b64)} chars")

    if not b64:
        print("[upload] nothing to upload")
        return 1

    # 2. Send through PTY in chunks (base64 is safe in single quotes)
    chunk_size = _PTY_UPLOAD_CHUNK_SIZE
    _write_fifo(rundir, b"rm -f /tmp/_aqh_upload.b64\r")
    time.sleep(0.3)

    total = (len(b64) + chunk_size - 1) // chunk_size
    for i in range(0, len(b64), chunk_size):
        chunk = b64[i : i + chunk_size]
        since = _log_size(rundir)
        _write_fifo(rundir, _upload_chunk_payload(chunk))
        _wait(rundir, r"__AQH_EOC__\d+", timeout=10, since=since)
        chunk_out = _read_new(rundir, since)
        chunk_done = _EOC_RE.search(chunk_out)
        idx = i // chunk_size + 1
        if not chunk_done or int(chunk_done.group(1)) != 0:
            rc = int(chunk_done.group(1)) if chunk_done else "timeout"
            print(f"[upload] FAILED sending chunk {idx}/{total} (rc={rc}); aborting")
            return 1
        if idx % 20 == 0 or idx == total:
            print(f"[upload] sent chunk {idx}/{total}")

    # 3. Decode, verify the exact compressed archive, then extract on remote.
    since = _log_size(rundir)
    remote_q = _q(remote_path)
    extract_cmd = (
        f"base64 -d /tmp/_aqh_upload.b64 > /tmp/_aqh_upload.tgz && "
        f"echo '{archive_sha256}  /tmp/_aqh_upload.tgz' | sha256sum -c - && "
        f"mkdir -p {remote_q} && tar xzf /tmp/_aqh_upload.tgz -C {remote_q} && "
        f"rm -f /tmp/_aqh_upload.b64 /tmp/_aqh_upload.tgz"
    )
    _write_fifo(rundir, f"{extract_cmd}; {_EOC_EMIT}".encode() + b"\r")
    _wait(rundir, r"__AQH_EOC__\d+", timeout=30, since=since)
    new = _read_new(rundir, since)
    sm = _EOC_RE.search(new)
    rc = int(sm.group(1)) if sm else 1
    if rc == 0:
        print(f"[upload] OK — extracted to {remote_path}")
    else:
        print(f"[upload] FAILED (rc={rc}) — check `screen`")
    return 0 if rc == 0 else 1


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

    s = sub.add_parser("gpu", parents=[common])
    s.add_argument("--pod", default="", help="known pod name; overrides config and skips discovery")
    s.add_argument("--discover", action="store_true", help="ignore configured pod and discover a Running pod")
    s.add_argument("--timeout", type=float, default=30.0, help="seconds to wait for pod shell")
    s.set_defaults(fn=cmd_gpu)

    s = sub.add_parser("tunnel", parents=[common])
    s.add_argument("--local-port", type=int, default=2222, help="local port for forward")
    s.add_argument("--remote-port", type=int, default=22, help="remote port (cloud host ssh)")
    s.add_argument("--target-host", default="", help="explicit host reachable from outer bastion transport")
    s.set_defaults(fn=cmd_tunnel)

    s = sub.add_parser("upload", parents=[common])
    s.add_argument("paths", nargs="+", help="local paths to pack and upload")
    s.add_argument("--dest", default="", help="remote destination (default: <lakebase>/<ns>/aqh)")
    s.set_defaults(fn=cmd_upload)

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
