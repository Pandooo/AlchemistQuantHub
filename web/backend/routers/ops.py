"""ops router — M3 实现

详见 web/README.md 7 模块设计。
"""
from __future__ import annotations

import json
import os as _os
import re
import shutil as _shutil
import subprocess as _subprocess
import uuid as _uuid
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from quant_core.runtime import complete_run, get_progress as _get_progress, start_run

router = APIRouter(tags=["ops"])
REPO_ROOT = Path(__file__).resolve().parents[3]
PLUGIN_ROOT = REPO_ROOT / "agent" / "plugins"

CLAUDE_CLI = _os.environ.get("CLAUDE_CLI", "claude")
CODEX_CLI = _os.environ.get("CODEX_CLI", "codex")


@router.get("/")
async def index():
    return {"router": "ops", "status": "M0 骨架, M3 实现"}


@router.get("/plugins")
async def list_plugins(tier: str | None = None, domain: str | None = None):
    """返回 plugin registry, 供 Web 菜单按 common/private 和研究域派生。"""
    items = []
    if not PLUGIN_ROOT.exists():
        return {"items": items, "total": 0}
    market_paths = sorted(PLUGIN_ROOT.glob("common/*/marketplace.json"))
    market_paths += sorted(PLUGIN_ROOT.glob("private/*/marketplace.json"))
    for market_path in market_paths:
        try:
            meta = json.loads(market_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if tier and meta.get("tier") != tier:
            continue
        if domain and meta.get("research_domain") != domain:
            continue
        items.append(
            {
                "name": meta.get("name", market_path.parent.name),
                "version": meta.get("version"),
                "tier": meta.get("tier"),
                "alias_for": meta.get("alias_for"),
                "research_domain": meta.get("research_domain"),
                "workflow_kind": meta.get("workflow_kind"),
                "description": meta.get("description"),
                "skills": meta.get("skills", []),
                "input_contracts": meta.get("input_contracts", []),
                "output_contracts": meta.get("output_contracts", []),
                "web_monitor": meta.get("web_monitor"),
            }
        )
    return {"items": items, "total": len(items)}


def _find_plugin_dir(name: str) -> Path | None:
    for tier in ("common", "private"):
        candidate = PLUGIN_ROOT / tier / name
        if candidate.is_dir():
            return candidate
    return None


@router.get("/plugin-doc/{name}")
async def plugin_doc(name: str):
    """返回 plugin commands/*.md 的解析后内容, 供 Web 「研究方法」页渲染流程图.

    约定:
      - 每个 plugin 在 `commands/` 目录下放一个主入口 .md (如 factor.md / strategy.md)
      - 第 2 章 (## §2 ...) 含一段 ``` ... ``` ASCII 流程图代码块
      - 前端拿这段 ASCII + 解析出的 Phase 关键字, 渲染为高亮流程图
    """
    plugin_dir = _find_plugin_dir(name)
    if plugin_dir is None:
        raise HTTPException(404, f"plugin not found: {name}")
    cmds_dir = plugin_dir / "commands"
    if not cmds_dir.is_dir():
        return {
            "plugin": name,
            "source": None,
            "section_title": None,
            "ascii": "",
            "phases": [],
        }
    md_files = sorted(cmds_dir.glob("*.md"))
    if not md_files:
        return {
            "plugin": name,
            "source": None,
            "section_title": None,
            "ascii": "",
            "phases": [],
        }
    md_file = md_files[0]
    text = md_file.read_text(encoding="utf-8")

    # 抽 §2 章节 (## §2 ... 直到下一个 ## )
    sec_match = re.search(r"^(##\s*§2[^\n]*)\n(.*?)(?=^##\s)", text, re.M | re.S)
    section_title = sec_match.group(1).strip() if sec_match else None
    section_body = sec_match.group(2) if sec_match else ""

    # 抽第一个 fenced 代码块
    code_match = re.search(r"```[a-zA-Z0-9_-]*\n(.*?)\n```", section_body, re.S)
    ascii_block = code_match.group(1) if code_match else ""

    # 解析 Phase 列表 — 顺序去重, 双格式兼容:
    #   (a) "Phase 1: spec"       → name=spec
    #   (b) "spec (Phase 1)"      → 反查前缀 name
    phases: list[dict[str, str]] = []
    seen: set[str] = set()
    for m in re.finditer(r"([A-Za-z_][\w-]*)?\s*\(\s*Phase\s*(\d+)[^)]*\)|Phase\s*(\d+)\s*[:：]\s*([A-Za-z_][\w-]*)", ascii_block):
        if m.group(2):  # 形式 (b)
            num, name = m.group(2), (m.group(1) or "").strip()
        else:           # 形式 (a)
            num, name = m.group(3), (m.group(4) or "").strip()
        if num in seen:
            continue
        seen.add(num)
        phases.append({"num": num, "name": name})

    return {
        "plugin": name,
        "source": str(md_file.relative_to(REPO_ROOT)),
        "section_title": section_title,
        "ascii": ascii_block,
        "phases": phases,
    }


# ─────────────────────────────────────────────────────────────────────────
# Scaffold skill dispatch — workflow-audit / plugin-contract-audit / plugin-build
# 模式同 factor router run-dispatch: 启 claude/codex CLI -p, AQH_RUN_ID 让 skill 内
# complete_run 上报; session.log 走 stream-json 流式; 报告产物路径推断在 run-status 里读.
# ─────────────────────────────────────────────────────────────────────────

SkillAction = Literal["workflow-audit", "plugin-contract-audit", "plugin-build"]
EngineName = Literal["claude", "codex"]


class PluginBuildArgs(BaseModel):
    """plugin-build 表单参数 — Web 入口只允许 private + 由 domain 决定研究范式,
    tier / workflow_kind 在 Web 上不暴露 (private 是 Web 端唯一意义的选项)."""

    name: str
    domain: str | None = None      # factor / strategy / ...


class ScaffoldDispatchBody(BaseModel):
    action: SkillAction
    plugin: str | None = None              # action != plugin-build 时必填
    build_args: PluginBuildArgs | None = None  # action == plugin-build 时必填
    model: str = "sonnet"
    engine: EngineName = "claude"
    extra_args: str | None = None          # 透传给 skill (--baseline xxx 之类)


class ScaffoldBuildPromptBody(BaseModel):
    build_args: PluginBuildArgs


def _build_prompt(body: ScaffoldDispatchBody, run_id: str) -> str:
    if body.action == "workflow-audit":
        if not body.plugin:
            raise HTTPException(400, "workflow-audit 缺 plugin 参数")
        extra = f" {body.extra_args}" if body.extra_args else ""
        return (
            f"请对 plugin `{body.plugin}` 执行 workflow-audit skill, 输出 14 维度审计报告.\n\n"
            f"调用方式:\n\n"
            f"    /auto-scaffold:workflow-audit --plugin {body.plugin}{extra}\n\n"
            f"产物落在 `logs/plugin_audit_report/{body.plugin}_workflow_audit_<YYYY-MM-DD>.html`.\n\n"
            f"完成后必须显式调用:\n\n"
            f"    AQH_RUN_ID={run_id} python -c \"from quant_core.runtime import complete_run; "
            f"complete_run('{run_id}', status='done', message='workflow audit 完成')\"\n\n"
            f"Run ID: `{run_id}`. 不修改任何代码; 仅产出报告.\n"
        )
    if body.action == "plugin-contract-audit":
        if not body.plugin:
            raise HTTPException(400, "plugin-contract-audit 缺 plugin 参数")
        extra = f" {body.extra_args}" if body.extra_args else ""
        return (
            f"请对 plugin `{body.plugin}` 执行 plugin-contract-audit skill, 输出契约审计报告.\n\n"
            f"调用方式:\n\n"
            f"    /auto-scaffold:plugin-contract-audit --plugin {body.plugin}{extra}\n\n"
            f"产物落在 `.platform/scaffold_reports/plugin_contract__{body.plugin}__<YYYY-MM-DD>.json`.\n\n"
            f"完成后必须显式调用:\n\n"
            f"    AQH_RUN_ID={run_id} python -c \"from quant_core.runtime import complete_run; "
            f"complete_run('{run_id}', status='done', message='contract audit 完成')\"\n\n"
            f"Run ID: `{run_id}`. 不修改任何代码; 仅产出报告.\n"
        )
    # plugin-build (Web 入口固定 tier=private)
    if not body.build_args:
        raise HTTPException(400, "plugin-build 缺 build_args")
    ba = body.build_args
    parts = [f"--name {ba.name}", "--tier private"]
    if ba.domain:
        parts.append(f"--domain {ba.domain}")
    cmd_args = " ".join(parts)
    return (
        f"请基于平台 plugin-build skill 为新 private plugin `{ba.name}` 生成脚手架, "
        f"domain={ba.domain or '(未指定, 询问用户)'}.\n\n"
        f"调用方式:\n\n"
        f"    /auto-scaffold:plugin-build {cmd_args}\n\n"
        f"完成后必须显式调用:\n\n"
        f"    AQH_RUN_ID={run_id} python -c \"from quant_core.runtime import complete_run; "
        f"complete_run('{run_id}', status='done', message='plugin-build 完成')\"\n\n"
        f"Run ID: `{run_id}`. 严格按 plugin-build SKILL.md 流程产出, 涉及到关键决策时主动 AskUserQuestion.\n"
    )


def _resolve_cli(engine: EngineName) -> str:
    cli = CLAUDE_CLI if engine == "claude" else CODEX_CLI
    resolved = _shutil.which(cli)
    if not resolved:
        raise HTTPException(500, f"{engine} CLI 未找到 (期望命令 `{cli}`, 可用 env {engine.upper()}_CLI 覆盖)")
    return resolved


@router.post("/scaffold/build-prompt")
async def scaffold_build_prompt(body: ScaffoldBuildPromptBody):
    """仅生成 prompt 文本, 不启动 session — 供前端"复制 prompt"按钮使用."""
    dummy = ScaffoldDispatchBody(action="plugin-build", build_args=body.build_args)
    prompt = _build_prompt(dummy, run_id="<run_id-占位>")
    return {"prompt": prompt}


@router.post("/scaffold/dispatch")
async def scaffold_dispatch(body: ScaffoldDispatchBody):
    """启动一个 claude/codex session 跑指定 scaffold skill, 返回 run_id."""
    cli_path = _resolve_cli(body.engine)

    label_target = body.plugin or (body.build_args.name if body.build_args else "?")
    run_id = start_run(
        f"ops:{body.action}:{label_target}",
        expected_steps=1,
        context={
            "action": body.action,
            "plugin": body.plugin,
            "build_args": body.build_args.model_dump() if body.build_args else None,
            "engine": body.engine,
            "model": body.model,
        },
    )

    prompt = _build_prompt(body, run_id=run_id)

    runs_dir = REPO_ROOT / "logs" / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    log_file = runs_dir / f"{run_id}__session.log"
    dispatch_file = runs_dir / f"{run_id}__dispatch.json"
    log_fh = open(log_file, "w", encoding="utf-8")

    child_env = dict(_os.environ)
    child_env["AQH_RUN_ID"] = run_id

    if body.engine == "claude":
        session_id = str(_uuid.uuid4())
        cmd = [
            cli_path,
            "--model", body.model,
            "--session-id", session_id,
            "--permission-mode", "acceptEdits",
            "--output-format", "stream-json",
            "--verbose",
            "-p", prompt,
        ]
    else:
        # codex CLI 接口暂以 `codex exec -p <prompt>` 占位 — 不同 codex 版本可能 flag 略异.
        session_id = ""
        cmd = [cli_path, "exec", "-p", prompt]

    try:
        proc = _subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            stdout=log_fh,
            stderr=_subprocess.STDOUT,
            stdin=_subprocess.DEVNULL,
            env=child_env,
            start_new_session=True,
        )
    except FileNotFoundError as e:
        log_fh.close()
        complete_run(run_id, status="failed", message=f"{body.engine} CLI 未找到: {e}")
        raise HTTPException(500, f"{body.engine} CLI 未找到")

    try:
        dispatch_file.write_text(
            json.dumps({
                "run_id": run_id,
                "action": body.action,
                "plugin": body.plugin,
                "build_args": body.build_args.model_dump() if body.build_args else None,
                "engine": body.engine,
                "model": body.model,
                "session_id": session_id,
                "pid": proc.pid,
                "cwd": str(REPO_ROOT),
                "log_file": str(log_file),
                "started_at": datetime.now().isoformat(timespec="seconds"),
            }, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass

    return {
        "ok": True,
        "run_id": run_id,
        "action": body.action,
        "engine": body.engine,
        "pid": proc.pid,
        "log_file": str(log_file.relative_to(REPO_ROOT)),
        "prompt_preview": prompt,
    }


def _find_report(action: SkillAction, plugin: str | None) -> dict | None:
    """根据 action + plugin 找最新报告产物 (按 mtime 排序)."""
    if action == "workflow-audit" and plugin:
        d = REPO_ROOT / "logs" / "plugin_audit_report"
        if d.is_dir():
            cands = sorted(
                list(d.glob(f"{plugin}_workflow_audit_*.html")) + list(d.glob(f"{plugin}_audit_*.html")),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if cands:
                return {"kind": "html", "path": str(cands[0].relative_to(REPO_ROOT))}
    if action == "plugin-contract-audit" and plugin:
        d = REPO_ROOT / ".platform" / "scaffold_reports"
        if d.is_dir():
            cands = sorted(
                d.glob(f"plugin_contract__{plugin}__*.json"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if cands:
                return {"kind": "json", "path": str(cands[0].relative_to(REPO_ROOT))}
    if action == "plugin-build":
        # plugin-build 产物是新建的 plugin 目录本身, 无单一审计报告; 返回 None.
        return None
    return None


def _is_pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        _os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


@router.get("/scaffold/latest-report")
async def scaffold_latest_report(plugin: str, action: SkillAction):
    """读最新一份 scaffold 报告 (不启动 session) — 供"输出详情"按钮直接展示."""
    report = _find_report(action, plugin)
    if not report:
        raise HTTPException(
            404,
            f"未找到 {plugin} 的 {action} 报告; 请先点「审查」或运行对应 skill 生成报告.",
        )
    report_fp = REPO_ROOT / report["path"]
    try:
        content = report_fp.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise HTTPException(500, str(e))
    try:
        mtime = datetime.fromtimestamp(report_fp.stat().st_mtime).isoformat(timespec="seconds")
    except OSError:
        mtime = None
    return {
        "plugin": plugin,
        "action": action,
        "path": report["path"],
        "kind": report["kind"],
        "mtime": mtime,
        "content": content,
    }


@router.get("/scaffold/run-status/{run_id}")
async def scaffold_run_status(run_id: str, tail: int = 200):
    """返回 scaffold run 状态 + session log tail + 报告内容 (若已产出)."""
    state = _get_progress(run_id)
    if state is None:
        raise HTTPException(404, f"run_id not found: {run_id}")

    dispatch_fp = REPO_ROOT / "logs" / "runs" / f"{run_id}__dispatch.json"
    dispatch: dict = {}
    if dispatch_fp.exists():
        try:
            dispatch = json.loads(dispatch_fp.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            dispatch = {}

    # PID 已死但状态仍 running → reconcile failed
    if state.get("status") == "running":
        pid = int(dispatch.get("pid") or 0)
        if pid and not _is_pid_alive(pid):
            complete_run(
                run_id,
                status="failed",
                message=f"{dispatch.get('engine', 'claude')} session PID {pid} 已退出但未 complete_run",
            )
            state = _get_progress(run_id) or state

    # session log tail
    log_fp = REPO_ROOT / "logs" / "runs" / f"{run_id}__session.log"
    log_tail = ""
    log_size = 0
    log_total = 0
    if log_fp.exists():
        try:
            text = log_fp.read_text(encoding="utf-8", errors="replace")
            lines = text.splitlines()
            log_size = log_fp.stat().st_size
            log_total = len(lines)
            tail_n = max(1, min(int(tail), 5000))
            log_tail = "\n".join(lines[-tail_n:])
        except OSError:
            pass

    # 报告产物
    action = (state.get("context") or {}).get("action") or dispatch.get("action")
    plugin = (state.get("context") or {}).get("plugin") or dispatch.get("plugin")
    report = _find_report(action, plugin) if action else None
    report_content: str | None = None
    if report and state.get("status") in ("done", "running"):
        report_fp = REPO_ROOT / report["path"]
        try:
            report_content = report_fp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            report_content = None

    return {
        "run_id": run_id,
        "state": state,
        "dispatch": {
            "action": dispatch.get("action"),
            "plugin": dispatch.get("plugin"),
            "engine": dispatch.get("engine"),
            "pid": dispatch.get("pid"),
            "started_at": dispatch.get("started_at"),
        },
        "log": {
            "path": str(log_fp.relative_to(REPO_ROOT)) if log_fp.exists() else None,
            "size_bytes": log_size,
            "total_lines": log_total,
            "tail": log_tail,
        },
        "report": report,
        "report_content": report_content,
    }
