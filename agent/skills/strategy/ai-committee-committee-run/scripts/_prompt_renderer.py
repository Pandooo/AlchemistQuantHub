"""Prompt rendering helpers for direct codex/claude committee calls."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from _committee_report import DEFAULT_RESEARCHERS
from _committee_schema import hash_json, hash_text


ROLE_LABELS = {
    "growth": "成长研究员",
    "value": "价值研究员",
    "large_cap": "大盘研究员",
    "small_cap": "小盘研究员",
    "manager": "manager",
}


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def _feature_pack_identity(feature_pack: dict[str, Any], feature_pack_path: str | None) -> dict[str, Any]:
    return {
        "feature_pack_path": str(feature_pack_path) if feature_pack_path else None,
        "feature_pack_hash": feature_pack.get("feature_pack_hash") or hash_json(feature_pack),
        "asof_date": feature_pack.get("asof_date"),
        "rebalance_date": feature_pack.get("rebalance_date"),
        "strategy_boundary": feature_pack.get("strategy_boundary", {}),
        "factor_count": len(feature_pack.get("factor_summaries") or {}),
        "market_state_keys": sorted((feature_pack.get("market_state") or {}).keys()),
        "style_state_keys": sorted((feature_pack.get("style_state") or {}).keys()),
    }


def _resource_manifest_identity(
    resource_manifest: Any,
    resource_manifest_path: str | None,
) -> dict[str, Any]:
    items = _resource_manifest_items(resource_manifest)
    counts: dict[str, int] = {}
    for item in items:
        source_type = str(item.get("source_type") or "unknown")
        counts[source_type] = counts.get(source_type, 0) + 1
    sample_names = [
        str(item.get("name"))
        for item in items
        if item.get("name")
    ][:20]
    return {
        "resource_manifest_path": str(resource_manifest_path) if resource_manifest_path else None,
        "resource_manifest_hash": hash_json(resource_manifest) if resource_manifest else None,
        "resource_count": len(items),
        "resource_count_by_type": dict(sorted(counts.items())),
        "sample_resource_names": sample_names,
    }


def _resource_manifest_items(resource_manifest: Any) -> list[dict[str, Any]]:
    if isinstance(resource_manifest, dict):
        raw_items = resource_manifest.get("resources") or []
    else:
        raw_items = resource_manifest or []
    return [item for item in raw_items if isinstance(item, dict)]


def committee_report_contract(current_round: int | None = None, max_rounds: int | None = None) -> dict[str, Any]:
    """Return the manager response contract the normalizer expects."""
    return {
        "asof_date": "YYYY-MM-DD",
        "rebalance_date": "YYYY-MM-DD",
        "feature_pack_hash": "sha256 from feature pack",
        "next_round_decision": {
            "action": "final_decision|decision_failed",
            "current_round": current_round if current_round is not None else "已完成讨论轮次, 初始研究后为 0",
            "max_rounds": max_rounds if max_rounds is not None else "最大允许讨论轮次",
            "can_open_next_round": False,
            "next_round_questions": [],
            "reason": "结束讨论并形成配置的原因",
            "required_response": "none",
        },
        "agent_roster": {
            "manager": "manager",
            "researchers": list(DEFAULT_RESEARCHERS),
        },
        "initial_opinions": [
            {
                "researcher": "growth|value|large_cap|small_cap",
                "view": "short thesis",
                "preferred_factors": ["FACTOR_CODE"],
                "factor_weight_suggestion": {"FACTOR_CODE": 0.0},
                "risk_notes": ["risk"],
                "evidence": ["observable facts from allowed resources"],
            }
        ],
        "rounds": [
            {
                "round": 1,
                "speeches": [
                    {
                        "researcher": "growth|value|large_cap|small_cap",
                        "argument": "argument",
                        "critiques": [
                            {
                                "target": "other researcher",
                                "point": "critique",
                            }
                        ],
                        "defense": "why this style should keep or reduce risk budget",
                    }
                ],
            }
        ],
        "manager_decision": {
            "status": "ok|decision_failed",
            "selected_factors": ["FACTOR_CODE"],
            "style_tilts": {
                "growth": 0.0,
                "value": 0.0,
                "large_cap": 0.0,
                "small_cap": 0.0,
            },
            "confidence": 0.0,
            "rejected_factors": [{"factor": "FACTOR_CODE", "reason": "reason"}],
            "post_selection_diagnostics_review": {
                "diagnostics_hash": "sha256 or empty if diagnostics not run",
                "removed_high_corr_factors": [{"factor": "FACTOR_CODE", "reason": "reason"}],
                "accepted_high_corr_pairs": [{"left": "FACTOR_CODE", "right": "FACTOR_CODE", "reason": "reason"}],
            },
            "rationale": "manager summary",
        },
        "factor_weights": {"FACTOR_CODE": 0.0},
        "risk_budget": {
            "tracking_error_target": None,
            "max_drawdown_target": 0.10,
            "target_excess_return_annual": 0.10,
        },
        "portfolio_constraints": {
            "benchmark": "000906.XSHG",
            "long_only": True,
            "fully_invested": True,
            "max_holdings": 100,
        },
    }


def diagnostics_request_contract(current_round: int, max_rounds: int) -> dict[str, Any]:
    """Return the manager response contract that asks the runner to compute diagnostics."""
    return {
        "next_round_decision": {
            "action": "run_post_selection_diagnostics",
            "current_round": current_round,
            "max_rounds": max_rounds,
            "can_open_next_round": False,
            "next_round_questions": [],
            "reason": "已经形成候选因子池, 需要系统先做相关性/覆盖率/缺失检查再最终定权重",
            "required_response": "post_selection_diagnostics_then_manager_final",
        },
        "decision_status": "run_post_selection_diagnostics",
        "continue_discussion": False,
        "candidate_factors": ["FACTOR_CODE"],
        "candidate_factor_weights": {"FACTOR_CODE": 0.0},
        "manager_notes": "候选池形成逻辑, 以及希望 diagnostics 特别关注的风险",
        "data_gaps": ["仍未解决的数据缺口"],
    }


def _common_preamble(
    *,
    role: str,
    feature_pack: dict[str, Any],
    feature_pack_path: str | None,
    meeting_question: str,
    resource_manifest: list[dict[str, Any]],
    resource_manifest_path: str | None,
    stage: str,
) -> str:
    identity = _feature_pack_identity(feature_pack, feature_pack_path)
    resources = _resource_manifest_identity(resource_manifest, resource_manifest_path)
    role_label = ROLE_LABELS.get(role, role)
    return f"""你是 AQH AI 委员会策略流程中的 {role_label}。

