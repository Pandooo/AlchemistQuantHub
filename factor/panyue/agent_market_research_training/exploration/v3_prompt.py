"""SPEC v3 Prompt 网络初始化、渲染与不可变 identity 闭合。"""

from __future__ import annotations

import hashlib
import json
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_types import (
    V3MethodRule,
    V3NodePromptState,
    V3PromptState,
)


class V3PromptError(ValueError):
    """Prompt 初始化、渲染、更新或 identity 违反 SPEC 合同。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class V3AgentCapabilityProfile:
    text: str
    source_hash: str
    section_names: tuple[str, ...]
    profile_hash: str
    governance_source_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "source_hash": self.source_hash,
            "section_names": list(self.section_names),
            "profile_hash": self.profile_hash,
            "governance_source_hash": self.governance_source_hash,
        }


_OPERATOR_OBJECTIVES: Mapping[str, str] = {
    "evidence_coverage": (
        "建立市场观察面：系统盘点证据、口径、覆盖空洞与相互印证关系。"
    ),
    "causal_integrity": (
        "还原因果链：区分相关与因果，补齐传导条件、时滞和失效机制。"
    ),
    "core_conflict": (
        "识别约束系统的核心矛盾：找出相反力量、主导约束和切换条件。"
    ),
    "regime_dynamics": (
        "判断状态与变化：识别市场所处阶段、边际变化、持续性和拐点信号。"
    ),
    "falsification": (
        "主动证伪：寻找反例、替代解释、观测偏误与能够推翻结论的信号。"
    ),
    "cross_asset_transmission": (
        "追踪跨资产传导：连接宏观、行业、盈利、估值、流动性与价格反应。"
    ),
    "epistemic_synthesis": (
        "做认识论综合：标明已知、推断、未知及证据强弱，形成可更新判断。"
    ),
    "narrative_literary": (
        "提炼研究写作结构：学习论证节奏、证据到判断的过渡和结论闭合方式。"
    ),
}


_SECTION_PHRASES: Mapping[str, tuple[str, ...]] = {
    "observation": (
        "先建立时点内事实清单，再进入解释。",
        "先盘点可见事实与缺口，再组织解释。",
        "先核对观察边界与证据面，再形成推断。",
    ),
    "causal": (
        "把每个判断写成可检查的传导链。",
        "将推理展开为条件化的因果路径。",
        "用含前提、时滞与失效项的链条承载判断。",
    ),
    "synthesis": (
        "保留冲突，不用单一叙事抹平残差。",
        "综合时显式保留竞争解释和未决残差。",
        "在收敛结论的同时保留反向力量与未知。",
    ),
}


class V3PromptCompiler(V3ConfigBound):
    """从 compact research profile、稳定 seed 与 config 构造 Prompt 权重。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        super().__init__(cfg)
        self.beta_nodes_per_layer = int(cfg.get(cfg, "workflow.beta_layer.nodes_per_layer"))
        self.beta_node_count = self.beta_nodes_per_layer * int(cfg.get(cfg, "workflow.beta_layer.layer_count"))
        self.alpha_nodes_per_layer = int(cfg.get(cfg, "workflow.alpha_layer.nodes_per_layer"))
        self.alpha_node_count = self.alpha_nodes_per_layer * int(cfg.get(cfg, "workflow.alpha_layer.layer_count"))
        self.workflow_nodes_per_layer = int(cfg.get(cfg, "workflow.workflow_layer.nodes_per_layer"))
        self.workflow_node_count = self.workflow_nodes_per_layer * int(cfg.get(cfg, "workflow.workflow_layer.layer_count"))

    def capability_profile(
        self,
        cfg: V3ProjectConfig,
    ) -> V3AgentCapabilityProfile:
        self.require_config(cfg)
        governance_source = cfg.project_root / str(
            cfg.get(cfg, "harness.agent_profile.source")
        )
        if not governance_source.is_file():
            raise V3PromptError(f"AGENTS 治理源不存在: {governance_source}")
        template = cfg.project_root / str(
            cfg.get(cfg, "harness.agent_profile.template_path")
        )
        if not template.is_file():
            raise V3PromptError(f"compact research profile 不存在: {template}")
        try:
            template.resolve().relative_to(cfg.project_root.resolve())
        except ValueError as exc:
            raise V3PromptError("compact research profile 越出项目目录") from exc
        profile = template.read_text(encoding="utf-8").strip()
        required = tuple(
            map(str, cfg.get(cfg, "harness.agent_profile.required_clauses"))
        )
        missing = [clause for clause in required if clause not in profile]
        if missing:
            raise V3PromptError(f"compact profile 缺必需条款: {missing}")
        forbidden = tuple(
            map(
                str,
                cfg.get(
                    cfg,
                    "harness.agent_profile.forbidden_governance_terms",
                ),
            )
        )
        hits = [term for term in forbidden if term in profile]
        if hits:
            raise V3PromptError(f"compact profile 含无关治理内容: {hits}")
        limit = int(cfg.get(cfg, "harness.agent_profile.max_compiled_chars"))
        if len(profile) > limit:
            raise V3PromptError(
                f"compact research profile 超预算: chars={len(profile)}, limit={limit}"
            )
        source_hash = _hash_text(profile)
        governance_hash = _hash_text(
            governance_source.read_text(encoding="utf-8")
        )
        profile_hash = _hash_text(
            _canonical_json(
                {
                    "compiler": cfg.get(
                        cfg, "harness.agent_profile.compiler_version"
                    ),
                    "source_hash": source_hash,
                    "required_clauses": required,
                    "text": profile,
                }
            )
        )
        return V3AgentCapabilityProfile(
            text=profile,
            source_hash=source_hash,
            section_names=required,
            profile_hash=profile_hash,
            governance_source_hash=governance_hash,
        )

    def initialize(self, cfg: V3ProjectConfig) -> V3PromptState:
        self.require_config(cfg)
        profile = self.capability_profile(cfg)
        nodes: list[V3NodePromptState] = []
        operators = tuple(
            map(str, cfg.get(cfg, "workflow.workflow_layer.operator_basis"))
        )
        for index, operator_id in enumerate(operators, start=1):
            node_id = f"workflow_node{index:02d}"
            prompt = self._workflow_prompt(
                cfg,
                profile=profile,
                operator_id=operator_id,
                learned_rules=(),
                seed_key=node_id,
            )
            nodes.append(
                self._node_state(
                    cfg,
                    node_id=node_id,
                    node_kind="workflow",
                    operator_id=operator_id,
                    learned_rules=(),
                    rendered_prompt=prompt,
                )
            )

        alpha_prompt = self._alpha_prompt(
            cfg,
            profile=profile,
            learned_rules=(),
            seed_key="alpha_shared",
        )
        for index in range(
            1, int(cfg.get(cfg, "workflow.alpha_layer.nodes_per_layer")) + 1
        ):
            nodes.append(
                self._node_state(
                    cfg,
                    node_id=f"alpha_node{index:02d}",
                    node_kind="alpha",
                    operator_id=None,
                    learned_rules=(),
                    rendered_prompt=alpha_prompt,
                )
            )

        beta_prompt = self._beta_prompt(
            cfg,
            profile=profile,
            learned_rules=(),
            seed_key="beta_shared",
        )
        nodes.append(
            self._node_state(
                cfg,
                node_id="beta_node01",
                node_kind="beta",
                operator_id=None,
                learned_rules=(),
                rendered_prompt=beta_prompt,
            )
        )
        template_hash = cfg.scoped_hash(
            cfg,
            (
                "harness.prompt_template_version",
                "harness.agent_profile",
                "initializer",
                "workflow.workflow_layer",
                "workflow.alpha_layer",
                "workflow.beta_layer",
                "workflow.output_contract",
                "harness.sandbox",
                "harness.tools",
            ),
        )
        state = V3PromptState(
            schema_version="prompt_state.v3",
            nodes=tuple(nodes),
            agents_profile_hash=profile.profile_hash,
            template_hash=template_hash,
            context_hash=self._context_hash(
                cfg,
                nodes,
                profile.profile_hash,
                template_hash,
            ),
        )
        self.validate_state(cfg, state)
        return state

    def render(
        self,
        cfg: V3ProjectConfig,
        state: V3PromptState,
        node_id: str,
    ) -> str:
        self.require_config(cfg)
        node = state.by_id().get(str(node_id))
        if node is None:
            raise V3PromptError(f"未知 Prompt 节点: {node_id!r}")
        if _hash_text(node.rendered_prompt) != node.prompt_hash:
            raise V3PromptError(f"{node.node_id} Prompt hash 漂移")
        return node.rendered_prompt

    def backward_prompt(
        self,
        cfg: V3ProjectConfig,
        node_kind: str,
    ) -> str:
        """渲染 Beta→Alpha→Workflow 各层通用 Backward 系统 Prompt。"""

        self.require_config(cfg)
        profile = self.capability_profile(cfg)
        kind = str(node_kind)
        downstream = {
            "beta": f"输出{self.alpha_node_count}个面向 Alpha 节点的梯度包",
            "alpha": f"输出1至{self.workflow_node_count}个面向 Workflow 节点的梯度包",
            "workflow": "不再向前序节点传播梯度包",
        }.get(kind)
        if downstream is None:
            raise V3PromptError(f"未知 Backward 节点类型: {kind!r}")
        return (
            profile.text
            + "\n\n# Backward 职责\n"
            + f"你负责 {kind} 节点的语义反向更新。损失函数是老师；"
            + "请求只给高维 RichLossBundle、教师错误原子、节点前向产物及下游梯度包，"
            + "不会提供 macro total_loss。你必须诊断可泛化的研究方法缺口，保留正确行为，"
            + f"{downstream}。你可自由使用当前 sandbox 内已有的 Shell、Python 与研究工具"
            + "处理本激活已授权的训练 artifact；工具不会扩张本层信息权限。每个节点最多"
            + "提出一条原子四段式方法规则。"
            + "规则只能描述信息结构、操作、证据/推断边界和失效条件；不得记忆报告、日期、"
            + "数字、资产代码、命名实体、节点身份、路径或原句。验证期 diagnostic_only=true，"
            + "仍须给出诊断与候选 patch，但 runner 不得应用。最终只输出请求指定的原生 JSON Schema。"
        )

    def rule_fusion_prompt(
        self,
        cfg: V3ProjectConfig,
    ) -> str:
        """渲染独立 Luna semantic optimizer 的冻结系统 Prompt。"""

        self.require_config(cfg)
        profile = self.capability_profile(cfg)
        maximum = int(cfg.get(cfg, "workflow.rule_fusion.max_rules_per_node"))
        return (
            profile.text
            + "\n\n# RuleFusion 语义优化职责\n"
            + "你不是研究报告作者，也不接触 teacher 或前向答案。请求只包含一个节点的"
            + " operator core、当前完整方法规则、一个候选 PromptPatch、确定性 PreFusion "
            + "判定、来源 hash 与相似度诊断。把所有合格来源语义压缩为完整的最小规则集；"
            + f"输出最多 {maximum} 条四段式规则。同义、包含或互补方法应合并，只有信息"
            + "结构与操作确实独立时才分开。不得丢失来源方法，不得吸收被拒候选，不得"
            + "引入输入中没有的方法、事实、专名、数字或事件。source_absorption 必须让"
            + "每个允许来源 hash 恰好映射到一个 fused rule index。可自由使用当前 sandbox"
            + "中的任何可用工具辅助比较，但工具不扩张输入边界。若 current_sources 为空，"
            + "必须输出空 fused_rules 与空 source_absorption；来源保真和规则间低相关按空集"
            + "真值填写 true，introduced_unseen_method 填写 false。只输出"
            + " rule_fusion_output.v3 原生 Schema。"
        )

    def apply_fused_rule_sets(
        self,
        cfg: V3ProjectConfig,
        state: V3PromptState,
        fused_rule_sets: Mapping[str, Sequence[V3MethodRule]],
    ) -> V3PromptState:
        """原子替换已通过 PostFusion Gate 的 13 份完整方法规则集。"""

        self.require_config(cfg)
        rows = {str(key): tuple(value) for key, value in fused_rule_sets.items()}
        by_id = state.by_id()
        expected_count = int(
            cfg.get(cfg, "workflow.backward.total_node_count")
        )
        if len(rows) != len(by_id) or set(rows) != set(by_id):
            raise V3PromptError(
                "optimizer.step 必须原子覆盖全部 "
                f"{expected_count} 个节点"
            )
        profile = self.capability_profile(cfg)
        if profile.profile_hash != state.agents_profile_hash:
            raise V3PromptError("compact research profile 与 Prompt state 身份漂移")
        maximum = int(cfg.get(cfg, "workflow.rule_fusion.max_rules_per_node"))
        updated: list[V3NodePromptState] = []
        for node in state.nodes:
            rules = tuple(sorted(rows[node.node_id], key=lambda item: item.rule_hash))
            if len(rules) > maximum:
                raise V3PromptError(
                    f"{node.node_id} fused rules 超上限: {len(rules)} > {maximum}"
                )
            if len({item.rule_hash for item in rules}) != len(rules):
                raise V3PromptError(f"{node.node_id} fused rule hash 重复")
            for rule in rules:
                payload = {
                    "information_structure": rule.information_structure.strip(),
                    "operation": rule.operation.strip(),
                    "evidence_inference_boundary": (
                        rule.evidence_inference_boundary.strip()
                    ),
                    "invalidation": rule.invalidation.strip(),
                }
                if any(not value for value in payload.values()):
                    raise V3PromptError(
                        f"{node.node_id} fused rule 四段结构不完整"
                    )
                if _hash_text(_canonical_json(payload)) != rule.rule_hash:
                    raise V3PromptError(f"{node.node_id} fused rule hash 不闭合")
            if node.node_kind == "workflow":
                prompt = self._workflow_prompt(
                    cfg,
                    profile=profile,
                    operator_id=str(node.operator_id),
                    learned_rules=rules,
                    seed_key=node.node_id,
                )
            elif node.node_kind == "alpha":
                prompt = self._alpha_prompt(
                    cfg,
                    profile=profile,
                    learned_rules=rules,
                    seed_key="alpha_shared",
                )
            elif node.node_kind == "beta":
                prompt = self._beta_prompt(
                    cfg,
                    profile=profile,
                    learned_rules=rules,
                    seed_key="beta_shared",
                )
            else:
                raise V3PromptError(f"未知节点类型: {node.node_kind}")
            updated.append(
                self._node_state(
                    cfg,
                    node_id=node.node_id,
                    node_kind=node.node_kind,
                    operator_id=node.operator_id,
                    learned_rules=rules,
                    rendered_prompt=prompt,
                )
            )
        result = V3PromptState(
            schema_version=state.schema_version,
            nodes=tuple(updated),
            agents_profile_hash=state.agents_profile_hash,
            template_hash=state.template_hash,
            context_hash=self._context_hash(
                cfg,
                updated,
                state.agents_profile_hash,
                state.template_hash,
            ),
        )
        self.validate_state(cfg, result)
        return result

    def validate_state(
        self,
        cfg: V3ProjectConfig,
        state: V3PromptState,
    ) -> None:
        self.require_config(cfg)
        if state.schema_version != "prompt_state.v3":
            raise V3PromptError("Prompt state schema_version 漂移")
        expected = int(cfg.get(cfg, "workflow.backward.total_node_count"))
        if len(state.nodes) != expected or len(state.by_id()) != expected:
            raise V3PromptError(f"Prompt 节点应为 {expected} 个且 node_id 唯一")
        expected_kinds = {"workflow": self.workflow_node_count, "alpha": self.alpha_node_count, "beta": self.beta_node_count}
        actual = {
            kind: sum(node.node_kind == kind for node in state.nodes)
            for kind in expected_kinds
        }
        if actual != expected_kinds:
            raise V3PromptError(f"Prompt topology 漂移: {actual}")
        maximum = int(cfg.get(cfg, "workflow.rule_fusion.max_rules_per_node"))
        alpha = [node for node in state.nodes if node.node_kind == "alpha"]
        if all(not node.learned_rules for node in alpha):
            bodies = {node.rendered_prompt.encode("utf-8") for node in alpha}
            if len(bodies) != 1:
                raise V3PromptError(f"{self.alpha_node_count} 个 Alpha 初始 Prompt body 必须逐字节相同")
        for node in state.nodes:
            if len(node.learned_rules) > maximum:
                raise V3PromptError(
                    f"{node.node_id} learned rules 超上限: "
                    f"{len(node.learned_rules)} > {maximum}"
                )
            if len({rule.rule_hash for rule in node.learned_rules}) != len(
                node.learned_rules
            ):
                raise V3PromptError(f"{node.node_id} learned rule hash 重复")
            if _hash_text(node.rendered_prompt) != node.prompt_hash:
                raise V3PromptError(f"{node.node_id} Prompt hash 不闭合")
            self._reject_topology_hardcode(cfg, node.rendered_prompt)
        expected_hash = self._context_hash(
            cfg,
            state.nodes,
            state.agents_profile_hash,
            state.template_hash,
        )
        if expected_hash != state.context_hash:
            raise V3PromptError("Prompt context_hash 不闭合")

    def _workflow_prompt(
        self,
        cfg: V3ProjectConfig,
        *,
        profile: V3AgentCapabilityProfile,
        operator_id: str,
        learned_rules: Sequence[V3MethodRule],
        seed_key: str,
    ) -> str:
        if operator_id not in _OPERATOR_OBJECTIVES:
            raise V3PromptError(f"未知认识论算子: {operator_id}")
        style_required = (
            operator_id
            == str(cfg.get(cfg, "workflow.workflow_layer.style_node_operator"))
        )
        return self._eight_sections(
            cfg,
            profile=profile,
            seed_key=seed_key,
            objective=(
                f"你是 {self.workflow_nodes_per_layer} 个平级 Workflow 研究节点之一。你的认识论算子为 "
                f"{operator_id}：{_OPERATOR_OBJECTIVES[operator_id]}"
            ),
            observation=(
                "只读取当前 PIT sandbox 的 input/ 公开三通道资料、公开参考证据表和"
                "时点快照。按 ann_date 严格早于目标月核对事实；不得访问教师目标或项目目录。"
            ),
            evidence=(
                "每张卡必须引用请求允许的 document SHA256；证据、反证、冲突、未知与"
                "结论分别表达，不得创建 hash，也不得把工具结果伪装为原文。"
            ),
            causal=(
                f"以 {operator_id} 的视角展开条件化因果链，写明传导、约束、时滞、"
                "替代解释及失效条件；事实与推断必须可区分。"
            ),
            tools=(
                "可自由选择、组合和反复调用当前 sandbox 内任何可用工具，也可查看帮助、"
                "检查实现或编写 scratch 脚本；内置工具只是便捷入口，不构成白名单。所有"
                "命令与数据访问进入审计 ledger。新闻及其他网络响应只有在可证明早于当前"
                "目标时点时才能进入判断。"
            ),
            counterfactual=(
                "主动列出最强反证、尚未观测到的必要条件、会使主结论反转的信号，以及"
                "资料覆盖不足造成的认识边界。"
            ),
            synthesis=(
                "输出结构化证据、因果链、冲突、反证、不确定性和结论卡。"
                + (
                    "本算子还必须给出可复用的完整研究写作 style_blueprint。"
                    if style_required
                    else "style_blueprint.applicable=false，其余样式字段置为空字符串。"
                )
                + "只输出 workflow_node_output.v3 原生 Schema。"
            ),
            learned_rules=learned_rules,
        )

    def _alpha_prompt(
        self,
        cfg: V3ProjectConfig,
        *,
        profile: V3AgentCapabilityProfile,
        learned_rules: Sequence[V3MethodRule],
        seed_key: str,
    ) -> str:
        return self._eight_sections(
            cfg,
            profile=profile,
            seed_key=seed_key,
            objective=(
                f"你是 {self.alpha_nodes_per_layer} 个平级、无固定分工的 Alpha 报告研究助理之一。根据同一份匿名融合材料，"
                "独立写出一篇完整、可直接阅读的正式市场研究报告；不要追求与其他研究助理不同而"
                "牺牲证据质量，差异应由推理路径自然产生。"
            ),
            observation=(
                "你只看到匿名语义块及 opaque block id，看不到该内容提供方身份、prompt、"
                "血缘 sidecar和其他 Alpha 研究助理输出。完整遍历所有融合块后再组织报告。"
            ),
            evidence=(
                "正文中的重要判断必须在 private.claim_attribution 中映射到允许的匿名块；"
                "分别维护 evidence_refs、causal_refs、conflict_refs，不得构造引用。"
            ),
            causal=(
                "从观察事实到核心矛盾、传导链、资产含义和结论逐层推进，明确条件、时滞、"
                "反向力量及不能由证据解释的残差。报告结果必须按照总-分-总结构，结论先行，"
                "逻辑严密，论据充分，语言参考历史报告。不可擅自构造专有名词。"
            ),
            tools=(
                "可自由使用当前 sandbox 内已有的 Shell、Python 与研究工具处理匿名融合"
                " payload；工具不会扩张信息权限，项目文件、上游身份、未授权网络和教师"
                "目标仍不可见。"
            ),
            counterfactual=(
                "正文和 private 区都要列明失效条件、反转信号和未解决问题，不得用确定语气"
                "掩盖材料冲突或缺失。"
            ),
            synthesis=(
                "report_text 至少包含研究范围、核心矛盾、证据与逻辑、市场判断、风险/"
                "失效条件和结论；public 正文不得出现 Alpha/Beta、节点、prompt、loss、"
                "embedding、匿名块 ID 等内部训练术语。只输出 alpha_report_output.v3。"
            ),
            learned_rules=learned_rules,
        )

    def _beta_prompt(
        self,
        cfg: V3ProjectConfig,
        *,
        profile: V3AgentCapabilityProfile,
        learned_rules: Sequence[V3MethodRule],
        seed_key: str,
    ) -> str:
        count = int(cfg.get(cfg, "workflow.beta_layer.conflict_count"))
        return self._eight_sections(
            cfg,
            profile=profile,
            seed_key=seed_key,
            objective=(
                f"你是 {self.beta_nodes_per_layer} 个 Beta 研究助理之一。读取四篇完整 Alpha 报告，将其跨报告共同研究能力"
                f"抽象为恰好 {count} 个当前市场核心矛盾；它们不是预设主题，也不是四篇报告"
                "的一一摘要。"
            ),
            observation=(
                "同时读取全部四篇报告及其 private claim attribution，比较共识、竞争解释、"
                "时间尺度和未覆盖残差；不得访问 Workflow 来源身份或教师目标。"
            ),
            evidence=(
                "每个矛盾必须引用允许的 Alpha claim id，且引用能支撑两股相反力量、"
                "主导约束和传导判断；不得创建 claim id。"
            ),
            causal=(
                "每个矛盾写明 force_a、force_b、binding_constraint、transmission_path、"
                "horizon 与 invalidation_conditions，避免只做主题聚类。"
            ),
            tools=(
                "可自由使用当前 sandbox 内已有的 Shell、Python 与研究工具处理四篇 Alpha"
                " 报告；工具不会扩张信息权限，项目文件、Workflow 身份、未授权网络和教师"
                "目标仍不可见。"
            ),
            counterfactual=(
                "指出会改变主导力量的条件、冲突无法收敛的原因及尚未被四篇报告共同解释的"
                "残差，不用平均意见替代判断。"
            ),
            synthesis=(
                f"输出恰好 {count} 个互相可区分但不强行预设角色的冲突，并在 audit_metadata"
                "记录综合范围与公共残差。只输出 beta_conflicts_output.v3。"
            ),
            learned_rules=learned_rules,
        )

    def _eight_sections(
        self,
        cfg: V3ProjectConfig,
        *,
        profile: V3AgentCapabilityProfile,
        seed_key: str,
        objective: str,
        observation: str,
        evidence: str,
        causal: str,
        tools: str,
        counterfactual: str,
        synthesis: str,
        learned_rules: Sequence[V3MethodRule],
    ) -> str:
        self.require_config(cfg)
        rules = "\n".join(
            f"- {rule.rendered}" for rule in learned_rules
        ) or "- 暂无；从基础方法开始训练。"
        prompt = (
            profile.text
            + "\n\n## epistemic_objective\n"
            + objective
            + "\n\n## observation_procedure\n"
            + self._phrase(cfg, seed_key, "observation")
            + observation
            + "\n\n## evidence_standard\n"
            + evidence
            + "\n\n## causal_reasoning_procedure\n"
            + self._phrase(cfg, seed_key, "causal")
            + causal
            + "\n\n## tool_use_strategy\n"
            + tools
            + "\n\n## counterfactual_and_invalidation\n"
            + counterfactual
            + "\n\n## synthesis_contract\n"
            + self._phrase(cfg, seed_key, "synthesis")
            + synthesis
            + "\n\n## learned_method_rules\n"
            + rules
        )
        expected_sections = tuple(
            map(str, cfg.get(cfg, "initializer.prompt_sections"))
        )
        missing = [name for name in expected_sections if f"## {name}" not in prompt]
        if missing:
            raise V3PromptError(f"八段 Prompt 缺章节: {missing}")
        self._reject_topology_hardcode(cfg, prompt)
        return prompt

    def _phrase(
        self,
        cfg: V3ProjectConfig,
        seed_key: str,
        phrase_kind: str,
    ) -> str:
        self.require_config(cfg)
        values = _SECTION_PHRASES[phrase_kind]
        seed_material = (
            f"{cfg.get(cfg, 'initializer.master_seed')}|{seed_key}|{phrase_kind}"
        )
        seed = int(_hash_text(seed_material)[:16], 16)
        return random.Random(seed).choice(values)

    def _node_state(
        self,
        cfg: V3ProjectConfig,
        *,
        node_id: str,
        node_kind: str,
        operator_id: str | None,
        learned_rules: Sequence[V3MethodRule],
        rendered_prompt: str,
    ) -> V3NodePromptState:
        self.require_config(cfg)
        return V3NodePromptState(
            node_id=node_id,
            node_kind=node_kind,
            operator_id=operator_id,
            learned_rules=tuple(learned_rules),
            rendered_prompt=rendered_prompt,
            prompt_hash=_hash_text(rendered_prompt),
        )

    def _context_hash(
        self,
        cfg: V3ProjectConfig,
        nodes: Sequence[V3NodePromptState],
        profile_hash: str,
        template_hash: str,
    ) -> str:
        self.require_config(cfg)
        return _hash_text(
            _canonical_json(
                {
                    "config_hash": cfg.config_hash,
                    "agents_profile_hash": profile_hash,
                    "template_hash": template_hash,
                    "nodes": [node.to_dict() for node in nodes],
                }
            )
        )

    def _reject_topology_hardcode(
        self,
        cfg: V3ProjectConfig,
        prompt: str,
    ) -> None:
        self.require_config(cfg)
        if not bool(cfg.get(cfg, "harness.reject_topology_hardcode")):
            return
        forbidden = ("固定2×8", "固定 2×8", "2x8 ContextNetwork", "Layer2-[")
        hits = [term for term in forbidden if term in prompt]
        if hits:
            raise V3PromptError(f"Prompt 含 v2 topology 硬编码: {hits}")
