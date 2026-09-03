"""AGENTS能力注入、动态Prompt初始化与原子PromptPatch。"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from .v2_config import V2ConfigBound, V2ProjectConfig
from .v2_types import V2NodeDirection, V2NodePromptState, V2PromptState


class V2PromptError(ValueError):
    """Prompt 初始化、动态渲染或 patch 违反冻结协议。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _heading_level(line: str) -> int | None:
    match = re.match(r"^(#{1,6})\s+", line)
    return None if match is None else len(match.group(1))


def _heading_title(line: str) -> str:
    return re.sub(r"^#{1,6}\s+", "", line).strip()


def _extract_heading(lines: list[str], wanted: str) -> list[str]:
    for index, line in enumerate(lines):
        level = _heading_level(line)
        if level is None:
            continue
        title = _heading_title(line)
        if wanted not in title:
            continue
        output = [line]
        for next_line in lines[index + 1 :]:
            next_level = _heading_level(next_line)
            if next_level is not None and next_level <= level:
                break
            output.append(next_line)
        return output
    return []


def _extract_principle(lines: list[str], wanted: str) -> list[str]:
    marker = re.compile(rf"^\*\*{re.escape(wanted)}\s*[—-]")
    start: int | None = None
    for index, line in enumerate(lines):
        if marker.search(line.strip()):
            start = index
            break
    if start is None:
        return []
    output = [lines[start]]
    for line in lines[start + 1 :]:
        if re.match(r"^\*\*P\d+\s*[—-]", line.strip()):
            break
        if _heading_level(line) is not None:
            break
        output.append(line)
    return output


@dataclass(frozen=True)
class V2AgentCapabilityProfile:
    text: str
    source_hash: str
    section_names: tuple[str, ...]
    profile_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "source_hash": self.source_hash,
            "section_names": list(self.section_names),
            "profile_hash": self.profile_hash,
        }


