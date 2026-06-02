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

STYLE_RESEARCH_FOCUS = {
    "growth": [
        "成长风格过去 1 年、半年、季度的相对走势和波动状态",
        "当前成长估值、盈利预期、景气线索与市场情绪的匹配度",
        "全量因子在当期 universe 内对成长暴露的方向、稳定性和近期变化",
        "哪些因子真正表达成长逻辑, 哪些只是短期价格噪音或风格错配",
    ],
    "value": [
        "价值风格过去 1 年、半年、季度的相对走势和回撤状态",
        "当前估值分位、股债性价比、盈利收益率与防御价值的匹配度",
        "全量因子在当期 universe 内对价值暴露的方向、稳定性和近期变化",
        "哪些因子体现估值/质量补偿, 哪些因子可能是价值陷阱或拥挤交易",
    ],
    "large_cap": [
        "大盘风格过去 1 年、半年、季度的相对走势、波动和拥挤状态",
        "当前流动性、风险偏好、行业结构与大盘风格的匹配度",
        "全量因子在当期 universe 内对大盘暴露的方向、稳定性和近期变化",
        "哪些因子体现规模/质量/稳定性, 哪些因子只是指数权重或行业偏置",
    ],
    "small_cap": [
        "小盘风格过去 1 年、半年、季度的相对走势、波动和拥挤状态",
        "当前市场情绪、流动性、交易活跃度与小盘风格的匹配度",
        "全量因子在当期 universe 内对小盘暴露的方向、稳定性和近期变化",
        "哪些因子体现小盘 alpha, 哪些因子可能带来流动性或尾部风险",
    ],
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
        "research_dossiers": [
            {
                "researcher": "growth|value|large_cap|small_cap",
                "research_stage": "value_judgment",
                "research_plan": ["研究员实际验证的问题"],
                "resource_audit": {"read_paths": [], "workspace_artifacts": [], "data_gaps": []},
                "evidence_map": [{"claim": "事实判断", "evidence": [], "strength": "strong|medium|weak"}],
                "style_state_assessment": {"direction": "overweight|neutral|underweight", "confidence": 0.0},
                "candidate_factors": [{"factor": "FACTOR_CODE", "reason": "选择机制"}],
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


def value_research_dossier_contract(researcher: str) -> dict[str, Any]:
    """Return the researcher value-judgment dossier contract."""
    return {
        "researcher": researcher,
        "research_stage": "value_judgment",
        "research_question": "本期该风格是否值得承担风险预算, 以及哪些因子最能表达该风格",
        "research_plan": [
            {
                "question": "需要验证的事实问题",
                "method": "读取哪些资源或运行哪些脚本",
                "expected_decision_use": "这个问题如何影响候选因子/风格风险预算",
            }
        ],
        "resource_audit": {
            "read_paths": ["实际读取的 feature/resource/cache/matrix 元数据路径"],
            "workspace_artifacts": [
                {
                    "path": "agent_workspace_path 下生成的脚本或结果",
                    "purpose": "该产物验证了什么",
                }
            ],
            "data_gaps": ["缺失字段、不可用资源或无法验证的问题"],
        },
        "evidence_map": [
            {
                "claim": "基于客观事实的判断",
                "evidence": ["统计结果、窗口表现、状态标签或资源路径"],
                "strength": "strong|medium|weak",
                "counter_evidence": ["反向证据或不确定性"],
            }
        ],
        "style_state_assessment": {
            "direction": "overweight|neutral|underweight",
            "confidence": 0.0,
            "reason": "为什么该风格当前应该加/平/减",
        },
        "candidate_factors": [
            {
                "factor": "FACTOR_CODE",
                "role_in_style": "该因子表达风格的机制",
                "evidence": ["选择该因子的事实依据"],
                "risks": ["该因子的风险"],
                "priority": 1,
            }
        ],
        "rejected_factors": [
            {
                "factor": "FACTOR_CODE",
                "reason": "为什么不选",
            }
        ],
        "factor_weight_suggestion": {"FACTOR_CODE": 0.0},
        "style_tilt_suggestion": 0.0,
        "confidence": 0.0,
        "next_questions_for_manager": ["需要 manager 或下一轮追问的问题"],
    }


def value_research_revision_contract(researcher: str, round_no: int) -> dict[str, Any]:
    """Return the researcher roundtable revision contract."""
    return {
        "round": round_no,
        "researcher": researcher,
        "research_stage": "value_judgment_revision",
        "manager_questions_addressed": ["本轮回答了哪些 manager 问题"],
        "peer_review": [
            {
                "target": "growth|value|large_cap|small_cap",
                "accepted_points": ["同意的事实或推理"],
                "challenged_points": ["不同意的事实或推理"],
                "reason": "挑战依据",
            }
        ],
        "updated_evidence": [
            {
                "claim": "新增或修正的判断",
                "evidence": ["新增事实、脚本结果或资源路径"],
                "impact": "如何改变候选因子/风格倾斜",
            }
        ],
        "candidate_factor_revision": [
            {
                "factor": "FACTOR_CODE",
                "action": "keep|add|remove|downgrade",
                "reason": "修正原因",
            }
        ],
        "factor_weight_revision": {"FACTOR_CODE": 0.0},
        "risk_notes": ["仍需技术判断验证的风险"],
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

研究哲学:
- 先做价值判断, 再做技术判断。
- 价值判断是在当前数据、资源、市场环境和风格证据下, 判断哪些风格/因子值得相信; 这个阶段允许你在一个 agent 生命周期内自主阅读资源、制定研究计划、编写临时脚本、交叉验证证据并形成 research_dossier。
- 技术判断发生在候选因子池形成之后, 由系统 deterministic diagnostics 和 manager 约束判断完成; 研究员不要提前手工替代系统的组合优化、回测或相关性裁决。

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

本次是完整价值判断研究 session, 不只是发表观点。你需要自己设计研究路径并执行:
- 先列出你要验证的问题, 再读取资源和必要的历史状态。
- 可在 agent_workspace_path 下写脚本做窗口统计、横截面比较、风格暴露排序、因子筛选表等。
- 必须把事实证据、反证、数据缺口和主观结论分开。
- 选择 3-5 个候选因子; 当前不要做全候选相关性裁决, 相关性由后续 post_selection_diagnostics 计算。

建议重点:
{_json(STYLE_RESEARCH_FOCUS.get(researcher, []))}

请输出 JSON:
{_json(value_research_dossier_contract(researcher))}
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

本轮不是重复初始结论, 而是对价值判断 dossier 做复核:
- 回答 manager 的 next_round_questions。
- 评价其他研究员的证据链, 区分“事实不同意”和“价值权重不同意”。
- 可以继续在 agent_workspace_path 下补充脚本或表格, 但只为修正价值判断服务。
- 不要手工做最终组合优化; 对高相关、覆盖不足等问题只记录为 risk_notes, 等系统 diagnostics。

请输出 JSON:
{_json(value_research_revision_contract(researcher, round_no))}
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
- 你首先做价值判断治理: 判断四位研究员的 research_dossier 是否足以形成候选因子池。
- 如果价值判断证据不足、互相冲突或关键数据缺口影响结论, 且 current_round < max_rounds, 输出 continue_discussion 并给出下一轮具体研究问题。
- 如果价值判断已足够形成候选因子池, 输出 run_post_selection_diagnostics; 不要跳过系统 diagnostics 直接定最终因子权重。
- 如果价值判断阶段已经无法形成可信候选池, 输出 decision_failed。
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
- 最终 JSON 中 research_dossiers 应保留四位研究员价值判断 dossier 的摘要或完整结构; 不要只写一句 initial opinion。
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