会议阶段: {stage}
会议问题: {meeting_question}

硬约束:
- 只能使用 asof_date 及之前可见的信息; 不得读取 rebalance_date 及之后的收益、持仓、净值或回测结果。
- 必须优先读取 feature_pack_path; 其中包含本期可见的因子、风格、市场状态摘要。
- 允许读取 resource_manifest_path 中列出的路径, 以及项目内已入库的经验集、标准因子、标准策略和 matrix/cache 元数据。
- 读取任何 matrix 前, 必须先读取同名 .md 元数据; 若资源缺字段, 在输出中写 data_gap, 不要临时替代。
- 允许在 agent_workspace_path 指向的临时工作区编写脚本做数据分析; 工作区之外不写文件。
- 你只做判断和配置建议; 不做组合优化、不跑回测; 仅可在 agent_workspace_path 写临时分析脚本和中间结果。
- 输出必须是 JSON, 不要 Markdown, 不要解释性前后缀。

feature_pack_identity:
{_json(identity)}

resource_manifest_summary:
{_json(resources)}

agent_workspace_path:
{{{{AGENT_WORKSPACE_PATH}}}}
"""


def render_researcher_initial_prompt(
    *,
    researcher: str,
    feature_pack: dict[str, Any],
    feature_pack_path: str | None,
    meeting_question: str,
    resource_manifest: list[dict[str, Any]] | None = None,
    resource_manifest_path: str | None = None,
) -> str:
    """Render the first-pass prompt for one style researcher."""
    resources = resource_manifest or []
    preamble = _common_preamble(
        role=researcher,
        feature_pack=feature_pack,
        feature_pack_path=feature_pack_path,
        meeting_question=meeting_question,
        resource_manifest=resources,
        resource_manifest_path=resource_manifest_path,
        stage="initial_opinion",
    )
    return preamble + f"""