class V2PromptCompiler(V2ConfigBound):
    """从 AGENTS.md 与 config 动态渲染全部节点Prompt。"""

    def __init__(self, cfg: V2ProjectConfig) -> None:
        super().__init__(cfg)

    def capability_profile(
        self,
        cfg: V2ProjectConfig,
    ) -> V2AgentCapabilityProfile:
        self.require_config(cfg)
        source = cfg.project_root / str(cfg.get("harness.agent_profile.source"))
        if not source.is_file():
            raise V2PromptError(f"AGENTS能力源不存在: {source}")
        raw = source.read_text(encoding="utf-8")
        lines = raw.splitlines()
        selected: list[str] = []
        included: list[str] = []
        for wanted in cfg.get("harness.agent_profile.include_sections"):
            name = str(wanted)
            block = (
                _extract_principle(lines, name)
                if re.fullmatch(r"P\d+", name)
                else _extract_heading(lines, name)
            )
            if not block:
                raise V2PromptError(f"AGENTS.md 未找到能力段 {name!r}")
            included.append(name)
            selected.extend(block)
        persona = cfg.get("harness.agent_profile.persona")
        profile = (
            "# Workflow节点人格\n"
            f"角色：{persona['role']}\n"
            "行为特征："
            + "；".join(map(str, persona["traits"]))
            + "\n\n# AQH能力与约束\n"
            + "\n".join(selected).strip()
        )
        limit = int(cfg.get("harness.agent_profile.max_compiled_chars"))
        if len(profile) > limit:
            raise V2PromptError(
                f"AGENTS能力Profile超预算: chars={len(profile)}, limit={limit}"
            )
        source_hash = _hash_text(raw)
        profile_hash = _hash_text(
            _canonical_json(
                {
                    "compiler": cfg.get("harness.agent_profile.compiler_version"),
                    "source_hash": source_hash,
                    "sections": included,
                    "text": profile,
                }
            )
        )
        return V2AgentCapabilityProfile(
            text=profile,
            source_hash=source_hash,
            section_names=tuple(included),
            profile_hash=profile_hash,
        )

    def initialize(self, cfg: V2ProjectConfig) -> V2PromptState:
        self.require_config(cfg)
        profile = self.capability_profile(cfg)
        nodes: list[V2NodePromptState] = []
        semantic = cfg.get("workflow.semantic")
        generation = cfg.get("workflow.generation")
        operators = tuple(map(str, semantic["operator_basis"]))
        for layer_index in range(1, int(semantic["layer_count"]) + 1):
            for node_index, operator_id in enumerate(operators, start=1):
                node_id = f"semantic_layer{layer_index:02d}_node{node_index:02d}"
                prompt = self._semantic_prompt(
                    cfg,
                    profile=profile,
                    operator_id=operator_id,
                    learned_rules=(),
                )
                nodes.append(
                    V2NodePromptState(
                        node_id=node_id,
                        node_kind="semantic",
                        operator_id=operator_id,
                        learned_rules=(),
                        prompt_hash=_hash_text(prompt),
                    )
                )
        generation_prompt = self._generation_prompt(
            cfg,
            profile=profile,
            learned_rules=(),
        )
        generation_hash = _hash_text(generation_prompt)
        for layer_index in range(1, int(generation["layer_count"]) + 1):
            for node_index in range(1, int(generation["nodes_per_layer"]) + 1):
                nodes.append(
                    V2NodePromptState(
                        node_id=f"generation_layer{layer_index:02d}_node{node_index:02d}",
                        node_kind="generation",
                        operator_id=None,
                        learned_rules=(),
                        prompt_hash=generation_hash,
                    )
                )
        template_hash = cfg.scoped_hash(
            (
                "harness.prompt_template_version",
                "harness.agent_profile",
                "workflow",
                "initializer",
            )
        )
        context_hash = self._context_hash(cfg, nodes, profile.profile_hash, template_hash)
        state = V2PromptState(
            schema_version="prompt_state.v2.1",
            nodes=tuple(nodes),
            agents_profile_hash=profile.profile_hash,
            template_hash=template_hash,
            context_hash=context_hash,
        )
        self.validate_state(cfg, state)
        return state

    def render(
        self,
        cfg: V2ProjectConfig,
        state: V2PromptState,
        node_id: str,
    ) -> str:
        self.require_config(cfg)
        profile = self.capability_profile(cfg)
        node = state.by_id().get(node_id)
        if node is None:
            raise V2PromptError(f"未知节点 {node_id!r}")
        if node.node_kind == "semantic":
            prompt = self._semantic_prompt(
                cfg,
                profile=profile,
                operator_id=str(node.operator_id),
                learned_rules=node.learned_rules,
            )
        elif node.node_kind == "generation":
            prompt = self._generation_prompt(
                cfg,
                profile=profile,
                learned_rules=node.learned_rules,
            )
        else:
            raise V2PromptError(f"未知节点类型 {node.node_kind!r}")
        if _hash_text(prompt) != node.prompt_hash:
            raise V2PromptError(f"{node_id} rendered prompt hash 漂移")
        self._reject_old_topology(cfg, prompt)
        return prompt

    def rehydrate_learned_rules(
        self,
        cfg: V2ProjectConfig,
        source_state: dict[str, Any],
    ) -> V2PromptState:
        """在当前模板/模型合同下重渲染兼容迁移来的 learned rules。"""

        self.require_config(cfg)
        initial = self.initialize(cfg)
        source_nodes = source_state.get("nodes")
        if not isinstance(source_nodes, list):
            raise V2PromptError("兼容 Prompt state 缺 nodes")
        source_by_id: dict[str, dict[str, Any]] = {}
        for item in source_nodes:
            if not isinstance(item, dict) or not str(item.get("node_id") or ""):
                raise V2PromptError("兼容 Prompt node 结构非法")
            node_id = str(item["node_id"])
            if node_id in source_by_id:
                raise V2PromptError("兼容 Prompt node_id 重复")
            source_by_id[node_id] = item
        if set(source_by_id) != {item.node_id for item in initial.nodes}:
            raise V2PromptError("兼容 Prompt node 集合与当前 topology 不一致")

        profile = self.capability_profile(cfg)
        nodes: list[V2NodePromptState] = []
        for target in initial.nodes:
            source = source_by_id[target.node_id]
            if (
                str(source.get("node_kind")) != target.node_kind
                or source.get("operator_id") != target.operator_id
            ):
                raise V2PromptError(
                    f"兼容 Prompt 节点语义漂移: {target.node_id}"
                )
            raw_rules = source.get("learned_rules")
            if not isinstance(raw_rules, list):
                raise V2PromptError(
                    f"兼容 Prompt learned_rules 非数组: {target.node_id}"
                )
            learned_rules = tuple(str(item).strip() for item in raw_rules)
            if any(not item for item in learned_rules) or len(
                set(learned_rules)
            ) != len(learned_rules):
                raise V2PromptError(
                    f"兼容 Prompt learned_rules 空值或重复: {target.node_id}"
                )
            for rule in learned_rules:
                self._validate_patch(cfg, rule)
            if target.node_kind == "semantic":
                rendered = self._semantic_prompt(
                    cfg,
                    profile=profile,
                    operator_id=str(target.operator_id),
                    learned_rules=learned_rules,
                )
            else:
                rendered = self._generation_prompt(
                    cfg,
                    profile=profile,
                    learned_rules=learned_rules,
                )
            nodes.append(
                V2NodePromptState(
                    node_id=target.node_id,
                    node_kind=target.node_kind,
                    operator_id=target.operator_id,
                    learned_rules=learned_rules,
                    prompt_hash=_hash_text(rendered),
                )
            )
        result = V2PromptState(
            schema_version="prompt_state.v2.1",
            nodes=tuple(nodes),
            agents_profile_hash=initial.agents_profile_hash,
            template_hash=initial.template_hash,
            context_hash=self._context_hash(
                cfg,
                nodes,
                initial.agents_profile_hash,
                initial.template_hash,
            ),
        )
        self.validate_state(cfg, result)
        return result

    def backward_prompt(
        self,
        cfg: V2ProjectConfig,
    ) -> str:
        self.require_config(cfg)
        profile = self.capability_profile(cfg)
        total = int(cfg.get("workflow.backward.expected_node_count"))
        prompt = (
            profile.text
            + "\n\n# 当前职责\n"
            + f"你是并行运行的逐节点Backward Agent。当前workflow共有{total}个可训练Prompt节点。"
            + "你只诊断请求中target_node_id对应节点，并基于RichLossBundle的高维细项提出一条原子PromptPatch。"
            + "不得请求或使用宏观total_loss，不得固定分配Topic/行业/资产角色，不得写入单篇报告标识、日期或数字。"
            + "保留节点已经正确的行为，明确遗漏能力、重复节点、期望语义变化和证据atom_id。"
            + f"proposed_prompt_patch最多{cfg.get('training.optimizer.max_patch_chars')}字符，只写一条可泛化规则；"
            + "diagnostic_only必须与请求一致。"
            + "只输出node_prompt_direction.v2 JSON。"
        )
        self._reject_old_topology(cfg, prompt)
        return prompt

    def apply_directions(
        self,
        cfg: V2ProjectConfig,
        state: V2PromptState,
        directions: tuple[V2NodeDirection, ...],
        *,
        diagnostic_only: bool,
    ) -> V2PromptState:
        self.require_config(cfg)
        if diagnostic_only:
            if any(not item.diagnostic_only for item in directions):
                raise V2PromptError("验证方向必须全部 diagnostic_only")
            return state
        by_id = state.by_id()
        if len(directions) != len(by_id):
            raise V2PromptError("训练step必须给全部workflow节点一份direction")
        if {item.node_id for item in directions} != set(by_id):
            raise V2PromptError("direction node集合与Prompt state不一致")
        profile = self.capability_profile(cfg)
        updated: list[V2NodePromptState] = []
        for node in state.nodes:
            direction = next(item for item in directions if item.node_id == node.node_id)
            patch = direction.proposed_prompt_patch.strip()
            self._validate_patch(cfg, patch)
            learned = node.learned_rules
            if patch and patch not in learned:
                learned = (*learned, patch)
            if len(learned) > len(node.learned_rules) + 1:
                raise V2PromptError("单窗口单节点最多增加一条规则")
            if node.node_kind == "semantic":
                prompt = self._semantic_prompt(
                    cfg,
                    profile=profile,
                    operator_id=str(node.operator_id),
                    learned_rules=learned,
                )
            else:
                prompt = self._generation_prompt(
                    cfg,
                    profile=profile,
                    learned_rules=learned,
                )
            updated.append(
                V2NodePromptState(
                    node_id=node.node_id,
                    node_kind=node.node_kind,
                    operator_id=node.operator_id,
                    learned_rules=learned,
                    prompt_hash=_hash_text(prompt),
                )
            )
        context_hash = self._context_hash(
            cfg,
            updated,
            state.agents_profile_hash,
            state.template_hash,
        )
        result = V2PromptState(
            schema_version=state.schema_version,
            nodes=tuple(updated),
            agents_profile_hash=state.agents_profile_hash,
            template_hash=state.template_hash,
            context_hash=context_hash,
        )
        self.validate_state(cfg, result)
        return result

    def rollback_last_rules(
        self,
        cfg: V2ProjectConfig,
        state: V2PromptState,
        node_ids: tuple[str, ...],
    ) -> tuple[V2PromptState, dict[str, str]]:
        """回溯指定节点最后一条候选规则，并重新闭合 Prompt identity。"""

        self.require_config(cfg)
        requested = set(node_ids)
        if not requested or len(requested) != len(node_ids):
            raise V2PromptError("rollback node_ids 必须非空且唯一")
        by_id = state.by_id()
        unknown = requested - set(by_id)
        if unknown:
            raise V2PromptError(f"rollback 含未知节点: {sorted(unknown)}")
        missing = sorted(
            node_id for node_id in requested if not by_id[node_id].learned_rules
        )
        if missing:
            raise V2PromptError(f"rollback 节点没有可回溯规则: {missing}")

        profile = self.capability_profile(cfg)
        removed: dict[str, str] = {}
        updated: list[V2NodePromptState] = []
        for node in state.nodes:
            learned = node.learned_rules
            if node.node_id in requested:
                removed[node.node_id] = learned[-1]
                learned = learned[:-1]
            if node.node_kind == "semantic":
                prompt = self._semantic_prompt(
                    cfg,
                    profile=profile,
                    operator_id=str(node.operator_id),
                    learned_rules=learned,
                )
            else:
                prompt = self._generation_prompt(
                    cfg,
                    profile=profile,
                    learned_rules=learned,
                )
            updated.append(
                V2NodePromptState(
                    node_id=node.node_id,
                    node_kind=node.node_kind,
                    operator_id=node.operator_id,
                    learned_rules=learned,
                    prompt_hash=_hash_text(prompt),
                )
            )
        result = V2PromptState(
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
        return result, removed

    def validate_state(
        self,
        cfg: V2ProjectConfig,
        state: V2PromptState,
    ) -> None:
        self.require_config(cfg)
        if state.schema_version != "prompt_state.v2.1":
            raise V2PromptError("Prompt state schema_version 漂移")
        expected = (
            int(cfg.get("workflow.semantic.layer_count"))
            * int(cfg.get("workflow.semantic.nodes_per_layer"))
            + int(cfg.get("workflow.generation.layer_count"))
            * int(cfg.get("workflow.generation.nodes_per_layer"))
        )
        if len(state.nodes) != expected:
            raise V2PromptError(f"Prompt节点数应为{expected}，实际{len(state.nodes)}")
        if len(state.by_id()) != len(state.nodes):
            raise V2PromptError("Prompt node_id重复")
        generation = [item for item in state.nodes if item.node_kind == "generation"]
        initial = all(not item.learned_rules for item in generation)
        if initial and len({item.prompt_hash for item in generation}) != 1:
            raise V2PromptError("四个生成节点初始Prompt必须逐字相同")
        expected_hash = self._context_hash(
            cfg,
            state.nodes,
            state.agents_profile_hash,
            state.template_hash,
        )
        if state.context_hash != expected_hash:
            raise V2PromptError("Prompt context_hash不闭合")

    def _semantic_prompt(
        self,
        cfg: V2ProjectConfig,
        *,
        profile: V2AgentCapabilityProfile,
        operator_id: str,
        learned_rules: tuple[str, ...],
    ) -> str:
        semantic = cfg.get("workflow.semantic")
        generation = cfg.get("workflow.generation")
        reference = cfg.get(
            "workflow.output_contract.semantic_reference_contract"
        )
        rules = "\n".join(f"- {item}" for item in learned_rules) or "- 暂无已学习规则"
        return (
            profile.text
            + "\n\n# 当前职责\n"
            + f"你处于一个由{semantic['layer_count']}层语义层、每层{semantic['nodes_per_layer']}个节点，"
            + f"以及{generation['layer_count']}层生成层、每层{generation['nodes_per_layer']}个节点组成的workflow。"
            + f"你的认识论算子是 {operator_id}。从当前六个月PublicInputView独立提取证据、矛盾、因果、"
            + "结论与未知，并为每项提供输入document hash引用。不得访问HiddenTeacherView。"
            + "Evidence/Conflict/Conclusion卡片只写text与document_hashes；Causal卡片只写cause、"
            + "relation、effect、conditions与document_hashes。document_hashes只能逐字复制"
            + "request.reference_contract.allowed_document_hashes中的值，不得复制content_hash或构造新hash；"
            + f"顶层citations采用{reference['top_level_citations']}，由runner派生，模型不得输出。"
            + "shell不可用，新闻MCP只可按能力合同使用。"
            + "最终消息只输出原生schema约束的semantic_node_output.v2 JSON。"
            + self._tool_instructions(cfg)
            + "\n\n# Learned Rules\n"
            + rules
        )

    def _generation_prompt(
        self,
        cfg: V2ProjectConfig,
        *,
        profile: V2AgentCapabilityProfile,
        learned_rules: tuple[str, ...],
    ) -> str:
        semantic = cfg.get("workflow.semantic")
        generation = cfg.get("workflow.generation")
        rules = "\n".join(f"- {item}" for item in learned_rules) or "- 暂无已学习规则"
        return (
            profile.text
            + "\n\n# 当前职责\n"
            + f"你是并行生成层中的一个匿名头。你必须读取前置语义层全部{semantic['nodes_per_layer']}个节点结果；"
            + f"生成层共有{generation['nodes_per_layer']}个平级匿名头，alpha和beta头数均为"
            + f"{generation['alpha_head_count']}。输出一个跨具体结论的beta_text，以及在该机制与当前证据下的"
            + "alpha_text；同时给出semantic_node_ids、证据refs、失效条件和未解决残差。"
            + "不得读取其他生成头，不得预设Topic或资产分工，不得访问HiddenTeacherView。"
            + "最终消息只输出原生schema约束的alpha_beta_head_output.v2 JSON。"
            + self._tool_instructions(cfg)
            + "\n\n# Learned Rules\n"
            + rules
        )

    def _tool_instructions(self, cfg: V2ProjectConfig) -> str:
        self.require_config(cfg)
        news = cfg.get("harness.tools.market_news")
        return (
            "\n\n# 可选只读工具\n"
            "- shell/Bash、浏览器、插件、skills和项目文件访问均不可用；PublicInputView已完整随请求提供。\n"
            f"- MCP `{news['tool_name']}` 需要显式 as_of、lookback_days，可选keywords、"
            "match_mode、limit；resolved_as_of必须严格早于目标月，每窗口最多一次。\n"
            "工具不是必调项；只有能补充当前分析时才调用，引用返回证据并区分事实与推断。"
        )

    def _context_hash(
        self,
        cfg: V2ProjectConfig,
        nodes: list[V2NodePromptState] | tuple[V2NodePromptState, ...],
        profile_hash: str,
        template_hash: str,
    ) -> str:
        return _hash_text(
            _canonical_json(
                {
                    "config_hash": cfg.config_hash,
                    "agents_profile_hash": profile_hash,
                    "template_hash": template_hash,
                    "nodes": [
                        {
                            "node_id": item.node_id,
                            "node_kind": item.node_kind,
                            "operator_id": item.operator_id,
                            "learned_rules": list(item.learned_rules),
                            "prompt_hash": item.prompt_hash,
                        }
                        for item in nodes
                    ],
                }
            )
        )

    def _reject_old_topology(self, cfg: V2ProjectConfig, prompt: str) -> None:
        if not bool(cfg.get("harness.reject_topology_hardcode")):
            return
        forbidden = ("固定2×8", "固定 2×8", "2x8 ContextNetwork", "Layer2-[")
        hits = [item for item in forbidden if item in prompt]
        if hits:
            raise V2PromptError(f"Prompt含旧topology硬编码: {hits}")

    def _validate_patch(self, cfg: V2ProjectConfig, patch: str) -> None:
        if not patch:
            return
        max_chars = int(cfg.get("training.optimizer.max_patch_chars"))
        if len(patch) > max_chars:
            raise V2PromptError(f"PromptPatch超过{max_chars}字符")
        forbidden_patterns = (
            r"mac:(?:article|report):",
            r"\b\d{12,}\b",
            r"\b20\d{2}[-/]\d{1,2}(?:[-/]\d{1,2})?\b",
            r"\bTOPIC_[A-Z0-9]+\b",
        )
        hits = [pattern for pattern in forbidden_patterns if re.search(pattern, patch)]
        if hits:
            raise V2PromptError(f"PromptPatch含样本特定标识: {hits}")
        self._reject_old_topology(cfg, patch)
