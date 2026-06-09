"""
Tri-site factor status table scheduler for AutoDL CPU runs.

The coordinator runs locally and syncs only small state files to remotes.
Workers run on each site, read the local state table, launch assigned factors,
and append local events when factors start or finish.
"""

from __future__ import annotations

import argparse
import base64
from collections import deque
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]
DEFAULT_REMOTE_BASE = "/root/autodl-tmp/aqh"
KILL_BLOCK_THRESHOLD = 2
RESERVE_UPDATE_TTL_SECONDS = 12 * 3600
COORDINATOR_INTERVAL_SECONDS_DEFAULT = 1800
WORKER_INTERVAL_SECONDS_DEFAULT = 60


def _interval_or_default(value: Any, default_seconds: int, min_seconds: int = 1) -> int:
    try:
        interval = int(value)
    except (TypeError, ValueError):
        return default_seconds
    if interval < min_seconds:
        return default_seconds
    return interval


def parse_event_time(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@dataclass(frozen=True)
class RemoteSpec:
    site: str
    host: str
    port: int
    user: str
    password: str = ""
    remote_base: str = DEFAULT_REMOTE_BASE
    platform: str = "linux"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_remote(value: str) -> RemoteSpec:
    # Format: site=user@host:port[:password]
    if "=" not in value:
        raise ValueError(f"remote must be site=user@host:port[:password], got {value!r}")
    site, rest = value.split("=", 1)
    match = re.match(r"(?:(?P<user>[^@]+)@)?(?P<host>[^:]+):(?P<port>\d+)(?::(?P<password>.*))?$", rest)
    if not match:
        raise ValueError(f"bad remote spec: {value!r}")
    return RemoteSpec(
        site=site,
        user=match.group("user") or "root",
        host=match.group("host"),
        port=int(match.group("port")),
        password=match.group("password") or "",
    )


def remote_with_options(remote: RemoteSpec, *, platform: str | None = None, remote_base: str | None = None) -> RemoteSpec:
    return RemoteSpec(
        site=remote.site,
        user=remote.user,
        host=remote.host,
        port=remote.port,
        password=remote.password,
        remote_base=remote_base or remote.remote_base,
        platform=(platform or remote.platform or "linux").lower(),
    )


def is_windows_remote(remote: RemoteSpec) -> bool:
    return remote.platform.lower() in {"win", "windows", "win32", "nt"}


def ssh_base(remote: RemoteSpec) -> list[str]:
    if remote.password:
        cmd = [
            "ssh",
            "-o",
            "PubkeyAuthentication=no",
            "-o",
            "PreferredAuthentications=password",
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            "UserKnownHostsFile=/dev/null",
            "-o",
            "ConnectTimeout=12",
            "-p",
            str(remote.port),
            f"{remote.user}@{remote.host}",
        ]
        sshpass = shutil.which("sshpass") or "/opt/homebrew/bin/sshpass"
        return [sshpass, "-p", remote.password, *cmd]
    return [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        "UserKnownHostsFile=/dev/null",
        "-o",
        "ConnectTimeout=12",
        "-p",
        str(remote.port),
        f"{remote.user}@{remote.host}",
    ]


def ssh(remote: RemoteSpec, script: str, *, timeout: int = 60) -> str:
    if is_windows_remote(remote):
        return powershell(remote, script, timeout=timeout)
    last_error = ""
    for attempt in range(1, 4):
        try:
            proc = subprocess.run(
                [*ssh_base(remote), "bash", "-s"],
                input=script,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            last_error = f"ssh {remote.site} timed out after {timeout}s on attempt {attempt}: {exc}"
        else:
            if proc.returncode == 0:
                return proc.stdout
            last_error = (
                f"ssh {remote.site} failed rc={proc.returncode} attempt={attempt}\n"
                f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )
        if attempt < 3:
            time.sleep(min(2 * attempt, 5))
    raise RuntimeError(last_error)


def ssh_binary(remote: RemoteSpec, remote_cmd: str, *, input_bytes: bytes | None = None, timeout: int = 60) -> bytes:
    last_error = ""
    for attempt in range(1, 4):
        try:
            proc = subprocess.run(
                [*ssh_base(remote), remote_cmd],
                input=input_bytes,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            last_error = f"ssh {remote.site} timed out after {timeout}s on attempt {attempt}: {exc}"
        else:
            if proc.returncode == 0:
                return proc.stdout
            last_error = (
                f"ssh {remote.site} failed rc={proc.returncode} attempt={attempt}\n"
                f"STDOUT:\n{proc.stdout.decode(errors='replace')}\n"
                f"STDERR:\n{proc.stderr.decode(errors='replace')}"
            )
        if attempt < 3:
            time.sleep(min(2 * attempt, 5))
    raise RuntimeError(last_error)


def powershell_encoded(script: str) -> str:
    return base64.b64encode(script.encode("utf-16le")).decode("ascii")


def powershell(remote: RemoteSpec, script: str, *, timeout: int = 60) -> str:
    payload = powershell_binary(remote, script, timeout=timeout)
    return payload.decode("utf-8", errors="replace")


def powershell_binary(
    remote: RemoteSpec,
    script: str,
    *,
    input_bytes: bytes | None = None,
    timeout: int = 60,
) -> bytes:
    encoded = powershell_encoded(script)
    last_error = ""
    for attempt in range(1, 4):
        try:
            proc = subprocess.run(
                [
                    *ssh_base(remote),
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-EncodedCommand",
                    encoded,
                ],
                input=input_bytes,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            last_error = f"powershell {remote.site} timed out after {timeout}s on attempt {attempt}: {exc}"
        else:
            if proc.returncode == 0:
                return proc.stdout
            last_error = (
                f"powershell {remote.site} failed rc={proc.returncode} attempt={attempt}\n"
                f"STDOUT:\n{proc.stdout.decode(errors='replace')}\n"
                f"STDERR:\n{proc.stderr.decode(errors='replace')}"
            )
        if attempt < 3:
            time.sleep(min(2 * attempt, 5))
    raise RuntimeError(last_error)


def rsync_to_remote(remote: RemoteSpec, local_path: Path, remote_path: str) -> None:
    if remote.password:
        sshpass = shutil.which("sshpass") or "/opt/homebrew/bin/sshpass"
        prefix = [sshpass, "-p", remote.password]
        auth_opts = "-o PubkeyAuthentication=no -o PreferredAuthentications=password "
    else:
        prefix = []
        auth_opts = "-o BatchMode=yes "
    ssh_cmd = (
        "ssh "
        f"{auth_opts}"
        "-o StrictHostKeyChecking=no "
        "-o UserKnownHostsFile=/dev/null "
        f"-o ConnectTimeout=12 -p {remote.port}"
    )
    subprocess.run(
        [
            *prefix,
            "rsync",
            "-az",
            "-e",
            ssh_cmd,
            str(local_path),
            f"{remote.user}@{remote.host}:{remote_path}",
        ],
        check=True,
    )


def push_state_tar(remote: RemoteSpec, target: str, state_dir: Path) -> None:
    paths = remote_paths(remote.remote_base, target)
    tar_proc = subprocess.run(
        ["tar", "-C", str(state_dir), "-cf", "-", "factor_status.json", "site"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    if is_windows_remote(remote):
        script = f"""
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path {ps_quote(paths['tri_state'])} | Out-Null
tar -C {ps_quote(paths['tri_state'])} -xf -
"""
        powershell_binary(remote, script, input_bytes=tar_proc.stdout, timeout=60)
        return
    remote_cmd = (
        f"mkdir -p {shlex_quote(paths['tri_state'])} && "
        f"tar -C {shlex_quote(paths['tri_state'])} -xf -"
    )
    ssh_binary(remote, remote_cmd, input_bytes=tar_proc.stdout, timeout=60)


def pull_state_tar(remote: RemoteSpec, target: str, state_dir: Path) -> None:
    paths = remote_paths(remote.remote_base, target)
    if is_windows_remote(remote):
        script = f"""
$ErrorActionPreference = 'Stop'
$root = {ps_quote(paths['tri_state'])}
if (Test-Path $root) {{
  Set-Location $root
  $has_status = Test-Path (Join-Path $root 'factor_status.json')
  $has_site_dir = Test-Path (Join-Path $root 'site')
  if ($has_status -and $has_site_dir) {{
    tar -cf - factor_status.json site
  }} elseif ($has_status) {{
    tar -cf - factor_status.json
  }} elseif ($has_site_dir) {{
    tar -cf - site
  }} else {{
    Write-Output ""
  }}
}}
"""
        payload = powershell_binary(remote, script, timeout=60)
    else:
        remote_cmd = (
            f"cd {shlex_quote(paths['tri_state'])} 2>/dev/null && "
            "tar -cf - factor_status.json site 2>/dev/null || true"
        )
        payload = ssh_binary(remote, remote_cmd, timeout=60)
    if not payload:
        return
    tmp_dir = state_dir / f".pull_state_{remote.site}_{os.getpid()}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    extract = subprocess.run(
        ["tar", "-C", str(tmp_dir), "-xf", "-"],
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if extract.returncode != 0:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise RuntimeError(extract.stderr.decode(errors="replace"))
    pulled_status = tmp_dir / "factor_status.json"
    if pulled_status.exists():
        atomic_write_json(state_dir / "factor_status.json", read_json(pulled_status, {}))
    for pulled in sorted((tmp_dir / "site").glob("*.json")):
        dest = state_dir / "site" / pulled.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pulled, dest)
    shutil.rmtree(tmp_dir, ignore_errors=True)


def shlex_quote(value: str) -> str:
    return "'" + value.replace("'", "'\"'\"'") + "'"


def ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def rsync_from_remote(remote: RemoteSpec, remote_path: str, local_path: Path) -> None:
    if remote.password:
        sshpass = shutil.which("sshpass") or "/opt/homebrew/bin/sshpass"
        prefix = [sshpass, "-p", remote.password]
        auth_opts = "-o PubkeyAuthentication=no -o PreferredAuthentications=password "
    else:
        prefix = []
        auth_opts = "-o BatchMode=yes "
    ssh_cmd = (
        "ssh "
        f"{auth_opts}"
        "-o StrictHostKeyChecking=no "
        "-o UserKnownHostsFile=/dev/null "
        f"-o ConnectTimeout=12 -p {remote.port}"
    )
    subprocess.run(
        [
            *prefix,
            "rsync",
            "-az",
            "-e",
            ssh_cmd,
            f"{remote.user}@{remote.host}:{remote_path}",
            str(local_path),
        ],
        check=True,
    )


def ensure_state_dirs(state_dir: Path) -> None:
    (state_dir / "events").mkdir(parents=True, exist_ok=True)
    (state_dir / "site").mkdir(parents=True, exist_ok=True)


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def site_runtime_path(state_dir: Path, site: str) -> Path:
    return state_dir / "site" / f"{site}_runtime.json"


def read_site_runtime(state_dir: Path, site: str, base_reserve_gb: float) -> dict[str, Any]:
    runtime = read_json(site_runtime_path(state_dir, site), {})
    reserve = max(float(runtime.get("memory_reserve_gb") or base_reserve_gb), float(base_reserve_gb))
    return {"memory_reserve_gb": reserve}


def write_site_runtime(state_dir: Path, site: str, runtime: dict[str, Any]) -> None:
    atomic_write_json(site_runtime_path(state_dir, site), runtime)


def append_event(state_dir: Path, site: str, code: str, state: str, **extra: Any) -> dict[str, Any]:
    ensure_state_dirs(state_dir)
    event = {
        "event_id": f"{site}:{time.time_ns()}:{os.getpid()}:{uuid.uuid4().hex[:8]}",
        "ts": utc_now(),
        "site": site,
        "factor_code": code,
        "state": state,
        **extra,
    }
    event_path = state_dir / "events" / f"{site}.jsonl"
    with event_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
    return event


def load_events(state_dir: Path) -> list[dict[str, Any]]:
    events: dict[str, dict[str, Any]] = {}
    for path in sorted((state_dir / "events").glob("*.jsonl")):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            continue
        for line in lines:
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            event_id = str(event.get("event_id") or "")
            if event_id:
                events[event_id] = event
    return sorted(events.values(), key=lambda item: (str(item.get("ts") or ""), str(item.get("event_id") or "")))


def reserve_overrides_from_events(state_dir: Path, base_reserve_gb: float) -> dict[str, float]:
    now = datetime.now(timezone.utc)
    latest_reserve_ts: dict[str, datetime] = {}
    reserves: dict[str, float] = {}
    for event in load_events(state_dir):
        if str(event.get("state") or "") != "reserve_update":
            continue
        site = str(event.get("site") or "")
        if not site:
            continue
        try:
            reserve = float(event.get("memory_reserve_gb") or base_reserve_gb)
        except (TypeError, ValueError):
            continue
        event_ts = parse_event_time(str(event.get("ts") or ""))
        if event_ts is None:
            continue
        if (now - event_ts).total_seconds() > RESERVE_UPDATE_TTL_SECONDS:
            continue
        if event_ts >= latest_reserve_ts.get(site, datetime.min.replace(tzinfo=timezone.utc)):
            latest_reserve_ts[site] = event_ts
            reserves[site] = reserve
    return reserves


def site_blocks_from_events(state_dir: Path) -> dict[str, set[str]]:
    blocks: dict[str, set[str]] = {}
    kill_counts: dict[tuple[str, str], int] = {}
    for event in load_events(state_dir):
        state = str(event.get("state") or "")
        code = str(event.get("factor_code") or "")
        site = str(event.get("blocked_site") or event.get("site") or "")
        if not code or not site or code == "__site__":
            continue
        if state == "site_blocked":
            blocks.setdefault(code, set()).add(site)
            continue
        if state != "pending":
            continue
        try:
            returncode = int(event.get("returncode"))
        except (TypeError, ValueError):
            continue
        if returncode not in {-9, 137}:
            continue
        key = (code, site)
        kill_counts[key] = kill_counts.get(key, 0) + 1
        if kill_counts[key] >= KILL_BLOCK_THRESHOLD:
            blocks.setdefault(code, set()).add(site)
    return blocks


def factor_codes_from_factor_py(factor_py: Path) -> list[str]:
    from quant_core.factor.factor_class_registry import load_factor_classes

    classes = load_factor_classes(str(factor_py))
    return sorted({str(getattr(cls, "factor_code", cls.__name__)) for cls in classes})


def local_done_codes(round_dir: Path) -> set[str]:
    factors_dir = round_dir / "factors"
    if not factors_dir.exists():
        return set()
    return {
        path.parent.name
        for path in factors_dir.glob("*/score.parquet")
        if path.is_file()
    }


def parse_process_rows(processes: list[dict[str, Any]], *, round_hint: str = "") -> dict[str, dict[str, Any]]:
    running: dict[str, dict[str, Any]] = {}
    normalized_hint = round_hint.replace("\\", "/")
    for proc in processes:
        cmdline = str(proc.get("cmdline") or proc.get("CommandLine") or "")
        normalized_cmd = cmdline.replace("\\", "/")
        if "run_factor.py" not in normalized_cmd or "--filter-exact" not in normalized_cmd:
            continue
        if normalized_hint and normalized_hint not in normalized_cmd:
            if "legacy_single_factors_daily/rounds/r109" not in normalized_cmd:
                continue
        match = re.search(r"--filter-exact\s+(\S+)", normalized_cmd)
        if not match:
            continue
        try:
            pid = int(proc.get("pid") or proc.get("ProcessId") or 0)
            ppid = int(proc.get("ppid") or proc.get("ParentProcessId") or 0)
            rss_kb = int(float(proc.get("rss_kb") or proc.get("rssKb") or 0))
        except (TypeError, ValueError):
            continue
        code = match.group(1).strip('"')
        running[code] = {
            "pid": pid,
            "ppid": ppid,
            "stat": "R",
            "rss_kb": rss_kb,
        }
    return running


def local_running_windows(round_dir: Path) -> dict[str, dict[str, Any]]:
    script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$items = @(Get-CimInstance Win32_Process |
  Where-Object { $_.CommandLine -and $_.CommandLine -like '*run_factor.py*' -and $_.CommandLine -like '*--filter-exact*' } |
  ForEach-Object {
    [pscustomobject]@{
      pid = $_.ProcessId
      ppid = $_.ParentProcessId
      rss_kb = [int64]($_.WorkingSetSize / 1KB)
      cmdline = $_.CommandLine
    }
  })
$items | ConvertTo-Json -Compress -Depth 4
"""
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return {}
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {}
    if isinstance(payload, dict):
        processes = [payload]
    elif isinstance(payload, list):
        processes = payload
    else:
        processes = []
    return parse_process_rows(processes, round_hint=str(round_dir))


def local_running(round_dir: Path) -> dict[str, dict[str, Any]]:
    if os.name == "nt":
        return local_running_windows(round_dir)
    round_token_abs = f"--round-dir {round_dir}"
    round_token_rel = f"--round-dir {round_dir.as_posix()}"
    out = subprocess.run(["ps", "-eo", "pid=,ppid=,stat=,rss=,args="], text=True, stdout=subprocess.PIPE, check=True).stdout
    running: dict[str, dict[str, Any]] = {}
    for raw in out.splitlines():
        line = raw.strip()
        if "run_factor.py" not in line:
            continue
        if str(round_dir) not in line and round_token_abs not in line and round_token_rel not in line:
            if "legacy_single_factors_daily/rounds/r109" not in line:
                continue
        parts = line.split(maxsplit=4)
        if len(parts) < 5:
            continue
        if "Z" in parts[2] or "T" in parts[2]:
            continue
        match = re.search(r"--filter-exact\s+(\S+)", line)
        if match:
            code = match.group(1)
        else:
            if "T" in parts[2]:
                continue
            progress = read_json(round_dir / "run_factor_progress.json", {})
            code = str(progress.get("current") or "")
            if not code:
                code = f"unknown_pid_{parts[0]}"
        running[code] = {
            "pid": int(parts[0]),
            "ppid": int(parts[1]),
            "stat": parts[2],
            "rss_kb": int(parts[3]),
        }
    return running


def progress_from_jsonl_lines(lines: list[str]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for line in lines:
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        code = str(event.get("factor_code") or "")
        if not code:
            continue
        event_name = str(event.get("event") or "")
        if event_name not in {"execute_progress", "post_process_progress", "factor_done", "factor_start"}:
            continue
        latest[code] = {
            "event": event_name,
            "ts": event.get("ts"),
            "done": event.get("done"),
            "total": event.get("total"),
            "current_date": event.get("current_date"),
            "elapsed_sec": event.get("elapsed_sec"),
            "dates_per_sec": event.get("dates_per_sec"),
        }
    return latest


def progress_from_run_factor_file(path: Path) -> dict[str, dict[str, Any]]:
    payload = read_json(path, {})
    if not isinstance(payload, dict):
        return {}
    detail = payload.get("current_detail")
    if not isinstance(detail, dict):
        detail = {}
    code = str(detail.get("factor_code") or payload.get("current") or "")
    if not code:
        prefix = "run_factor_progress_"
        stem = path.stem
        code = stem[len(prefix):] if stem.startswith(prefix) else stem
    if not code:
        return {}
    try:
        ts = datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
    except OSError:
        ts = None
    event_name = str(detail.get("event") or "")
    if not event_name:
        event_name = "factor_done" if payload.get("finished") else "execute_progress"
    return {
        code: {
            "event": event_name,
            "ts": ts,
            "done": detail.get("done"),
            "total": detail.get("total"),
            "current_date": detail.get("current_date"),
            "elapsed_sec": detail.get("elapsed_sec"),
            "dates_per_sec": detail.get("dates_per_sec"),
        }
    }


def local_progress(round_dir: Path, *, tail_lines: int = 2000) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    path = round_dir / "progress.jsonl"
    if path.exists():
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            lines = list(deque(fh, maxlen=max(int(tail_lines), 1)))
        latest.update(progress_from_jsonl_lines(lines))
    for progress_file in sorted(round_dir.glob("run_factor_progress_*.json")):
        latest.update(progress_from_run_factor_file(progress_file))
    return latest


def remote_paths(remote_base: str, target: str) -> dict[str, str]:
    return {
        "root": f"{remote_base}",
        "code": f"{remote_base}/code",
        "run_state": f"{remote_base}/run_state/{target}",
        "tri_state": f"{remote_base}/run_state/{target}/tri_site_state",
    }


def remote_scan_windows(remote: RemoteSpec, target: str, round_rel: str) -> dict[str, Any]:
    paths = remote_paths(remote.remote_base, target)
    round_path = f"{paths['code']}/{round_rel}"
    script = f"""
$ErrorActionPreference = 'SilentlyContinue'
$round = {ps_quote(round_path)}
$factors = Join-Path $round 'factors'
$done = @()
if (Test-Path $factors) {{
  $done = @(Get-ChildItem -Path $factors -Directory |
    Where-Object {{ Test-Path (Join-Path $_.FullName 'score.parquet') }} |
    Select-Object -ExpandProperty Name |
    Sort-Object -Unique)
}}
$running = @(Get-CimInstance Win32_Process |
  Where-Object {{ $_.CommandLine -and $_.CommandLine -like '*run_factor.py*' -and $_.CommandLine -like '*--filter-exact*' -and $_.CommandLine -like '*legacy_single_factors_daily*' }} |
  ForEach-Object {{
    [pscustomobject]@{{
      pid = $_.ProcessId
      ppid = $_.ParentProcessId
      rss_kb = [int64]($_.WorkingSetSize / 1KB)
      cmdline = $_.CommandLine
    }}
  }})
[pscustomobject]@{{done=$done; running=$running}} | ConvertTo-Json -Compress -Depth 5
"""
    out = powershell(remote, script, timeout=30).strip()
    if not out:
        return {"done": [], "running": {}}
    payload = json.loads(out)
    running_payload = payload.get("running") or []
    if isinstance(running_payload, dict):
        running_payload = [running_payload]
    return {
        "done": sorted({str(item) for item in payload.get("done", []) if str(item)}),
        "running": parse_process_rows(list(running_payload), round_hint=round_rel),
        "progress": remote_progress(remote, target, round_rel),
    }


def remote_progress(remote: RemoteSpec, target: str, round_rel: str, *, tail_lines: int = 2000) -> dict[str, dict[str, Any]]:
    paths = remote_paths(remote.remote_base, target)
    progress_path = f"{paths['code']}/{round_rel}/progress.jsonl"
    if is_windows_remote(remote):
        script = f"""
$p = {ps_quote(progress_path)}
if (Test-Path $p) {{
  Get-Content -Tail {int(tail_lines)} $p
}}
"""
        out = powershell(remote, script, timeout=30)
    else:
        script = f"tail -n {int(tail_lines)} {shlex_quote(progress_path)} 2>/dev/null || true\n"
        out = ssh(remote, script, timeout=30)
    return progress_from_jsonl_lines(out.splitlines())


def remote_scan(remote: RemoteSpec, target: str, round_rel: str) -> dict[str, Any]:
    if is_windows_remote(remote):
        return remote_scan_windows(remote, target, round_rel)
    paths = remote_paths(remote.remote_base, target)
    script = f"""
set -e
ROUND={paths['code']}/{round_rel}
echo __DONE__
find "$ROUND/factors" -mindepth 2 -maxdepth 2 -name score.parquet -printf '%h\\n' 2>/dev/null | sed 's#.*/##' | sort -u || true
echo __RUNNING__
ps -eo pid=,ppid=,stat=,rss=,args= | awk 'index($0,"run_factor.py") && index($0,"--filter-exact") && index($0,"{round_rel}") {{print}}' || true
"""
    out = ssh(remote, script, timeout=30)
    section = ""
    done: set[str] = set()
    running: dict[str, dict[str, Any]] = {}
    for raw in out.splitlines():
        line = raw.strip()
        if line == "__DONE__":
            section = "done"
            continue
        if line == "__RUNNING__":
            section = "running"
            continue
        if not line:
            continue
        if section == "done":
            done.add(line)
        elif section == "running":
            match = re.search(r"--filter-exact\s+(\S+)", line)
            if not match:
                continue
            parts = line.split(maxsplit=4)
            if len(parts) < 5:
                continue
            if "Z" in parts[2] or "T" in parts[2]:
                continue
            running[match.group(1)] = {
                "pid": int(parts[0]),
                "ppid": int(parts[1]),
                "stat": parts[2],
                "rss_kb": int(parts[3]),
            }
    return {"done": sorted(done), "running": running, "progress": remote_progress(remote, target, round_rel)}


def scan_from_previous_status(status: dict[str, Any], site: str) -> dict[str, Any] | None:
    factors = dict(status.get("factors") or {})
    if not factors:
        return None
    done: list[str] = []
    running: dict[str, dict[str, Any]] = {}
    for code, row in factors.items():
        if site in list(row.get("done_sites") or []):
            done.append(code)
        if row.get("running_site") == site:
            info = dict(row.get("running") or {})
            running[code] = info
    if not done and not running:
        return None
    return {"done": sorted(done), "running": running}


def stale_cap_from_previous_status(status: dict[str, Any], site: str, fallback_running: int, error: Exception) -> dict[str, Any]:
    cap = dict((status.get("sites") or {}).get(site) or {})
    running_count = int(cap.get("running_count") or fallback_running)
    return {
        "running_count": running_count,
        "rss_gb": cap.get("rss_gb", 0.0),
        "target_workers": running_count,
        "memory_reserve_gb": cap.get("memory_reserve_gb"),
        "stale": True,
        "error": str(error),
    }


def memory_budget_local(total_gb: float, reserve_gb: float, factor_gb: float, min_workers: int, max_workers: int) -> dict[str, Any]:
    if os.name == "nt":
        running = local_running(Path("factor/research/panyue/legacy_single_factors_daily/rounds/r109"))
        running_rss_gb = sum(float(info.get("rss_kb") or 0) for info in running.values()) / 1024 / 1024
        running_count = len(running)
        slots_by_mem = max(math.floor((float(total_gb) - float(reserve_gb) - running_rss_gb) / max(float(factor_gb), 0.1)), 0)
        target = min(max_workers, max(min_workers, running_count + slots_by_mem))
        return {"running_count": running_count, "rss_gb": round(running_rss_gb, 2), "target_workers": target}
    out = subprocess.run(["ps", "-eo", "comm=,stat=,rss=,args="], text=True, stdout=subprocess.PIPE, check=True).stdout
    running_rss_gb = 0.0
    running_count = 0
    for line in out.splitlines():
        parts = line.split(maxsplit=3)
        if len(parts) < 4:
            continue
        comm, stat_text, rss_text, args_text = parts
        if "Z" in stat_text or "T" in stat_text:
            continue
        argv0 = args_text.split(maxsplit=1)[0] if args_text else ""
        if "python" not in argv0.lower():
            continue
        if "run_factor.py" in args_text and "legacy_single_factors_daily/rounds/r109" in args_text:
            if not rss_text:
                continue
            running_rss_gb += int(rss_text) / 1024 / 1024
            running_count += 1
    slots_by_mem = max(math.floor((float(total_gb) - float(reserve_gb) - running_rss_gb) / max(float(factor_gb), 0.1)), 0)
    target = min(max_workers, max(min_workers, running_count + slots_by_mem))
    return {"running_count": running_count, "rss_gb": round(running_rss_gb, 2), "target_workers": target}


def memory_budget_remote(
    remote: RemoteSpec,
    total_gb: float,
    reserve_gb: float,
    factor_gb: float,
    min_workers: int,
    max_workers: int,
    round_rel: str = "factor/research/panyue/legacy_single_factors_daily/rounds/r109",
) -> dict[str, Any]:
    if is_windows_remote(remote):
        scan = remote_scan_windows(remote, "legacy_single_factors_daily", round_rel)
        running = dict(scan.get("running") or {})
        rss_gb = sum(float(info.get("rss_kb") or 0) for info in running.values()) / 1024 / 1024
        running_count = len(running)
        slots_by_mem = max(math.floor((float(total_gb) - float(reserve_gb) - rss_gb) / max(float(factor_gb), 0.1)), 0)
        target = min(max_workers, max(min_workers, running_count + slots_by_mem))
        return {"running_count": running_count, "rss_gb": round(rss_gb, 2), "target_workers": target}
    script = """
ps -eo comm=,stat=,rss=,args= | awk 'index($0,"run_factor.py") && index($0,"--filter-exact") && index($0,"legacy_single_factors_daily/rounds/r109") {print}'
"""
    out = ssh(remote, script, timeout=30)
    rss_gb = 0.0
    running_count = 0
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(maxsplit=3)
        if len(parts) < 4:
            continue
        comm, stat, rss_text, args_text = parts
        argv0 = args_text.split(maxsplit=1)[0] if args_text else ""
        if "python" not in argv0.lower():
            continue
        if "Z" in stat or "T" in stat:
            continue
        rss_gb += int(rss_text) / 1024 / 1024
        running_count += 1
    slots_by_mem = max(math.floor((float(total_gb) - float(reserve_gb) - rss_gb) / max(float(factor_gb), 0.1)), 0)
    target = min(max_workers, max(min_workers, running_count + slots_by_mem))
    return {"running_count": running_count, "rss_gb": round(rss_gb, 2), "target_workers": target}


def build_status(
    *,
    target: str,
    round_rel: str,
    factors: list[str],
    state_dir: Path,
    scans: dict[str, dict[str, Any]],
    site_caps: dict[str, dict[str, Any]],
    previous_status: dict[str, Any],
) -> dict[str, Any]:
    done_sites: dict[str, list[str]] = {code: [] for code in factors}
    running_by_code: dict[str, dict[str, Any]] = {}
    progress_by_code: dict[str, dict[str, Any]] = {}
    for site, scan in scans.items():
        for code in scan.get("done", []):
            if code in done_sites:
                done_sites[code].append(site)
        for code, info in dict(scan.get("running") or {}).items():
            if code in done_sites:
                running_by_code[code] = {"site": site, **info}
        for code, progress in dict(scan.get("progress") or {}).items():
            if code in done_sites:
                progress_by_code[code] = {"site": site, **dict(progress)}

    previous_rows = dict(previous_status.get("factors") or {})
    rows: dict[str, dict[str, Any]] = {}
    for idx, code in enumerate(factors):
        prev_row = dict(previous_rows.get(code) or {})
        prev_state = str(prev_row.get("state") or "")
        prev_assigned_site = str(prev_row.get("assigned_site") or "")
        if done_sites.get(code):
            state = "done"
            assigned_site = None
            running_site = None
        elif code in running_by_code:
            state = "running"
            assigned_site = running_by_code[code]["site"]
            running_site = running_by_code[code]["site"]
        elif prev_state == "assigned" and prev_assigned_site and done_sites[code] == [] and code not in running_by_code:
            state = "assigned"
            assigned_site = prev_assigned_site
            running_site = None
        elif prev_state == "failed":
            state = "failed"
            assigned_site = None
            running_site = None
        elif prev_state == "done":
            state = "done"
            assigned_site = None
            running_site = None
        else:
            state = "pending"
            assigned_site = None
            running_site = None
        rows[code] = {
            "factor_code": code,
            "order": idx,
            "state": state,
            "assigned_site": assigned_site,
            "running_site": running_site,
            "done_sites": sorted(done_sites.get(code, [])),
            "running": running_by_code.get(code),
            "progress": progress_by_code.get(code),
            "updated_at": utc_now(),
        }
    counts: dict[str, int] = {}
    for row in rows.values():
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    return {
        "version": 1,
        "target": target,
        "round_rel": round_rel,
        "updated_at": utc_now(),
        "counts": counts,
        "sites": site_caps,
        "factors": rows,
    }


def assign_pending(status: dict[str, Any], state_dir: Path, site_order: list[str]) -> int:
    rows = status["factors"]
    assigned = 0
    load_by_site: dict[str, int] = {}
    slots_by_site: dict[str, int] = {}
    for code, row in rows.items():
        site = row.get("assigned_site") or row.get("running_site")
        if row["state"] in {"assigned", "running"} and site:
            load_by_site[site] = load_by_site.get(site, 0) + 1
    for site in site_order:
        cap = status["sites"].get(site, {})
        target_workers = int(cap.get("target_workers") or 0)
        running_count = int(cap.get("running_count") or 0)
        already = max(load_by_site.get(site, 0), running_count)
        slots_by_site[site] = max(target_workers - already, 0)

    pending_codes = [
        code
        for code, row in sorted(rows.items(), key=lambda item: item[1]["order"], reverse=True)
        if row["state"] == "pending"
    ]
    site_idx = 0
    for code in pending_codes:
        sites_with_slots = [site for site in site_order if slots_by_site.get(site, 0) > 0]
        if not sites_with_slots:
            break
        site = sites_with_slots[site_idx % len(sites_with_slots)]
        site_idx += 1
        slots_by_site[site] -= 1
        rows[code]["state"] = "assigned"
        rows[code]["assigned_site"] = site
        rows[code]["updated_at"] = utc_now()
        assigned += 1
    return assigned


def sync_state_to_remote(remote: RemoteSpec, target: str, state_dir: Path) -> None:
    push_state_tar(remote, target, state_dir)


def coordinator(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir)
    ensure_state_dirs(state_dir)
    factor_py = Path(args.factor_py)
    round_dir = Path(args.round_dir)
    factors = factor_codes_from_factor_py(factor_py)
    remotes = [
        remote_with_options(
            parse_remote(item),
            platform=dict(args.remote_platform).get(parse_remote(item).site) if getattr(args, "remote_platform", None) else None,
            remote_base=dict(args.remote_base).get(parse_remote(item).site) if getattr(args, "remote_base", None) else None,
        )
        for item in args.remote
    ]
    site_order = ["local", *[remote.site for remote in remotes]]

    while True:
        previous_status = read_json(state_dir / "factor_status.json", {})
        for remote in remotes:
            try:
                pull_state_tar(remote, args.target, state_dir)
            except Exception as exc:
                print(f"[tri-state] pull state failed site={remote.site}: {exc}", flush=True)
        reserve_by_site = {}
        for site_name in ["local", *[remote.site for remote in remotes]]:
            runtime = read_site_runtime(state_dir, site_name, args.memory_reserve_gb)
            reserve_by_site[site_name] = runtime.get("memory_reserve_gb", args.memory_reserve_gb)

        scans = {
            "local": {
                "done": sorted(local_done_codes(round_dir)),
                "running": local_running(round_dir),
                "progress": local_progress(round_dir),
            }
        }
        site_caps = {
            "local": memory_budget_local(
                args.local_memory_total_gb,
                reserve_by_site.get("local", args.memory_reserve_gb),
                args.factor_memory_gb,
                args.local_min_workers,
                args.local_max_workers,
            )
        }
        site_caps["local"]["memory_reserve_gb"] = reserve_by_site.get("local", args.memory_reserve_gb)
        for remote in remotes:
            try:
                scans[remote.site] = remote_scan(remote, args.target, args.round_rel)
                mem_total = args.remote_memory_total_gb.get(remote.site, 64.0)
                memory_reserve_gb = reserve_by_site.get(remote.site, args.memory_reserve_gb)
                factor_memory_gb = args.factor_memory_gb_by_site.get(remote.site, args.factor_memory_gb)
                remote_min_workers = args.remote_min_workers_by_site.get(remote.site, args.remote_min_workers)
                remote_max_workers = args.remote_max_workers_by_site.get(remote.site, args.remote_max_workers)
                site_caps[remote.site] = memory_budget_remote(
                    remote,
                    mem_total,
                    memory_reserve_gb,
                    factor_memory_gb,
                    remote_min_workers,
                    remote_max_workers,
                    args.round_rel,
                )
                site_caps[remote.site]["memory_reserve_gb"] = memory_reserve_gb
            except Exception as exc:
                previous_scan = scan_from_previous_status(previous_status, remote.site)
                if previous_scan is None:
                    previous_scan = {"done": [], "running": {}}
                running_count = len(previous_scan.get("running") or {})
                print(
                    f"[tri-state] scan failed site={remote.site}; keeping previous snapshot "
                    f"running={running_count}: {exc}",
                    flush=True,
                )
                scans[remote.site] = previous_scan
                site_caps[remote.site] = stale_cap_from_previous_status(previous_status, remote.site, running_count, exc)

        status = build_status(
            target=args.target,
            round_rel=args.round_rel,
            factors=factors,
            state_dir=state_dir,
            scans=scans,
            site_caps=site_caps,
            previous_status=previous_status,
        )
        assigned = assign_pending(status, state_dir, site_order)
        status = build_status(
            target=args.target,
            round_rel=args.round_rel,
            factors=factors,
            state_dir=state_dir,
            scans=scans,
            site_caps=site_caps,
            previous_status=status,
        )
        atomic_write_json(state_dir / "factor_status.json", status)
        for remote in remotes:
            try:
                sync_state_to_remote(remote, args.target, state_dir)
            except Exception as exc:
                print(f"[tri-state] push state failed site={remote.site}: {exc}", flush=True)
        counts = status.get("counts", {})
        print(
            "[tri-state] coordinator "
            f"done={counts.get('done', 0)} running={counts.get('running', 0)} "
            f"assigned={counts.get('assigned', 0)} pending={counts.get('pending', 0)} "
            f"new_assignments={assigned}",
            flush=True,
        )
        if args.once:
            return 0
        sleep_seconds = max(int(args.interval), COORDINATOR_INTERVAL_SECONDS_DEFAULT)
        time.sleep(sleep_seconds)


def child_command(args: argparse.Namespace, code: str) -> list[str]:
    return [
        args.python,
        "agent/skills/factor/backtest/scripts/run_factor.py",
        "--factor-py",
        args.factor_py,
        "--round-dir",
        args.round_dir,
        "--spec-md",
        args.spec_md,
        "--filter-exact",
        code,
        "--workers",
        "1",
        "--progress-every",
        str(args.progress_every),
        "--progress-file",
        f"{args.round_dir}/run_factor_progress_{code}.json",
        "--no-round-metadata",
        "--skip-existing",
        "--skip-temp-matrix-preflight",
        "--skip-post",
        "final_neutralized,industry_group_zscore,market_industry_neutralized,market_neutralized,non_neutralized,pct,pct_nn",
    ]


def worker(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir)
    ensure_state_dirs(state_dir)
    round_dir = Path(args.round_dir)
    children: dict[str, subprocess.Popen] = {}
    announced_done: set[str] = set()
    announced_running: set[str] = set()
    worker_watch_interval = args.worker_interval
    if worker_watch_interval is None:
        worker_watch_interval = args.interval
        if worker_watch_interval > WORKER_INTERVAL_SECONDS_DEFAULT:
            print(
                "[tri-state] worker 巡检周期建议固定为 60s；当前未显式传入 --worker-interval，"
                f"将降频保护到 {WORKER_INTERVAL_SECONDS_DEFAULT}s (当前 --interval={worker_watch_interval})。",
                flush=True,
            )
            worker_watch_interval = WORKER_INTERVAL_SECONDS_DEFAULT
    while True:
        for code in sorted(local_done_codes(round_dir)):
            if code not in announced_done:
                append_event(state_dir, args.site, code, "done")
                announced_done.add(code)
        live = local_running(round_dir)
        for code, info in live.items():
            if code not in announced_running:
                append_event(state_dir, args.site, code, "running", pid=info.get("pid"), rss_kb=info.get("rss_kb"))
                announced_running.add(code)
        for code, proc in list(children.items()):
            ret = proc.poll()
            if ret is None:
                continue
            children.pop(code, None)
            if ret == 0 and (round_dir / "factors" / code / "score.parquet").exists():
                append_event(state_dir, args.site, code, "done", returncode=0)
                announced_done.add(code)
                print(f"[tri-state] done {code}", flush=True)
            elif ret in {-9, 137}:
                runtime = read_site_runtime(state_dir, args.site, args.memory_reserve_gb)
                reserve_gb = float(runtime["memory_reserve_gb"]) + float(args.memory_reserve_step_gb)
                write_site_runtime(state_dir, args.site, {"memory_reserve_gb": reserve_gb, "updated_at": utc_now()})
                append_event(state_dir, args.site, "__site__", "reserve_update", memory_reserve_gb=reserve_gb, reason="worker_killed", killed_factor=code)
                append_event(state_dir, args.site, code, "pending", returncode=ret, reason="killed", memory_reserve_gb=reserve_gb)
                announced_running.discard(code)
                print(f"[tri-state] killed {code} rc={ret}; reserve_gb={reserve_gb}", flush=True)
            else:
                append_event(state_dir, args.site, code, "failed", returncode=ret)
                print(f"[tri-state] failed {code} rc={ret}", flush=True)

        status = read_json(state_dir / "factor_status.json", {})
        rows = dict(status.get("factors") or {})
        live = local_running(round_dir)
        runtime = read_site_runtime(state_dir, args.site, args.memory_reserve_gb)
        budget = memory_budget_local(
            args.memory_total_gb,
            float(runtime["memory_reserve_gb"]),
            args.factor_memory_gb,
            args.min_workers,
            args.max_workers,
        )
        slots = max(int(budget["target_workers"]) - int(budget["running_count"]), 0)
        assigned_codes = [
            code
            for code, row in sorted(rows.items(), key=lambda item: item[1].get("order", 0), reverse=True)
            if row.get("state") == "assigned"
            and row.get("assigned_site") == args.site
            and code not in children
            and code not in live
            and not (round_dir / "factors" / code / "score.parquet").exists()
        ]
        for code in assigned_codes[:slots]:
            cmd = child_command(args, code)
            proc = subprocess.Popen(cmd, cwd=str(ROOT))
            children[code] = proc
            append_event(state_dir, args.site, code, "running", pid=proc.pid)
            print(f"[tri-state] dispatch {code} pid={proc.pid}", flush=True)
        if args.once:
            return 0
        watch_interval = worker_watch_interval
        sleep_seconds = _interval_or_default(watch_interval, WORKER_INTERVAL_SECONDS_DEFAULT, WORKER_INTERVAL_SECONDS_DEFAULT)
        time.sleep(sleep_seconds)


def status_cmd(args: argparse.Namespace) -> int:
    state = read_json(Path(args.state_dir) / "factor_status.json", {})
    if getattr(args, "progress", False):
        live_local_progress: dict[str, dict[str, Any]] = {}
        round_rel = str(state.get("round_rel") or "")
        if round_rel:
            round_dir = ROOT / round_rel
            if round_dir.exists():
                live_local_progress = local_progress(round_dir)
        rows = []
        for code, row in sorted(dict(state.get("factors") or {}).items(), key=lambda item: item[1].get("order", 0)):
            if row.get("state") not in {"running", "assigned"}:
                continue
            site = row.get("running_site") or row.get("assigned_site")
            progress = dict(row.get("progress") or {})
            if site == "local" and code in live_local_progress:
                progress = dict(live_local_progress[code])
            total = progress.get("total")
            done = progress.get("done")
            pct = None
            try:
                if total:
                    pct = round(float(done or 0) / float(total) * 100, 2)
            except (TypeError, ValueError, ZeroDivisionError):
                pct = None
            rows.append({
                "factor_code": code,
                "state": row.get("state"),
                "site": site,
                "done": done,
                "total": total,
                "pct": pct,
                "current_date": progress.get("current_date"),
                "dates_per_sec": progress.get("dates_per_sec"),
                "progress_ts": progress.get("ts"),
            })
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    print(json.dumps({
        "updated_at": state.get("updated_at"),
        "counts": state.get("counts"),
        "sites": state.get("sites"),
    }, ensure_ascii=False, indent=2))
    return 0


def parse_memory_totals(values: list[str]) -> dict[str, float]:
    out: dict[str, float] = {}
    for item in values:
        if "=" not in item:
            raise ValueError("--remote-memory-total-gb must be SITE=GB")
        site, value = item.split("=", 1)
        out[site] = float(value)
    return out


def parse_key_values(values: list[str], *, flag: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in values:
        if "=" not in item:
            raise ValueError(f"{flag} must be SITE=VALUE")
        site, value = item.split("=", 1)
        out[site] = value
    return out


def parse_int_key_values(values: list[str], *, flag: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for item in values:
        if "=" not in item:
            raise ValueError(f"{flag} must be SITE=INT")
        site, value = item.split("=", 1)
        out[site] = int(value)
    return out


def parse_float_key_values(values: list[str], *, flag: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for item in values:
        if "=" not in item:
            raise ValueError(f"{flag} must be SITE=FLOAT")
        site, value = item.split("=", 1)
        out[site] = float(value)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Tri-site factor status table scheduler")
    sub = parser.add_subparsers(dest="cmd", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--target", required=True)
    common.add_argument("--round-rel", required=True)
    common.add_argument("--round-dir", required=True)
    common.add_argument("--factor-py", required=True)
    common.add_argument("--spec-md", required=True)
    common.add_argument("--state-dir", required=True)
    common.add_argument("--once", action="store_true")

    p = sub.add_parser("coordinator", parents=[common])
    p.add_argument("--remote", action="append", default=[], help="site=user@host:port[:password]")
    p.add_argument("--remote-platform", action="append", default=[], help="SITE=linux|windows")
    p.add_argument("--remote-base", action="append", default=[], help="SITE=/root/autodl-tmp/aqh or SITE=D:/aqh")
    p.add_argument("--memory-reserve-gb", type=float, default=5.0)
    p.add_argument("--memory-reserve-step-gb", type=float, default=1.0)
    p.add_argument("--factor-memory-gb", type=float, default=5.0)
    p.add_argument("--factor-memory-gb-by-site", action="append", default=[], help="SITE=GB")
    p.add_argument("--local-memory-total-gb", type=float, default=32.0)
    p.add_argument("--local-min-workers", type=int, default=3)
    p.add_argument("--local-max-workers", type=int, default=6)
    p.add_argument("--remote-min-workers", type=int, default=8)
    p.add_argument("--remote-max-workers", type=int, default=12)
    p.add_argument("--remote-min-workers-by-site", action="append", default=[], help="SITE=INT")
    p.add_argument("--remote-max-workers-by-site", action="append", default=[], help="SITE=INT")
    p.add_argument("--remote-memory-total-gb", action="append", default=[], help="SITE=GB")
    p.add_argument(
        "--interval",
        type=int,
        default=COORDINATOR_INTERVAL_SECONDS_DEFAULT,
        help="coordinator 全局状态轮询周期（秒），建议 1800，降低 token 消耗",
    )
    p.set_defaults(func=coordinator)

    p = sub.add_parser("worker", parents=[common])
    p.add_argument("--site", required=True)
    p.add_argument("--python", default=".venv/bin/python3")
    p.add_argument("--memory-total-gb", type=float, default=32.0)
    p.add_argument("--memory-reserve-gb", type=float, default=5.0)
    p.add_argument("--memory-reserve-step-gb", type=float, default=1.0)
    p.add_argument("--factor-memory-gb", type=float, default=5.0)
    p.add_argument("--min-workers", type=int, default=3)
    p.add_argument("--max-workers", type=int, default=3)
    p.add_argument("--progress-every", type=int, default=20)
    p.add_argument(
        "--interval",
        type=int,
        default=WORKER_INTERVAL_SECONDS_DEFAULT,
        help="（兼容字段）终端值守循环周期（秒），建议 60，按机器内 worker 进度巡检",
    )
    p.add_argument(
        "--worker-interval",
        type=int,
        default=None,
        help="按机器内 worker 进度巡检周期（秒），建议 60（与 --interval 等价，新增字段）",
    )
    p.set_defaults(func=worker)

    p = sub.add_parser("status")
    p.add_argument("--state-dir", required=True)
    p.add_argument("--progress", action="store_true")
    p.set_defaults(func=status_cmd)

    args = parser.parse_args()
    if getattr(args, "remote_memory_total_gb", None) is not None:
        args.remote_memory_total_gb = parse_memory_totals(args.remote_memory_total_gb)
    if getattr(args, "remote_platform", None) is not None:
        args.remote_platform = parse_key_values(args.remote_platform, flag="--remote-platform")
    if getattr(args, "remote_base", None) is not None:
        args.remote_base = parse_key_values(args.remote_base, flag="--remote-base")
    if getattr(args, "remote_min_workers_by_site", None) is not None:
        args.remote_min_workers_by_site = parse_int_key_values(args.remote_min_workers_by_site, flag="--remote-min-workers-by-site")
    if getattr(args, "remote_max_workers_by_site", None) is not None:
        args.remote_max_workers_by_site = parse_int_key_values(args.remote_max_workers_by_site, flag="--remote-max-workers-by-site")
    if getattr(args, "factor_memory_gb_by_site", None) is not None:
        args.factor_memory_gb_by_site = parse_float_key_values(args.factor_memory_gb_by_site, flag="--factor-memory-gb-by-site")
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