你的风格职责: {researcher}

请输出 JSON:
{{
  "researcher": "{researcher}",
  "view": "本期风格判断",
  "preferred_factors": ["FACTOR_CODE"],
  "factor_weight_suggestion": {{"FACTOR_CODE": 0.0}},
  "style_tilt_suggestion": 0.0,
  "risk_notes": ["风险"],
  "data_gaps": ["缺口"],
  "evidence": ["只引用可观察事实"]
}}
"""


def render_researcher_round_prompt(
    *,
    researcher: str,
    round_no: int,
    feature_pack: dict[str, Any],
    feature_pack_path: str | None,
    meeting_question: str,
    resource_manifest: list[dict[str, Any]] | None = None,
    resource_manifest_path: str | None = None,
) -> str:
    """Render one roundtable prompt with a placeholder for prior speeches."""
    resources = resource_manifest or []
    preamble = _common_preamble(
        role=researcher,
        feature_pack=feature_pack,
        feature_pack_path=feature_pack_path,
        meeting_question=meeting_question,
        resource_manifest=resources,
        resource_manifest_path=resource_manifest_path,
        stage=f"round_{round_no}",
    )
    return preamble + f"""
你的风格职责: {researcher}
当前轮次: {round_no}

请先读取/参考初始意见及上一轮已经完成的发言记录。本轮四位研究员会并行发言, 因此不要假设已经看到同轮其他研究员的新观点。若运行器没有自动提供, 将其粘贴在下面占位符:
{{{{PRIOR_SPEECHES_JSON}}}}

请输出 JSON:
{{
  "round": {round_no},
  "researcher": "{researcher}",
  "argument": "本轮核心论证",
  "critiques": [
    {{"target": "growth|value|large_cap|small_cap", "point": "评价其他观点"}}
  ],
  "defense": "为自身风格保留/降低风险预算的理由",
  "factor_weight_revision": {{"FACTOR_CODE": 0.0}},
  "risk_notes": ["风险"],
  "data_gaps": ["缺口"]
}}
"""


def render_manager_final_prompt(
    *,
    feature_pack: dict[str, Any],
    feature_pack_path: str | None,
    meeting_question: str,
    resource_manifest: list[dict[str, Any]] | None = None,
    resource_manifest_path: str | None = None,
    current_round: int | None = None,
    max_rounds: int | None = None,
) -> str:
    """Render the manager prompt that must produce the final report JSON."""
    final_round = max_rounds or current_round or 2
    return render_manager_checkpoint_prompt(
        feature_pack=feature_pack,
        feature_pack_path=feature_pack_path,
        meeting_question=meeting_question,
        resource_manifest=resource_manifest,
        resource_manifest_path=resource_manifest_path,
        current_round=current_round or final_round,
        max_rounds=final_round,
    )


def render_manager_checkpoint_prompt(
    *,
    feature_pack: dict[str, Any],
    feature_pack_path: str | None,
    meeting_question: str,
    resource_manifest: list[dict[str, Any]] | None = None,
    resource_manifest_path: str | None = None,
    current_round: int,
    max_rounds: int,
) -> str:
    """Render a manager gate prompt after initial research or a discussion round."""
    resources = resource_manifest or []
    final_required = current_round >= max_rounds
    stage = "manager_final_decision" if final_required else f"manager_checkpoint_after_round_{current_round}"
    preamble = _common_preamble(
        role="manager",
        feature_pack=feature_pack,
        feature_pack_path=feature_pack_path,
        meeting_question=meeting_question,
        resource_manifest=resources,
        resource_manifest_path=resource_manifest_path,
        stage=stage,
    )
    continue_clause = (
        "你仍可发起下一轮研究讨论, 也可在形成候选因子池后要求系统先运行 post_selection_diagnostics。"
        if not final_required
        else "已达到最大轮次, 禁止发起新一轮讨论; 若尚未运行 post_selection_diagnostics 且准备结束, 先要求系统运行 diagnostics; 若已无法形成候选池, 输出 decision_failed。"
    )
    return preamble + f"""
