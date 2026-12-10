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
Session run dir (non-persistent, gitignored): logs/bastion/<remote>/ for the
default session, or logs/bastion/<remote>/<session>/ for an explicitly named
parallel session.  Named sessions are isolated: reconnecting ``ecs`` must not
tear down a live ``rtx5000`` shell on the same configured bastion remote.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
from aqh_bastion_session import (  # noqa: E402  (local sibling module)
    KEYS,
    alive,
    clean,
    paths,
    read_pid,
    render_screen,
)

_SKILL_DIR = _HERE.parent


def _resolve_workspace_root() -> Path:
    """Resolve project root without assuming a fixed directory depth."""
    for env_key in ("AQH_WORKSPACE_ROOT", "AQH_PROJECT_ROOT"):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            return Path(val).expanduser().resolve()
    for base in (Path.cwd().resolve(), _HERE):
        for cand in (base, *base.parents):
            if (cand / "config" / "auto_compute.yaml").is_file() or (cand / "config" / "settings.yaml").is_file():
                return cand
    for base in (Path.cwd().resolve(), _HERE):
        for cand in (base, *base.parents):
            if (cand / ".git").exists():
                return cand
    return Path.cwd().resolve()


def _resolve_config_path(root: Path) -> Path:
    explicit = (os.environ.get("AQH_BASTION_CONFIG") or "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()
    for cand in (
        root / "config" / "auto_compute.yaml",
        _SKILL_DIR / "config.yaml",
        _SKILL_DIR / "auto_compute.yaml",
    ):
        if cand.is_file():
            return cand
    return root / "config" / "auto_compute.yaml"


ROOT = _resolve_workspace_root()
CONFIG = _resolve_config_path(ROOT)
SETTINGS_FILES = (ROOT / "config" / "settings.yaml", ROOT / "config" / "settings.example.yaml")
_USER_PLACEHOLDERS = {"", "<user>", "<用户名>", "<本人cpu用户名>"}
_PROJECT_PLACEHOLDERS = {"", "<project>", "<项目名>"}


def _resolve_project_user() -> str:
    """Resolve current user from env or config/settings.yaml#project.user."""
    for env_key in ("AQH__PROJECT__USER", "AQH_USER"):
        val = (os.environ.get(env_key) or "").strip()
        if val and val.lower() not in _USER_PLACEHOLDERS:
            return val
    try:
        import yaml
    except ImportError:
        return ""
    for cfg_path in SETTINGS_FILES:
        if not cfg_path.is_file():
            continue
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        val = str(((cfg.get("project") or {}).get("user") or "")).strip()
        if val and val.lower() not in _USER_PLACEHOLDERS:
            return val
    return ""


def _resolve_project_name(aliyuncs_cfg: dict | None = None) -> str:
    """Resolve remote workspace project directory name."""
    for env_key in ("AQH_PROJECT", "AQH__PROJECT__NAME"):
        val = (os.environ.get(env_key) or "").strip()
        if val and val.lower() not in _PROJECT_PLACEHOLDERS:
            return val
    cfg_proj = str((aliyuncs_cfg or {}).get("project") or "").strip()
    if cfg_proj and cfg_proj.lower() not in _PROJECT_PLACEHOLDERS:
        return cfg_proj
    try:
        import yaml
        for cfg_path in SETTINGS_FILES:
            if not cfg_path.is_file():
                continue
            cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
            val = str(((cfg.get("project") or {}).get("name") or "")).strip()
            if val and val.lower() not in _PROJECT_PLACEHOLDERS:
                return val
    except Exception:
        pass
    return "aqh" if ROOT.name.lower() in {"alchemistquanthub", "aqh"} else (ROOT.name or "aqh")


def _expand_user_token(value: str, user: str, project: str = "") -> str:
    out = value.replace("<user>", user).replace("<用户名>", user)
    if project:
        out = out.replace("<project>", project).replace("<项目名>", project)
    return out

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


def default_remote() -> str:
    """The sole configured remote; several remotes require an explicit --remote."""
    import yaml

    with open(CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    remotes = ((cfg.get("aliyuncs") or {}).get("remotes") or {})
    if len(remotes) == 1:
        return next(iter(remotes))
    raise SystemExit(
        f"[bastion] {len(remotes)} remotes under aliyuncs.remotes in {CONFIG}; "
        "pass --remote <key>"
    )


def load_asset(remote: str, line: int) -> dict:
    """Resolve a curses menu line to its stable configured asset contract."""
    ssh = load_remote(remote)
    machines = ssh.get("machines") or {}
    node = machines.get(f"{line:03d}") if isinstance(machines, dict) else None
    if not isinstance(node, dict) or not node.get("role"):
        raise SystemExit(
            f"[bastion] asset line {line} is not configured for remote {remote!r}"
        )
    return {
        "line": int(line),
        "asset_key": f"{line:03d}",
        "name": node.get("name", ""),
        "ip": node.get("ip", ""),
        "port": int(node.get("port", 22)),
        "role": node["role"],
        "login_user": node.get("login_user", "root"),
        # every task runs under the personal account, not the asset login user
        "run_as": node.get("run_as", ssh.get("run_as", "")),
    }


def load_lakebase() -> dict:
    """Load lakebase storage config (mount paths, personal namespace, remote_base, shared data dir).

    Supports ``<user>`` placeholder expansion and falls back to
    ``AQH__PROJECT__USER`` / ``AQH_USER`` / ``config/settings.yaml#project.user``
    when ``aliyuncs.lakebase.personal_ns`` is empty or ``<user>``.
    """
    import yaml

    with open(CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    aliyuncs = cfg.get("aliyuncs") or {}
    lb = aliyuncs.get("lakebase") or {}
    raw_ns = str(lb.get("personal_ns") or "").strip().strip("/")
    personal_ns = (
        _resolve_project_user()
        if raw_ns.lower() in _USER_PLACEHOLDERS
        else raw_ns
    )
    # No fallback to any hardcoded username: missing user must fail closed.
    if not personal_ns:
        raise SystemExit(
            f"[bastion] personal user is not set: configure aliyuncs.lakebase.personal_ns in {CONFIG}, "
            "project.user in config/settings.yaml, or set AQH__PROJECT__USER / AQH_USER"
        )
    mount = str(lb.get("cloud_host_mount", "/lakebase")).rstrip("/") or "/lakebase"
    project = _resolve_project_name(aliyuncs)
    default_remote_base = f"{mount}/{personal_ns}/workspace/{project}"
    raw_remote_base = str(aliyuncs.get("remote_base") or default_remote_base).strip()
    remote_base = _expand_user_token(raw_remote_base, personal_ns, project).rstrip("/")
    personal_prefix = f"{mount}/{personal_ns}/"
    if not (remote_base + "/").startswith(personal_prefix):
        raise SystemExit(
            f"[bastion] aliyuncs.remote_base must stay inside personal dir {personal_prefix!r}: "
            f"got {remote_base!r}"
        )
    return {
        "cloud_host_mount": mount,
        "gpu_pod_mount": str(lb.get("gpu_pod_mount", "/lakebase")).rstrip("/") or "/lakebase",
        "personal_ns": personal_ns,
        "remote_base": remote_base,
        "shared_data_dir": lb.get("shared_data_dir", "public"),
    }


def load_gpu_k8s() -> dict:
    """Load GPU K8s config (preferred pod, namespace, container name)."""
    import yaml

    with open(CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    k8s = (cfg.get("aliyuncs") or {}).get("gpu_k8s") or {}
    kubectl = str(k8s.get("kubectl") or "kubectl").strip()
    if kubectl not in ("kubectl", "sudo -n kubectl"):
        raise SystemExit(f"[gpu] unsupported gpu_k8s.kubectl: {kubectl!r}")
    return {
        "pod": k8s.get("pod") or k8s.get("default_pod", ""),
        "namespace": k8s.get("namespace", "nffund"),
        "container": k8s.get("container", "openclip"),
        "kubectl": kubectl,
    }


def _k8s_name(value: str, label: str) -> str:
    """Reject shell syntax in Kubernetes resource names before PTY injection."""
    if not value or len(value) > 253 or not _K8S_NAME_RE.fullmatch(value):
        raise SystemExit(f"[gpu] invalid Kubernetes {label}: {value!r}")
    return value


def _validated_session(session: str) -> str:
    value = session or "default"
    if not re.fullmatch(
        r"[A-Za-z0-9](?:[A-Za-z0-9_.-]*[A-Za-z0-9])?", value
    ):
        raise SystemExit(f"[bastion] invalid session key: {value!r}")
    return value


def default_rundir(remote: str, session: str = "default") -> str:
    session = _validated_session(session)
    base = ROOT / "logs" / "bastion" / remote
    return str(base if session == "default" else base / session)


def _session_name(a: argparse.Namespace) -> str:
    return _validated_session(getattr(a, "session", "default"))


def _rundir(a: argparse.Namespace) -> str:
    session = _session_name(a)
    rundir = a.run or default_rundir(a.remote, session)
    _assert_rundir_access(a.remote, session, rundir)
    return rundir


def _session_registry_paths(remote: str, session: str = "default") -> tuple[Path, Path]:
    """Return one active-session registry/lock for ``(remote, session)``."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", remote):
        raise SystemExit(f"[bastion] invalid remote key: {remote!r}")
    session = _validated_session(session)
    base = ROOT / "logs" / "bastion" / ".sessions"
    stem = remote if session == "default" else f"{remote}.{session}"
    return base / f"{stem}.active", base / f"{stem}.lock"


@contextlib.contextmanager
def _session_registry_lock(remote: str, session: str = "default"):
    """Serialize login/logout arbitration for one named remote session."""
    import fcntl

    active_path, lock_path = _session_registry_paths(remote, session)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield active_path


def _read_registered_rundir(active_path: Path) -> str:
    try:
        value = active_path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return ""
    return os.path.abspath(value) if value else ""


def _registered_session_for_rundir(remote: str, rundir: str) -> str:
    """Return the session slot that currently registers ``rundir``."""
    target = os.path.abspath(rundir)
    base = ROOT / "logs" / "bastion" / ".sessions"
    if not base.exists():
        return ""
    default_name = f"{remote}.active"
    prefix = f"{remote}."
    for active_path in base.glob(f"{remote}*.active"):
        if _read_registered_rundir(active_path) != target:
            continue
        name = active_path.name
        if name == default_name:
            return "default"
        if name.startswith(prefix) and name.endswith(".active"):
            return name[len(prefix):-len(".active")]
    return ""


def _owner_marker_path(rundir: str) -> Path:
    return Path(rundir) / ".aqh-bastion-session.json"


def _read_rundir_owner(rundir: str) -> tuple[str, str] | None:
    try:
        payload = json.loads(_owner_marker_path(rundir).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError) as exc:
        raise SystemExit(f"[bastion] invalid rundir owner marker: {rundir} ({exc})") from exc
    if not isinstance(payload, dict):
        raise SystemExit(f"[bastion] invalid rundir owner marker: {rundir}")
    return str(payload.get("remote", "")), str(payload.get("session", ""))


def _assert_rundir_access(remote: str, session: str, rundir: str) -> None:
    """Reject a custom rundir owned/registered by another named slot."""
    expected = (remote, session)
    owner = _read_rundir_owner(rundir)
    if owner is not None and owner != expected:
        raise SystemExit(
            f"[bastion] rundir belongs to remote/session={owner}: {rundir}"
        )
    registered = _registered_session_for_rundir(remote, rundir)
    if registered and registered != session:
        raise SystemExit(
            f"[bastion] rundir is registered by session={registered!r}: {rundir}"
        )


def _claim_rundir(remote: str, session: str, rundir: str) -> None:
    """Atomically claim a run directory for exactly one named slot."""
    _assert_rundir_access(remote, session, rundir)
    Path(rundir).mkdir(parents=True, exist_ok=True)
    marker = _owner_marker_path(rundir)
    payload = json.dumps(
        {"remote": remote, "session": session},
        ensure_ascii=False,
        sort_keys=True,
    ) + "\n"
    try:
        fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        _assert_rundir_access(remote, session, rundir)
        return
    try:
        os.write(fd, payload.encode("utf-8"))
    finally:
        os.close(fd)


def _release_rundir_claim(remote: str, session: str, rundir: str) -> None:
    owner = _read_rundir_owner(rundir)
    if owner == (remote, session):
        _owner_marker_path(rundir).unlink(missing_ok=True)


def _asset_marker_path(rundir: str) -> Path:
    return Path(rundir) / "selected_asset.json"


def _record_selected_asset(rundir: str, remote: str, line: int) -> dict:
    asset = load_asset(remote, line)
    payload = {
        **asset,
        "remote": remote,
        "shell_user": asset["login_user"],
        "selected_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    target = _asset_marker_path(rundir)
    tmp = target.with_name(f"{target.name}.tmp-{os.getpid()}")
    try:
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return payload


def _read_selected_asset(rundir: str) -> dict:
    try:
        payload = json.loads(_asset_marker_path(rundir).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SystemExit(
            "[bastion] selected asset identity is missing — reconnect with login+mfa"
        ) from exc
    except (OSError, ValueError, TypeError) as exc:
        raise SystemExit(f"[bastion] selected asset marker is invalid: {exc}") from exc
    if not isinstance(payload, dict) or not payload.get("role"):
        raise SystemExit("[bastion] selected asset marker is invalid")
    return payload


def _register_rundir(active_path: Path, rundir: str) -> None:
    """Atomically publish the sole managed shell session for a remote."""
    active_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = active_path.with_name(f"{active_path.name}.tmp-{os.getpid()}")
    tmp.write_text(os.path.abspath(rundir) + "\n", encoding="utf-8")
    os.replace(tmp, active_path)


def _stop_session(rundir: str) -> None:
    subprocess.run(
        [sys.executable, str(_HERE / "aqh_bastion_session.py"), "--run", rundir, "stop"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )


def _replace_registered_session_locked(active_path: Path, remote: str, rundir: str) -> None:
    """Replace the registered shell while the caller holds the remote lock."""
    current = os.path.abspath(rundir)
    previous = _read_registered_rundir(active_path)
    if previous and previous != current:
        previous_pid = read_pid(paths(previous))
        if alive(previous_pid):
            print(
                f"[login] replacing existing {remote} session "
                f"(daemon pid={previous_pid}, run={previous})"
            )
            _stop_session(previous)
    _stop_session(current)
    _register_rundir(active_path, current)


def _replace_registered_session(remote: str, rundir: str, session: str = "default") -> None:
    """Replace only the shell registered for ``(remote, session)``."""
    with _session_registry_lock(remote, session) as active_path:
        _replace_registered_session_locked(active_path, remote, rundir)


def _clear_registered_session(remote: str, rundir: str, session: str = "default") -> None:
    """Clear the registry only if it still points at this exact session."""
    current = os.path.abspath(rundir)
    with _session_registry_lock(remote, session) as active_path:
        if _read_registered_rundir(active_path) == current:
            active_path.unlink(missing_ok=True)


def _write_fifo(rundir: str, data: bytes) -> None:
    p = paths(rundir)
    if not alive(read_pid(p)):
        raise SystemExit("[bastion] no live session — run `login` first")
    try:
        fd = os.open(p["fifo"], os.O_WRONLY | os.O_NONBLOCK)
    except OSError as exc:
        raise SystemExit("[bastion] session FIFO is not writable — reconnect with a fresh rundir") from exc
    try:
        written = os.write(fd, data)
        if written != len(data):
            raise SystemExit(
                f"[bastion] short FIFO write ({written}/{len(data)}) — reconnect with a fresh rundir"
            )
    except BlockingIOError as exc:
        raise SystemExit("[bastion] session FIFO is busy — retry after checking session status") from exc
    finally:
        os.close(fd)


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
# --------------------------------------------------------------------------- #
# session policy, I/O serialisation, health probes
# --------------------------------------------------------------------------- #
_RUN_AS_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
_WHOAMI_RE = re.compile(r"__AQH_WHOAMI__([A-Za-z0-9_.-]+)__")
_held_io_locks: set[str] = set()


class LockBusy(RuntimeError):
    """Another process is driving the same PTY session."""


def session_policy(remote: str) -> dict:
    """Connection policy for one bastion remote (ssh keepalive + reconnect)."""
    ssh = load_remote(remote)
    ka = ssh.get("keepalive") or {}
    pol = ssh.get("session") or {}
    return {
        "server_alive_interval": int(ka.get("server_alive_interval", 30)),
        "server_alive_count_max": int(ka.get("server_alive_count_max", 10)),
        "auto_reconnect": bool(pol.get("auto_reconnect", True)),
        "app_keepalive_sec": int(pol.get("app_keepalive_sec", 0)),
        "keeper_hours": float(pol.get("keeper_hours", 12)),
        "keeper_interval_sec": int(pol.get("keeper_interval_sec", 30)),
        "mfa_source": str(ssh.get("mfa_source", "totp_keychain")),
    }


@contextlib.contextmanager
def io_lock(rundir: str, timeout: float = 300.0):
    """Serialise every PTY writer (agents, keeper) on one session.

    Two writers on one FIFO interleave keystrokes and steal each other's
    completion sentinel.  The lock is re-entrant inside one process so a
    command may auto-reconnect while already holding it.
    """
    import fcntl

    key = os.path.abspath(rundir)
    if key in _held_io_locks:
        yield
        return
    Path(key).mkdir(parents=True, exist_ok=True)
    fh = open(Path(key) / "io.lock", "a+", encoding="utf-8")
    deadline = time.time() + max(0.0, timeout)
    try:
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() >= deadline:
                    raise LockBusy(f"session busy: {key}")
                time.sleep(0.2)
        _held_io_locks.add(key)
        try:
            yield
        finally:
            _held_io_locks.discard(key)
    finally:
        fh.close()


_MENU_RE = re.compile(r"name-asc|\[USM\]|Connection closed by foreign host")
# bash prompts as they start a line: "[<user>@quant-host01 ~]$ ..." (Alinux
# default PS1) or "root@pod:/# ..." (Debian-style); text may follow the glyph.
_PROMPT_LINE_RE = re.compile(r"^\s*(?:\[[^\]\s@]+@[^\]\s]+[^\]]*\]|[^\s@]+@[^\s:]+:\S*)\s?[#$]")


def dropped_to_menu(rundir: str) -> bool:
    """True when the asset hop closed and the bastion is back at its menu.

    The outer ssh to the bastion survives such a drop, so daemon/child checks
    still look healthy; only the screen tells that commands would be typed
    into the asset menu's search box.
    """
    lp = paths(rundir)["log"]
    try:
        size = os.path.getsize(lp)
        with open(lp, "rb") as f:
            f.seek(max(0, size - 8192))
            lines = clean(f.read()).split("\n")
    except OSError:
        return False
    menu = max((i for i, ln in enumerate(lines) if _MENU_RE.search(ln)), default=-1)
    prompt = max((i for i, ln in enumerate(lines) if _PROMPT_LINE_RE.search(ln)), default=-1)
    return menu > prompt


def session_ready(rundir: str) -> bool:
    """Daemon alive, ssh child alive, asset selected, not back at the menu."""
    p = paths(rundir)
    return (
        alive(read_pid(p))
        and not os.path.exists(p["exit"])
        and _asset_marker_path(rundir).exists()
        and not dropped_to_menu(rundir)
    )


def probe_user(rundir: str, timeout: float = 10.0) -> str:
    """Return ``whoami`` of the live shell, or '' when it does not answer."""
    since = _log_size(rundir)
    try:
        _write_fifo(rundir, b'echo "__AQH_WHO""AMI__$(whoami)__"\r')
    except SystemExit:
        return ""
    if not _wait(rundir, _WHOAMI_RE.pattern, timeout=timeout, since=since):
        return ""
    m = _WHOAMI_RE.search(_read_new(rundir, since))
    return m.group(1) if m else ""


def _update_asset_marker(rundir: str, **fields) -> None:
    payload = _read_selected_asset(rundir)
    payload.update(fields)
    target = _asset_marker_path(rundir)
    tmp = target.with_name(f"{target.name}.tmp-{os.getpid()}")
    try:
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def become_user(rundir: str) -> int:
    """Switch the asset shell from its bastion login account to ``run_as``.

    The bastion lands on the asset as root; all work must run under the
    personal account (``su - <run_as>``, root needs no password).  Verified by
    an explicit whoami probe instead of trusting the prompt glyph.
    """
    asset = _read_selected_asset(rundir)
    run_as = asset.get("run_as") or ""
    if not run_as:
        return 0
    if not _RUN_AS_RE.fullmatch(run_as):
        raise SystemExit(f"[su] invalid run_as account: {run_as!r}")
    user = probe_user(rundir)
    if user == run_as:
        _update_asset_marker(rundir, shell_user=run_as)
        return 0
    if user != "root":
        print(f"[su] shell user is {user or 'unknown'!r}; refusing to su without root")
        return 1
    since = _log_size(rundir)
    _write_fifo(rundir, f"su - {run_as}".encode() + b"\r")
    _wait(rundir, r"\$\s*$", timeout=15, since=since)
    user = probe_user(rundir)
    if user != run_as:
        print(f"[su] switch to {run_as} failed (whoami={user or 'no answer'}) — check `screen`")
        return 1
    _update_asset_marker(rundir, shell_user=run_as)
    print(f"[su] now running as {run_as}")
    return 0


# --------------------------------------------------------------------------- #
# high-level ops
# --------------------------------------------------------------------------- #
def _login_core(remote: str, session: str, rundir: str) -> int:
    """Start ssh in a fresh PTY daemon and stop at the MFA prompt."""
    ssh = load_remote(remote)
    pol = session_policy(remote)
    _claim_rundir(remote, session, rundir)
    _asset_marker_path(rundir).unlink(missing_ok=True)
    host, port, user = ssh["host"], ssh.get("port", 22), ssh.get("user", "root")
    # ServerAliveCountMax: the bastion answers keepalive@openssh.com (verified
    # 2026-11-18), so only a real path stall trips it.  A tolerance of minutes
    # rides out proxy/Wi-Fi hiccups that a 3x30 s budget turned into drops.
    # EnableEscapeCommandline: OpenSSH >=9.2 默认禁用 ~C, 打开以支持运行中动态加 -L 端口转发
    ssh_cmd = (
        f"ssh -p {port} -o StrictHostKeyChecking=accept-new -o ConnectTimeout=20 "
        f"-o ServerAliveInterval={pol['server_alive_interval']} "
        f"-o ServerAliveCountMax={pol['server_alive_count_max']} -o TCPKeepAlive=yes "
        f"-o EnableEscapeCommandline=yes {user}@{host}"
    )
    # One managed shell per named session.  Hold the scoped registry lock
    # through daemon startup so two logins cannot race for the same name.
    with _session_registry_lock(remote, session) as active_path:
        _replace_registered_session_locked(active_path, remote, rundir)
        started = subprocess.run(
            [
                sys.executable,
                str(_HERE / "aqh_bastion_session.py"),
                "--run", rundir,
                "start",
                "--cmd", ssh_cmd,
            ],
            check=False,
        )
    if started.returncode != 0:
        _clear_registered_session(remote, rundir, session)
        _release_rundir_claim(remote, session, rundir)
        return 1
    if not _wait(rundir, r"Mfa Code|Two-Step|Please Input", timeout=25):
        print("[login] did NOT reach MFA prompt in time — check `screen`")
        _stop_session(rundir)
        _clear_registered_session(remote, rundir, session)
        _release_rundir_claim(remote, session, rundir)
        return 1
    return 0


def _mfa_core(remote: str, rundir: str, code: str, line: int) -> int:
    """Submit one MFA code, select the asset line, record its identity."""
    if not re.fullmatch(r"\d{6}", code or ""):
        raise SystemExit("[mfa] MFA code must be exactly six digits")
    since = _log_size(rundir)
    _write_fifo(rundir, code.encode() + b"\r")
    if not _wait(rundir, r"\[Search\]|NUM +NAME|name-asc|launch-advisor|instances", timeout=20, since=since):
        print("[mfa] MFA sent but asset menu not detected — check `screen` (code may be wrong/expired)")
        return 1
    print("[mfa] MFA accepted, asset menu is up — selecting asset")
    rc = _select_asset(rundir, line)
    if rc == 0:
        asset = _record_selected_asset(rundir, remote, line)
        print(
            f"[mfa] selected asset {asset['asset_key']} "
            f"{asset['name']} role={asset['role']}"
        )
    return rc


def cmd_login(a: argparse.Namespace) -> int:
    session = _session_name(a)
    rundir = _rundir(a)
    rc = _login_core(a.remote, session, rundir)
    if rc:
        return rc
    print(f"[login] session live at {rundir}")
    print("[login] >>> MFA prompt is up. Prefer `connect` (Keychain TOTP, fully automatic); manual:")
    session_arg = "" if session == "default" else f" --session {session}"
    run_arg = f" --run {rundir!r}" if a.run else ""
    print(
        f"[login]        aqh_bastion.py mfa --code-stdin --remote {a.remote}"
        f"{session_arg}{run_arg}"
    )
    return 0


def cmd_mfa(a: argparse.Namespace) -> int:
    load_remote(a.remote)
    rundir = _rundir(a)
    _claim_rundir(a.remote, _session_name(a), rundir)
    if bool(a.code) == bool(a.code_stdin):
        raise SystemExit("[mfa] provide exactly one of <CODE> or --code-stdin")
    code = sys.stdin.readline().strip() if a.code_stdin else a.code
    rc = _mfa_core(a.remote, rundir, code, a.line)
    code = ""
    if rc == 0 and not getattr(a, "no_su", False):
        rc = become_user(rundir)
    return rc


def connect_locked(remote: str, session: str, rundir: str, line: int,
                   attempts: int = 3, log=print) -> int:
    """Fully automatic (re)connect: ssh -> Keychain TOTP -> asset -> su.

    Caller must hold ``io_lock(rundir)``.  Each attempt uses a never-used
    TOTP window (mfa_totp.claim_code), so concurrent or retried logins can
    not burn the same code.
    """
    import mfa_totp

    if session_policy(remote)["mfa_source"] != "totp_keychain":
        log("[connect] mfa_source is not totp_keychain; use login + mfa manually")
        return 2
    for attempt in range(1, attempts + 1):
        if attempt > 1:
            time.sleep(min(30, 5 * attempt))
        log(f"[connect] attempt {attempt}/{attempts}: ssh -> MFA prompt")
        if _login_core(remote, session, rundir):
            continue
        try:
            code = mfa_totp.claim_code(min_remaining=8)
        except mfa_totp.TotpError as exc:
            log(f"[connect] TOTP unavailable: {exc}")
            return 2
        rc = _mfa_core(remote, rundir, code, line)
        code = ""
        if rc:
            continue
        if become_user(rundir):
            continue
        log(f"[connect] ready: {rundir}")
        return 0
    log("[connect] FAILED after retries — inspect `screen`")
    return 1


def _last_line(rundir: str) -> int:
    try:
        return int(_read_selected_asset(rundir).get("line", 1))
    except SystemExit:
        return 1


def ensure_session(a: argparse.Namespace, rundir: str) -> None:
    """Auto-heal a dead session before a command touches the PTY."""
    if session_ready(rundir):
        return
    if getattr(a, "no_reconnect", False) or not session_policy(a.remote)["auto_reconnect"]:
        raise SystemExit("[bastion] session is not connected — run `connect`")
    print("[ensure] session not connected -> automatic reconnect (Keychain TOTP)")
    rc = connect_locked(a.remote, _session_name(a), rundir, _last_line(rundir))
    if rc:
        raise SystemExit(f"[ensure] automatic reconnect failed (rc={rc})")


def cmd_connect(a: argparse.Namespace) -> int:
    """Idempotent: reuse a healthy session, otherwise reconnect automatically."""
    rundir = _rundir(a)
    if not a.force and session_ready(rundir):
        asset = _read_selected_asset(rundir)
        want = asset.get("run_as") or ""
        user = probe_user(rundir)
        if user and (not want or user == want):
            print(f"[connect] already connected as {user} "
                  f"(asset {asset.get('asset_key')} {asset.get('name')})")
            return 0
        print(f"[connect] live PTY but shell answered {user or 'nothing'!r}; reconnecting")
    return connect_locked(a.remote, _session_name(a), rundir, a.line)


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


_CLOUD_FORBIDDEN_WRITE_OPS = r"(?:>|>>|\btee\b|\brm\b|\bmv\b|\bcp\b|\bmkdir\b|\btouch\b|\bchmod\b|\bchown\b)"


def _forbidden_write_prefixes() -> list[str]:
    defaults = ["/lakebase/public", "/lakebase/envs", "/lakebase/ops"]
    layout_path = ROOT / "config" / "lakebase_layout.yaml"
    if not layout_path.is_file():
        return defaults
    try:
        import yaml  # type: ignore[import-not-found]
        cfg = yaml.safe_load(layout_path.read_text(encoding="utf-8")) or {}
        user = str(((cfg.get("default_ecs") or {}).get("user") or "")).strip() or _resolve_project_user()
        entries = cfg.get("forbidden_write_prefixes") or defaults
        out: list[str] = []
        for p in entries:
            s = str(p).rstrip("/")
            if "{user}" in s:
                if user:
                    out.append(s.replace("{user}", user))
                out.append(s.replace("{user}", "<user>"))
            else:
                out.append(s)
        return out
    except Exception:
        return defaults


def _check_cloud_command_guard(command: str) -> str | None:
    if re.search(r"\bkubectl\s+exec\b", command):
        return "[guard] 禁止使用 `kubectl exec` 直连 GPU Pod；请走 `aqh-gpu` 队列（aliyun-gpu-queue）。"
    if re.search(r"(?:^|[;&|\s])sudo(?:\s|$)", command):
        return "[guard] 普通研究员账号无 sudo 权限，禁止在云上命令中调用 sudo。"
    for pref in _forbidden_write_prefixes():
        if "<user>" in pref:
            pref_re = re.escape(pref).replace(re.escape("<user>"), r"[^/\s;&|]+")
        else:
            pref_re = re.escape(pref)
        pat = rf"{_CLOUD_FORBIDDEN_WRITE_OPS}[^\n;&|]*{pref_re}(?:/|\b)"
        if re.search(pat, command):
            return f"[guard] 禁止向受保护云上路径写入或修改: {pref}"
    return None


def _run_raw_pty(rundir: str, command: str, timeout: float) -> tuple[int, str]:
    since = _log_size(rundir)
    payload = f"{command}; {_EOC_EMIT}".encode() + b"\r"
    _write_fifo(rundir, payload)
    _wait(rundir, r"__AQH_EOC__\d+", timeout=timeout, since=since)
    new = _read_new(rundir, since)
    sm = _EOC_RE.search(new)
    if not sm:
        _write_fifo(rundir, b"\x03")
        _wait(rundir, _SHELL_RE, timeout=5, since=since)
        return 124, new[-2000:]
    rc = int(sm.group(1))
    body = new[: sm.start()]
    lines = body.split("\n")
    out = "\n".join(lines[1:]).strip("\n")
    return rc, out


def _fetch_remote_signpost(rundir: str, remote_dir: str, head_lines: int = 0) -> tuple[str, str]:
    """沿 remote_dir 向上查找最近一级 AGENTS.md，返回 (文件路径, 内容)。"""
    qdir = _q(remote_dir.rstrip("/") or "/")
    head_part = f"head -n {int(head_lines)}" if head_lines > 0 else "cat"
    probe = (
        f"d={qdir}; "
        "while [ -n \"$d\" ] && [ \"$d\" != \"/\" ]; do "
        "if [ -f \"$d/AGENTS.md\" ]; then "
        "printf '__SIGN_PATH__%s\\n' \"$d/AGENTS.md\"; "
        f"{head_part} \"$d/AGENTS.md\"; break; "
        "fi; "
        "if [ \"$d\" = \"/lakebase\" ] || [ \"$d\" = \"/home\" ]; then break; fi; "
        "d=$(dirname \"$d\"); "
        "done"
    )
    rc, out = _run_raw_pty(rundir, probe, timeout=15.0)
    if rc != 0 or "__SIGN_PATH__" not in out:
        return "", ""
    first, _, rest = out.partition("\n")
    sign_path = first.replace("__SIGN_PATH__", "").strip()
    return sign_path, rest.strip()


def _maybe_echo_signpost_once(rundir: str, remote_dir: str, head_lines: int = 15) -> None:
    """同一会话首次进入某云上受管目录时，自动回显最近路标摘要（前 15 行）。"""
    state_file = Path(rundir) / "seen_signposts.json"
    norm = remote_dir.rstrip("/") or "/"
    seen: list[str] = []
    if state_file.is_file():
        try:
            seen = json.loads(state_file.read_text(encoding="utf-8"))
        except Exception:
            seen = []
    if norm in seen:
        return
    sign_path, snippet = _fetch_remote_signpost(rundir, norm, head_lines=head_lines)
    seen.append(norm)
    try:
        state_file.write_text(json.dumps(seen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass
    if sign_path and snippet:
        print(f"--- [signpost auto-echo] {sign_path} (前 {head_lines} 行) ---")
        print(snippet)
        print("--- [end signpost] ---")


def cmd_sign(a: argparse.Namespace) -> int:
    rundir = _rundir(a)
    sign_path, content = _fetch_remote_signpost(rundir, a.remote_dir, head_lines=a.head)
    if not sign_path:
        print(f"[sign] 未在 {a.remote_dir} 及其上级找到 AGENTS.md")
        return 1
    print(f"# Signpost: {sign_path}\n")
    print(content)
    return 0


def cmd_run(a: argparse.Namespace) -> int:
    guard_err = _check_cloud_command_guard(a.command)
    if guard_err:
        print(guard_err, file=sys.stderr)
        return 2
    rundir = _rundir(a)
    cmd_to_run = a.command
    cwd = getattr(a, "cwd", "") or ""
    if cwd:
        _maybe_echo_signpost_once(rundir, cwd, head_lines=15)
        cmd_to_run = f"cd {_q(cwd)} && {a.command}"
    rc, out = _run_raw_pty(rundir, cmd_to_run, timeout=a.timeout)
    if rc == 124:
        print(f"[run] TIMEOUT after {a.timeout}s (no completion sentinel). Partial output:\n")
        print(out)
        return 124
    sys.stdout.write(out + ("\n" if out and not out.endswith("\n") else ""))
    print(f"\n[run] exit={rc}")
    return 0 if rc == 0 else rc


def cmd_screen(a: argparse.Namespace) -> int:
    rundir = _rundir(a)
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
    rundir = _rundir(a)
    text = _read_new(rundir, 0, raw=a.raw)
    if a.tail:
        text = "\n".join(text.splitlines()[-a.tail:])
    sys.stdout.write(text + "\n")
    return 0


def cmd_send(a: argparse.Namespace) -> int:
    rundir = _rundir(a)
    _write_fifo(rundir, a.text.encode() + (b"\r" if a.enter else b""))
    print(f"[send] {len(a.text)} chars{' +CR' if a.enter else ''}")
    return 0


def cmd_key(a: argparse.Namespace) -> int:
    rundir = _rundir(a)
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
    session = _session_name(a)
    rundir = _rundir(a)
    p = paths(rundir)
    pid = read_pid(p)
    print(f"remote  : {a.remote}")
    print(f"name    : {session}")
    print(f"run dir : {rundir}")
    print(f"session : {'ALIVE' if alive(pid) else 'dead'} (daemon pid={pid})")
    print(f"ready   : {'yes' if session_ready(rundir) else 'no'}")
    if _asset_marker_path(rundir).exists():
        asset = _read_selected_asset(rundir)
        print(f"asset   : {asset.get('asset_key')} {asset.get('name')} "
              f"shell_user={asset.get('shell_user')} run_as={asset.get('run_as') or '-'}")
    keeper = _keeper_pid(rundir)
    print(f"keeper  : {'RUNNING pid=' + str(keeper) if keeper else 'stopped'}")
    with _session_registry_lock(a.remote, session) as active_path:
        registered = _read_registered_rundir(active_path)
    role = "active" if registered == os.path.abspath(rundir) else "unregistered"
    print(f"role    : {role}")
    if registered and role != "active":
        print(f"active  : {registered}")
    if os.path.exists(p["exit"]):
        with open(p["exit"]) as f:
            print(f"child   : exited status={f.read().strip()}")
    return 0


def _discover_gpu_pod(rundir: str, namespace: str, timeout: float,
                      kubectl: str = "kubectl") -> str:
    """Discover exactly one Running pod only when no known pod exists."""
    since = _log_size(rundir)
    find_cmd = (
        f"{kubectl} get pod -n {namespace} --field-selector=status.phase=Running "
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
    """Enter the preferred GPU Pod (legacy admin/kubeconfig path only).

    Per auto-aliyun:aliyun-gpu-queue governance, ordinary researcher CPU accounts
    have no sudo/kubectl exec access and must submit GPU jobs via `aqh-gpu`.
    """
    print(
        "[gpu] NOTE: per auto-aliyun:aliyun-gpu-queue, formal GPU training/smoke/debug "
        "should run via `aqh-gpu` on your CPU host instead of direct `kubectl exec`."
    )
    rundir = _rundir(a)
    asset = _read_selected_asset(rundir)
    if asset.get("role") != "ecs_k8s_control":
        print(
            "[gpu] REFUSED: selected asset is not the ECS/K8s control host: "
            f"asset={asset.get('asset_key')} role={asset.get('role')}"
        )
        print("[gpu] GPU pods are reached from the jump hosts (quant01/quant02) via kubectl exec")
        return 2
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
        pod_name = _discover_gpu_pod(rundir, ns, min(timeout, 20.0), k8s["kubectl"])
        if not pod_name:
            return 1
        pod_name = _k8s_name(pod_name, "pod")

    # Keep this exact interactive entry shape.  A known pod must never depend
    # on list permission/API latency or be replaced by the first item returned.
    since = _log_size(rundir)
    exec_cmd = f"{k8s['kubectl']} exec -it {pod_name} -c {ctr} -n {ns} -- bash"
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
    rundir = _rundir(a)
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
    ns = lb["personal_ns"]
    remote_base = lb["remote_base"]
    print(f"  rsync -avz -e 'ssh -p {a.local_port} -o StrictHostKeyChecking=no {ns}@localhost' \\")
    print(f"    <local_path>/ {ns}@localhost:{remote_base}/<remote_path>/")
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

    rundir = _rundir(a)
    lb = load_lakebase()
    remote_path = a.dest or lb["remote_base"]
    norm_dest = remote_path.rstrip("/")
    for pref in _forbidden_write_prefixes():
        if norm_dest == pref or norm_dest.startswith(pref + "/"):
            print(f"[upload] REFUSED: 禁止上传至受保护云上路径: {remote_path}", file=sys.stderr)
            return 2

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
        print("[upload] Use the Bastionhost SFTP recipe in aliyun-access/SKILL.md.")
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
    session = _session_name(a)
    rundir = _rundir(a)
    # a running keeper would immediately reconnect what we close here
    _stop_keeper(rundir)
    # graceful: leave su shell -> asset login shell -> bastion, then kill daemon
    p = paths(rundir)
    if alive(read_pid(p)):
        for _ in range(3):
            try:
                _write_fifo(rundir, b"exit\r")
            except SystemExit:
                break
            time.sleep(0.5)
    _stop_session(rundir)
    _clear_registered_session(a.remote, rundir, session)
    _asset_marker_path(rundir).unlink(missing_ok=True)
    _release_rundir_claim(a.remote, session, rundir)
    print(f"[logout] session closed: {rundir}")
    return 0


# --------------------------------------------------------------------------- #
# keeper: local watchdog that keeps one named session online
# --------------------------------------------------------------------------- #
def _keeper_paths(rundir: str) -> tuple[Path, Path]:
    d = Path(rundir)
    return d / "keeper.pid", d / "keeper.log"


def _keeper_pid(rundir: str) -> int | None:
    pid_path, _ = _keeper_paths(rundir)
    try:
        pid = int(pid_path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    return pid if alive(pid) else None


def _stop_keeper(rundir: str) -> bool:
    import signal as _signal

    pid = _keeper_pid(rundir)
    if not pid:
        return False
    try:
        os.kill(pid, _signal.SIGTERM)
    except OSError:
        return False
    for _ in range(50):
        if not alive(pid):
            return True
        time.sleep(0.1)
    # mid-reconnect it may not honour SIGTERM promptly; never let it outlive
    # a logout and resurrect the session afterwards
    with contextlib.suppress(OSError):
        os.kill(pid, _signal.SIGKILL)
    return True


def _at_shell_prompt(rundir: str) -> bool:
    lp = paths(rundir)["log"]
    try:
        size = os.path.getsize(lp)
        with open(lp, "rb") as f:
            f.seek(max(0, size - 4096))
            data = f.read()
    except OSError:
        return False
    lines = [ln for ln in clean(data).split("\n") if ln.strip()]
    return bool(lines) and re.search(_SHELL_RE, lines[-1]) is not None


def _keeper_loop(a: argparse.Namespace, rundir: str) -> int:
    import signal as _signal

    sys.stdout.reconfigure(line_buffering=True)
    pol = session_policy(a.remote)
    session = _session_name(a)
    pid_path, _ = _keeper_paths(rundir)
    pid_path.write_text(f"{os.getpid()}\n", encoding="utf-8")
    hours = a.hours or pol["keeper_hours"]
    deadline = time.time() + hours * 3600
    interval = max(10, pol["keeper_interval_sec"])
    heartbeat = pol["app_keepalive_sec"]
    stop = {"flag": False}
    _signal.signal(_signal.SIGTERM, lambda *_: stop.__setitem__("flag", True))

    def log(msg: str) -> None:
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}", flush=True)

    log(f"[keeper] start pid={os.getpid()} session={session} hours={hours} "
        f"interval={interval}s app_keepalive={heartbeat}s")
    failures, next_try = 0, 0.0
    while not stop["flag"] and time.time() < deadline:
        try:
            with io_lock(rundir, timeout=2):
                if not session_ready(rundir):
                    if time.time() >= next_try:
                        log("[keeper] session not ready -> reconnect")
                        rc = connect_locked(a.remote, session, rundir,
                                            _last_line(rundir), log=log)
                        if rc == 0:
                            failures = 0
                            log("[keeper] reconnected")
                        elif rc == 2:
                            log("[keeper] TOTP source unavailable; keeper stops")
                            break
                        else:
                            failures += 1
                            delay = min(1800, 60 * 2 ** (failures - 1))
                            next_try = time.time() + delay
                            log(f"[keeper] reconnect failed; retry in {delay}s")
                elif heartbeat > 0:
                    idle = time.time() - os.path.getmtime(paths(rundir)["log"])
                    if idle >= heartbeat and _at_shell_prompt(rundir):
                        since = _log_size(rundir)
                        _write_fifo(rundir, b"\r")
                        if not _wait(rundir, _SHELL_RE, timeout=20, since=since):
                            log("[keeper] heartbeat unanswered -> recycle session")
                            _stop_session(rundir)
        except LockBusy:
            pass  # an agent command owns the PTY; its traffic is activity
        except SystemExit as exc:
            log(f"[keeper] error: {exc}")
        except Exception as exc:  # keep watching; never die on one bad tick
            log(f"[keeper] unexpected {type(exc).__name__}: {exc}")
        end = time.time() + interval
        while not stop["flag"] and time.time() < end:
            time.sleep(1)
    log(f"[keeper] exit ({'stopped' if stop['flag'] else 'lifetime reached'})")
    pid_path.unlink(missing_ok=True)
    return 0


def cmd_keeper(a: argparse.Namespace) -> int:
    rundir = _rundir(a)
    pid = _keeper_pid(rundir)
    _, log_path = _keeper_paths(rundir)
    if a.keeper_action == "loop":
        return _keeper_loop(a, rundir)
    if a.keeper_action == "status":
        print(f"keeper  : {'RUNNING pid=' + str(pid) if pid else 'stopped'}")
        if log_path.exists():
            tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-8:]
            print("\n".join(tail))
        return 0
    if a.keeper_action == "stop":
        print("[keeper] stopped" if _stop_keeper(rundir) else "[keeper] not running")
        return 0
    if pid:
        print(f"[keeper] already running pid={pid} ({log_path})")
        return 0
    Path(rundir).mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(Path(__file__).resolve()), "keeper", "loop",
           "--remote", a.remote, "--session", _session_name(a)]
    if a.hours:
        cmd += ["--hours", str(a.hours)]
    if a.run:
        cmd += ["--run", rundir]
    with open(log_path, "a", encoding="utf-8") as lf:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=lf,
                         stderr=subprocess.STDOUT, start_new_session=True,
                         close_fds=True, cwd=str(ROOT))
    for _ in range(30):
        pid = _keeper_pid(rundir)
        if pid:
            break
        time.sleep(0.1)
    print(f"[keeper] {'started pid=' + str(pid) if pid else 'FAILED to start'} log={log_path}")
    return 0 if pid else 1


# --------------------------------------------------------------------------- #
# long-running job management (SSH-disconnect safe)
# --------------------------------------------------------------------------- #
_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def _job_log_dir(a: argparse.Namespace) -> str:
    lb = load_lakebase()
    return getattr(a, "log_dir", "") or f"{lb['remote_base']}/logs/jobs/{a.job}"


def cmd_launch(a: argparse.Namespace) -> int:
    """Launch a long-running command detached from the SSH session.

    Uses nohup+setsid so the process survives bastion disconnects, idle
    timeouts, and local daemon restarts.  PID, log, and exit code are persisted
    on Lakebase for later inspection via ``jobs`` / ``signal``.
    """
    rundir = _rundir(a)
    job = a.job
    if not _JOB_ID_RE.fullmatch(job):
        raise SystemExit(f"[launch] invalid job id (alphanum/._- only): {job!r}")

    log_dir = _job_log_dir(a)
    command = a.command
    guard_err = _check_cloud_command_guard(command)
    if guard_err:
        print(guard_err, file=sys.stderr)
        return 2
    inner = command + f"; echo $? > {_q(log_dir)}/run.exitcode"
    # `A && B & C` 会把 mkdir 一并打入后台组，PolarFS 上 run.pid 与 mkdir 赛跑必输；
    # mkdir 同步先行。setsid --wait 让 setsid 进程驻留为子进程父并复用其 pid，
    # 否则 setsid fork-and-exit 会让 $! 立即变僵尸，jobs 状态恒 DEAD。
    full = (
        f"mkdir -p {_q(log_dir)} && {{ "
        f"nohup setsid --wait bash -c {_q(inner)} "
        f">{_q(log_dir)}/run.log 2>&1 </dev/null & "
        f"echo $! > {_q(log_dir)}/run.pid; }} && cat {_q(log_dir)}/run.pid"
    )
    payload = f"{full}; {_EOC_EMIT}".encode() + b"\r"
    if len(payload) >= _PTY_CANONICAL_LINE_LIMIT:
        raise SystemExit(
            f"[launch] command too long for PTY ({len(payload)} >= {_PTY_CANONICAL_LINE_LIMIT}); "
            "write a wrapper script on Lakebase first, then launch it"
        )

    since = _log_size(rundir)
    _write_fifo(rundir, payload)
    _wait(rundir, r"__AQH_EOC__\d+", timeout=15, since=since)
    new = _read_new(rundir, since)
    sm = _EOC_RE.search(new)
    if not sm:
        print("[launch] TIMEOUT confirming launch; check `screen`")
        return 1
    rc = int(sm.group(1))
    if rc != 0:
        print(f"[launch] FAILED (rc={rc}); check `screen`")
        return rc

    body = new[: sm.start()]
    pid_match = re.search(r"(\d+)\s*$", body.strip())
    pid = pid_match.group(1) if pid_match else "unknown"

    print(f"[launch] job={job} pid={pid}")
    print(f"[launch] log : {log_dir}/run.log")
    print(f"[launch] pid : {log_dir}/run.pid")
    print(f"[launch] exit: {log_dir}/run.exitcode (appears on completion)")
    print(f"[launch] Monitor with: aqh_bastion.py jobs --job {job} --remote {a.remote}")
    return 0


def cmd_jobs(a: argparse.Namespace) -> int:
    """Check status and tail logs of a launched remote job."""
    rundir = _rundir(a)
    job = a.job
    if not _JOB_ID_RE.fullmatch(job):
        raise SystemExit(f"[jobs] invalid job id: {job!r}")

    log_dir = _job_log_dir(a)
    tail_n = a.tail

    since = _log_size(rundir)
    check = (
        f"echo '===PID===' && cat {_q(log_dir)}/run.pid 2>/dev/null && "
        f"echo '===STATE===' && "
        f"if [ -f {_q(log_dir)}/run.exitcode ]; then "
        f"  echo EXITED=$(cat {_q(log_dir)}/run.exitcode); "
        f"elif kill -0 $(cat {_q(log_dir)}/run.pid 2>/dev/null) 2>/dev/null; then "
        f"  echo RUNNING; "
        f"else "
        f"  echo DEAD; "
        f"fi && "
        f"echo '===LOG===' && tail -n {int(tail_n)} {_q(log_dir)}/run.log 2>/dev/null"
    )
    _write_fifo(rundir, f"{check}; {_EOC_EMIT}".encode() + b"\r")
    _wait(rundir, r"__AQH_EOC__\d+", timeout=15, since=since)
    new = _read_new(rundir, since)
    sm = _EOC_RE.search(new)
    if not sm:
        print("[jobs] TIMEOUT reading job status; check `screen`")
        return 124

    body = new[: sm.start()]
    lines = body.split("\n")[1:]
    out = "\n".join(lines).rstrip("\n")
    sys.stdout.write(out + "\n")
    print(f"\n[jobs] job={job} log_dir={log_dir}")
    return 0


def cmd_signal(a: argparse.Namespace) -> int:
    """Send a signal to a launched remote job's process group."""
    rundir = _rundir(a)
    job = a.job
    if not _JOB_ID_RE.fullmatch(job):
        raise SystemExit(f"[signal] invalid job id: {job!r}")

    sig = a.sig.upper()
    allowed = {"CONT", "TERM", "KILL", "HUP", "USR1", "USR2"}
    if sig == "STOP":
        if not a.force:
            print(
                "[signal] STOP is dangerous: resuming requires a live SSH session "
                "(MFA reconnect). Use --force to confirm."
            )
            return 2
        allowed.add("STOP")
    if sig not in allowed:
        raise SystemExit(
            f"[signal] unsupported signal: {sig}; allowed: {', '.join(sorted(allowed))}"
        )

    log_dir = _job_log_dir(a)
    since = _log_size(rundir)
    # Negative PID targets the process group (setsid makes a new session+group).
    signal_cmd = (
        f"PID=$(cat {_q(log_dir)}/run.pid 2>/dev/null) && "
        f"[ -n \"$PID\" ] && "
        f"{{ kill -{sig} -- -$PID 2>/dev/null || kill -{sig} $PID; }}"
    )
    _write_fifo(rundir, f"{signal_cmd}; {_EOC_EMIT}".encode() + b"\r")
    _wait(rundir, r"__AQH_EOC__\d+", timeout=10, since=since)
    new = _read_new(rundir, since)
    sm = _EOC_RE.search(new)
    if not sm:
        print(f"[signal] TIMEOUT sending {sig}; check `screen`")
        return 124
    rc = int(sm.group(1))
    if rc == 0:
        print(f"[signal] sent {sig} to job={job} (process group)")
    else:
        print(f"[signal] kill -{sig} failed (rc={rc}) — process may have already exited")
    return 0 if rc == 0 else rc


def _q(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def main() -> int:
    # --remote/--session/--run live on a shared parent so they work AFTER the subcommand
    # (e.g. `bastion.py login --remote <name>`), matching the SKILL examples.
    # Without --remote the sole configured remote is used.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--remote", default=argparse.SUPPRESS,
        help="aliyuncs.remotes.<remote> key",
    )
    common.add_argument(
        "--session",
        default=argparse.SUPPRESS,
        help="isolated persistent session name (e.g. ecs or rtx5000)",
    )
    common.add_argument(
        "--run", default=argparse.SUPPRESS, help="override session run dir",
    )
    common.add_argument(
        "--no-reconnect", action="store_true", default=argparse.SUPPRESS,
        help="fail instead of auto-reconnecting a dead session",
    )
    common.add_argument(
        "--lock-timeout", type=float, default=argparse.SUPPRESS,
        help="seconds to wait while another agent/keeper drives the session (default 300)",
    )

    ap = argparse.ArgumentParser(description=__doc__, parents=[common])
    sub = ap.add_subparsers(dest="action", required=True)

    sub.add_parser("login", parents=[common]).set_defaults(fn=cmd_login)

    s = sub.add_parser("mfa", parents=[common])
    s.add_argument("code", nargs="?", help="six-digit MFA code")
    s.add_argument(
        "--code-stdin",
        action="store_true",
        help="read the six-digit MFA code from stdin instead of argv",
    )
    s.add_argument("--line", type=int, default=1, help="asset menu line to connect")
    s.add_argument("--no-su", action="store_true", help="stay as the asset login user (skip su - run_as)")
    s.set_defaults(fn=cmd_mfa)

    s = sub.add_parser("connect", parents=[common])
    s.add_argument("--line", type=int, default=1, help="asset menu line to connect")
    s.add_argument("--force", action="store_true", help="reconnect even if the session is healthy")
    s.set_defaults(fn=cmd_connect)

    s = sub.add_parser("keeper", parents=[common])
    s.add_argument("keeper_action", choices=["start", "stop", "status", "loop"],
                   help="loop is the internal daemon body")
    s.add_argument("--hours", type=float, default=0.0, help="keeper lifetime (default config keeper_hours)")
    s.set_defaults(fn=cmd_keeper)

    s = sub.add_parser("run", parents=[common])
    s.add_argument("command")
    s.add_argument("--cwd", default="", help="remote working dir (首次进入自动回显该目录最近 AGENTS.md 路标摘要)")
    s.add_argument("--timeout", type=float, default=60.0)
    s.set_defaults(fn=cmd_run)

    s = sub.add_parser("sign", parents=[common])
    s.add_argument("remote_dir", help="remote directory to inspect nearest AGENTS.md signpost")
    s.add_argument("--head", type=int, default=0, help="show only first N lines (0 = full)")
    s.set_defaults(fn=cmd_sign)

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

    s = sub.add_parser("launch", parents=[common])
    s.add_argument("--job", required=True, help="job id (alphanum/._- only)")
    s.add_argument("--log-dir", default="", help="remote log dir (default: <lakebase>/<ns>/aqh/logs/jobs/<job>)")
    s.add_argument("command", help="full shell command to execute detached")
    s.set_defaults(fn=cmd_launch)

    s = sub.add_parser("jobs", parents=[common])
    s.add_argument("--job", required=True, help="job id to inspect")
    s.add_argument("--log-dir", default="", help="remote log dir (default: <lakebase>/<ns>/aqh/logs/jobs/<job>)")
    s.add_argument("--tail", type=int, default=20, help="log lines to tail")
    s.set_defaults(fn=cmd_jobs)

    s = sub.add_parser("signal", parents=[common])
    s.add_argument("--job", required=True, help="job id to signal")
    s.add_argument("--log-dir", default="", help="remote log dir (default: <lakebase>/<ns>/aqh/logs/jobs/<job>)")
    s.add_argument("--sig", default="CONT", help="signal name (CONT/TERM/KILL/HUP/USR1/USR2; STOP requires --force)")
    s.add_argument("--force", action="store_true", help="permit dangerous signals like STOP")
    s.set_defaults(fn=cmd_signal)

    sub.add_parser("status", parents=[common]).set_defaults(fn=cmd_status)
    sub.add_parser("logout", parents=[common]).set_defaults(fn=cmd_logout)

    a = ap.parse_args()
    if not hasattr(a, "remote"):
        a.remote = default_remote()
    if not hasattr(a, "session"):
        a.session = "default"
    if not hasattr(a, "run"):
        a.run = ""
    if not hasattr(a, "no_reconnect"):
        a.no_reconnect = False
    if not hasattr(a, "lock_timeout"):
        a.lock_timeout = 300.0
    if a.action not in _PTY_WRITERS:
        return a.fn(a)
    rundir = _rundir(a)
    try:
        with io_lock(rundir, timeout=a.lock_timeout):
            if a.action in _AUTO_HEAL:
                ensure_session(a, rundir)
            return a.fn(a)
    except LockBusy as exc:
        print(f"[bastion] {exc} — another agent or the keeper is driving it; "
              "retry, raise --lock-timeout, or use a different --session")
        return 75


# Commands that write to the PTY are serialised per session; the ones that
# need a working shell heal a dead session first (Keychain TOTP reconnect).
_PTY_WRITERS = {"login", "mfa", "connect", "run", "sign", "gpu", "upload", "send", "key",
                "launch", "jobs", "signal", "tunnel", "logout"}
_AUTO_HEAL = {"run", "sign", "gpu", "upload", "launch", "jobs", "signal"}


if __name__ == "__main__":
    raise SystemExit(main())