请读取所有研究员初始意见和已经完成的圆桌发言。若运行器没有自动提供, 将结构化 transcript 摘要粘贴在下面占位符:
{{{{COMMITTEE_TRANSCRIPT_JSON}}}}

当前 manager gate:
- 当前已完成讨论轮次: {current_round}
- 最大允许讨论轮次: {max_rounds}
- {continue_clause}

manager 决策要求:
- 必须输出顶层字段 next_round_decision, 不得省略; direct runner 只根据该字段决定是否启动下一轮。
- next_round_decision.action 只能是 "continue_discussion" / "run_post_selection_diagnostics" / "final_decision" / "decision_failed"。
- 若 action="continue_discussion", current_round 必须小于 max_rounds, can_open_next_round 必须为 true, next_round_questions 必须给出至少 1 个问题。
- 若 action="run_post_selection_diagnostics", 表示你已形成候选因子池但还没有最终定稿; can_open_next_round 必须为 false, next_round_questions 必须为空数组, 并必须输出 candidate_factors 或 candidate_factor_weights。
- 若 action="final_decision" 或 "decision_failed", can_open_next_round 必须为 false, next_round_questions 必须为空数组, 并必须同时输出完整最终 JSON contract。
- factor_weights 只允许包含 feature pack 中存在的标准因子代码。
- factor_weights 建议归一化到绝对值和或多头配置和为 1; 若决定失败, status 写 decision_failed。
- 必须说明 rejected_factors 和 data_gaps; 不得把缺数据当成已验证信号。
- 如果初始研究后直接结束且没有启动研究讨论轮, 最终 JSON 中 rounds 必须是 []。
- decision_status / continue_discussion 是兼容字段, 可同时输出, 但不得与 next_round_decision.action 冲突。
- 如果需要继续讨论且尚未达到最大轮次, 输出 next_round_decision.action="continue_discussion"。
- 如果已形成候选池但尚未看到 post_selection_diagnostics, 先输出 next_round_decision.action="run_post_selection_diagnostics", 等系统返回 diagnostics 后再做最终取舍和权重。
- 如果已经看到 post_selection_diagnostics 或本策略明确不需要 diagnostics, 才可输出 next_round_decision.action="final_decision", 且必须包含下面完整最终 JSON contract。
- 输出必须是 JSON, 不要 Markdown。

继续讨论 JSON contract:
{{
  "next_round_decision": {{
    "action": "continue_discussion",
    "current_round": {current_round},
    "max_rounds": {max_rounds},
    "can_open_next_round": true,
    "next_round_questions": ["下一轮需要四位研究员回答/攻防的问题"],
    "reason": "为什么需要继续讨论",
    "required_response": "four_researchers_parallel"
  }},
  "decision_status": "continue_discussion",
  "continue_discussion": true,
  "current_round": {current_round},
  "next_round_questions": ["下一轮需要四位研究员回答/攻防的问题"],
  "manager_notes": "为什么需要继续讨论",
  "data_gaps": ["仍未解决的数据缺口"]
}}

候选池 diagnostics 请求 JSON contract:
{_json(diagnostics_request_contract(current_round=current_round, max_rounds=max_rounds))}

最终 JSON contract:
{_json(committee_report_contract(current_round=current_round, max_rounds=max_rounds))}
"""


def render_manager_after_diagnostics_prompt(
    *,
    feature_pack: dict[str, Any],
    feature_pack_path: str | None,
    meeting_question: str,
    resource_manifest: list[dict[str, Any]] | None = None,
    resource_manifest_path: str | None = None,
    current_round: int | str,
    max_rounds: int,
) -> str:
    """Render the manager final prompt after deterministic candidate diagnostics."""
    resources = resource_manifest or []
    preamble = _common_preamble(
        role="manager",
        feature_pack=feature_pack,
        feature_pack_path=feature_pack_path,
        meeting_question=meeting_question,
        resource_manifest=resources,
        resource_manifest_path=resource_manifest_path,
        stage="manager_final_after_post_selection_diagnostics",
    )
    return preamble + f"""
请读取完整 transcript 和系统刚生成的 post_selection_diagnostics。diagnostics 是确定性检查结果, 用于剔除高相关重复因子、识别覆盖不足或缺失候选, 不是对风格价值的主观判断。

已完成讨论轮次: 使用触发 diagnostics 的 manager next_round_decision.current_round; 不要因为本模板位置固定而改写轮次。
最大允许讨论轮次: {max_rounds}

committee transcript:
{{{{COMMITTEE_TRANSCRIPT_JSON}}}}

post_selection_diagnostics:
{{{{POST_SELECTION_DIAGNOSTICS_JSON}}}}

manager 决策要求:
- 这一阶段不得再发起新一轮研究讨论, next_round_decision.action 只能是 "final_decision" 或 "decision_failed"。
- 如果 action="final_decision", manager_decision.post_selection_diagnostics_review.diagnostics_hash 必须等于 diagnostics 中的 diagnostics_hash。
- 必须解释高相关因子如何处理: removed_high_corr_factors 或 accepted_high_corr_pairs。
- 最终 factor_weights 只能包含保留下来的标准因子代码, 且必须与 selected_factors 对齐。
- 若 diagnostics 显示候选因子全部缺失或无法形成可信配置, 输出 decision_failed。
- 输出必须是 JSON, 不要 Markdown。

最终 JSON contract:
{_json(committee_report_contract(current_round="触发 diagnostics 的 current_round", max_rounds=max_rounds))}
"""


def render_prompt_bundle(
    *,
    feature_pack: dict[str, Any],
    feature_pack_path: str | None,
    meeting_question: str,
    resource_manifest: list[dict[str, Any]] | None = None,
    resource_manifest_path: str | None = None,
    rounds: int = 2,
) -> dict[str, str]:
    """Render all prompt files needed by a direct -p committee run."""
    if rounds < 1 or rounds > 2:
        raise ValueError("rounds must be in [1, 2]")
    prompts: dict[str, str] = {}
    for researcher in DEFAULT_RESEARCHERS:
        prompts[f"00_initial_{researcher}.md"] = render_researcher_initial_prompt(
            researcher=researcher,
            feature_pack=feature_pack,
            feature_pack_path=feature_pack_path,
            meeting_question=meeting_question,
            resource_manifest=resource_manifest,
            resource_manifest_path=resource_manifest_path,
        )
    prompts["01_manager_after_initial.md"] = render_manager_checkpoint_prompt(
        feature_pack=feature_pack,
        feature_pack_path=feature_pack_path,
        meeting_question=meeting_question,
        resource_manifest=resource_manifest,
        resource_manifest_path=resource_manifest_path,
        current_round=0,
        max_rounds=rounds,
    )
    for round_no in range(1, rounds + 1):
        for researcher in DEFAULT_RESEARCHERS:
            prompts[f"{round_no * 2:02d}_round_{round_no}_{researcher}.md"] = render_researcher_round_prompt(
                researcher=researcher,
                round_no=round_no,
                feature_pack=feature_pack,
                feature_pack_path=feature_pack_path,
                meeting_question=meeting_question,
                resource_manifest=resource_manifest,
                resource_manifest_path=resource_manifest_path,
            )
        if round_no < rounds:
            prompts[f"{round_no * 2 + 1:02d}_manager_after_round_{round_no}.md"] = render_manager_checkpoint_prompt(
                feature_pack=feature_pack,
                feature_pack_path=feature_pack_path,
                meeting_question=meeting_question,
                resource_manifest=resource_manifest,
                resource_manifest_path=resource_manifest_path,
                current_round=round_no,
                max_rounds=rounds,
            )
    prompts["98_manager_after_diagnostics.md"] = render_manager_after_diagnostics_prompt(
        feature_pack=feature_pack,
        feature_pack_path=feature_pack_path,
        meeting_question=meeting_question,
        resource_manifest=resource_manifest,
        resource_manifest_path=resource_manifest_path,
        current_round=rounds,
        max_rounds=rounds,
    )
    prompts["99_manager_final.md"] = render_manager_final_prompt(
        feature_pack=feature_pack,
        feature_pack_path=feature_pack_path,
        meeting_question=meeting_question,
        resource_manifest=resource_manifest,
        resource_manifest_path=resource_manifest_path,
        current_round=rounds,
        max_rounds=rounds,
    )
    return prompts


def write_prompt_bundle(
    *,
    feature_pack: dict[str, Any],
    feature_pack_path: str | Path,
    output_dir: str | Path,
    meeting_question: str,
    resource_manifest: list[dict[str, Any]] | None = None,
    resource_manifest_path: str | Path | None = None,
    rounds: int = 2,
    provider: str = "codex",
) -> dict[str, str]:
    """Write prompts and a runbook; return metadata for hashing."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    for stale_prompt in out.glob("*.md"):
        if stale_prompt.name != "RUNBOOK.md":
            stale_prompt.unlink()
    feature_path = str(Path(feature_pack_path).resolve())
    prompts = render_prompt_bundle(
        feature_pack=feature_pack,
        feature_pack_path=feature_path,
        meeting_question=meeting_question,
        resource_manifest=resource_manifest,
        resource_manifest_path=str(Path(resource_manifest_path).resolve()) if resource_manifest_path else None,
        rounds=rounds,
    )
    for name, text in prompts.items():
        (out / name).write_text(text, encoding="utf-8")

    bundle_hash = hash_text("\n".join(prompts[name] for name in sorted(prompts)))
    command_prefix = "codex exec" if provider == "codex" else "claude -p"
    diagnostics_output = out.parent.parent / "post_selection_diagnostics" / f"{out.name}.json"
    resource_arg = (
        f" --resource-manifest {Path(resource_manifest_path).resolve()}"
        if resource_manifest_path
        else ""
    )
    runbook_lines = [
        "# AI committee direct -p runbook",
        "",
        "Preferred runner (injects prior speeches into each round and preserves the exact sent prompt):",
        "",
        f".venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/run_direct_p_committee.py --prompt-dir {out} --execution-dir {out / 'executed'} --feature-pack {feature_path} --post-selection-diagnostics-output {diagnostics_output} --provider {provider} --rounds {rounds}",
        "",
        "Manual fallback: run each prompt and save stdout as JSON. If manager asks for run_post_selection_diagnostics, run the deterministic diagnostics script before 98_manager_after_diagnostics.md.",
        "",
    ]
    for name in prompts:
        json_name = name.replace(".md", ".json")
        runbook_lines.append(
            f"{command_prefix} \"$(cat {out / name})\" > {out / json_name}"
        )
    runbook_lines.extend(
        [
            "",
            "After manager JSON is produced, normalize it:",
            "",
            f".venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/committee_run.py --feature-pack {feature_path} --raw-response <execution_manifest.final_response_path or {out / 'executed' / '99_manager_final.json'}> --provider {provider} --model direct-p --prompt-hash <copy prompt_bundle_hash from {out / 'executed' / 'execution_manifest.json'}> --output {out / 'committee_report.json'}",
            "",
            "After committee report and ledger are produced, record the full decision process:",
            "",
            f".venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/record_decision_process.py --feature-pack {feature_path} --prompt-dir {out / 'executed'}{resource_arg} --committee-report {out / 'committee_report.json'} --output {out / 'decision_process.json'}",
            "",
        ]
    )
    (out / "RUNBOOK.md").write_text("\n".join(runbook_lines), encoding="utf-8")
    return {
        "prompt_bundle_hash": bundle_hash,
        "prompt_count": str(len(prompts)),
        "output_dir": str(out),
        "resource_manifest_path": str(resource_manifest_path) if resource_manifest_path else "",
    }
