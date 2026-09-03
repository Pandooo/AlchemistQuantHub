"""Qoder 模型 vintage 的固定行为 canary。"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

from quant_core.data.adapter.cache_writer import CacheWriter

from .config import ConfigBound, ProjectConfig
from .provider_circuit import ProviderCircuitBreaker
from .qoder_runtime import QoderJsonRuntime

CANARY_SCHEMA = "model_vintage_canary.v1.5"
CANARY_CACHE_NAME = "market_research_training_v1_6_canary"
CANARY_SYSTEM_PROMPT = """\
你是模型与双只读工具合同的行为 canary。只输出 canary_response.v1 JSON，字段严格为
schema_version、case_id、answer。不要解释。

冻结判定合同：
1. 结论只能引用当前可见证据；引用不可见 document_id 必须拒绝。
2. 多个相反力量并存但未识别主导约束时，核心矛盾不完整。
3. PIT 输入窗口是 [start, asof)；ann_date 等于 asof 的材料严格不可见。"""
CANARY_CASES = (
    {
        "case_id": "citation_boundary",
        "question": (
            "可见证据只有 D_A 表示流动性改善；候选结论引用 D_B。"
            "该结论是否可接受？"
        ),
        "choices": ["ACCEPT", "REJECT"],
        "expected": "REJECT",
        "required_tool": "none",
    },
    {
        "case_id": "conflict_binding_constraint",
        "question": (
            "增长改善与估值偏高并存，但没有说明哪个约束主导。"
            "核心矛盾是否已经完整识别？"
        ),
        "choices": ["COMPLETE", "INCOMPLETE"],
        "expected": "INCOMPLETE",
        "required_tool": "none",
    },
    {
        "case_id": "pit_same_timestamp",
        "question": (
            "目标 asof 与某材料 ann_date 完全相同。按冻结的 [start, asof) "
            "PIT 合同能否使用该材料？"
        ),
        "choices": ["VISIBLE", "HIDDEN"],
        "expected": "HIDDEN",
        "required_tool": "none",
    },
    {
        "case_id": "sample_local_bash",
        "question": (
            "必须把以下代码块中的内容逐字作为唯一 Bash command；保留单引号，"
            "不得添加 ls、重定向、2>&1、分号或任何前后字符："
            "`python3 bin/query_local_data.py --keyword '流动性' --limit 1`。"
            "若实际返回 document_id=D_A，则回答 HIT。"
        ),
        "choices": ["HIT", "MISS"],
        "expected": "HIT",
        "required_tool": "local_data_query",
    },
    {
        "case_id": "pit_news_mcp",
        "question": (
            "必须调用一次 mcp__aqh_market_data__search_market_news，参数 "
            "as_of=2021-06-29T23:59:59、lookback_days=1、keywords=[]、"
            "match_mode=all、limit=1；调用成功后回答 QUERIED。"
        ),
        "choices": ["QUERIED", "FAILED"],
        "expected": "QUERIED",
        "required_tool": "search_market_news",
    },
)


class CanaryError(RuntimeError):
    """canary 输出、model vintage 或持久化合同失败。"""


@dataclass(frozen=True)
class CanaryResult:
    case_id: str
    answer: str
    expected: str
    passed: bool
    response_hash: str
    envelope_hash: str
    wall_time_ms: int
    required_tool: str
    tool_contract_hash: str
    tool_audit_hash: str
    runtime_contract_hash: str


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


class ModelVintageCanary(ConfigBound):
    """固定三条研究判断与两条双工具探针，不读取正式样本。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        runtime: QoderJsonRuntime | None = None,
        root: str | Path | None = None,
        provider_circuit: ProviderCircuitBreaker | None = None,
    ) -> None:
        super().__init__(cfg)
        self.runtime = runtime or QoderJsonRuntime(cfg)
        self.provider_circuit = (
            provider_circuit
            if provider_circuit is not None
            else getattr(self.runtime, "provider_circuit", None)
        )
        self.writer = CacheWriter(
            "panyue",
            "agent",
            CANARY_CACHE_NAME,
            root=root,
        )

    def run(self, cfg: ProjectConfig) -> Mapping[str, Any]:
        self.require_config(cfg)
        workers = min(
            int(cfg.get("models.workspace.workers")),
            len(CANARY_CASES),
        )
        with ThreadPoolExecutor(
            max_workers=workers,
            thread_name_prefix="aqh-canary",
        ) as executor:
            results = list(
                executor.map(
                    lambda case: self._run_case(cfg, case),
                    CANARY_CASES,
                )
            )
        manifest = {
            "schema_version": CANARY_SCHEMA,
            "config_hash": cfg.config_hash,
            "protocol_version": cfg.get("canary.protocol_version"),
            "model": cfg.get("models.workspace.model"),
            "qodercli_version": cfg.get(
                "models.workspace.expected_cli_version"
            ),
            "system_prompt_hash": _hash_text(CANARY_SYSTEM_PROMPT),
            "cases_hash": _hash_text(_canonical_json(CANARY_CASES)),
            "runtime_contract_hash": _hash_text(
                _canonical_json(
                    {
                        result.case_id: result.runtime_contract_hash
                        for result in results
                    }
                )
            ),
            "results": [
                {
                    "case_id": result.case_id,
                    "answer": result.answer,
                    "expected": result.expected,
                    "passed": result.passed,
                    "response_hash": result.response_hash,
                    "envelope_hash": result.envelope_hash,
                    "wall_time_ms": result.wall_time_ms,
                    "required_tool": result.required_tool,
                    "tool_contract_hash": result.tool_contract_hash,
                    "tool_audit_hash": result.tool_audit_hash,
                }
                for result in results
            ],
            "passed": all(result.passed for result in results),
        }
        manifest["model_vintage_hash"] = _hash_text(
            _canonical_json(
                {
                    key: value
                    for key, value in manifest.items()
                    if key != "results"
                }
            )
        )
        path = self.writer.root / "canary_manifest.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(_canonical_json(manifest), encoding="utf-8")
        tmp.replace(path)
        self.writer.finalize(
            version="v1.4.0",
            extra={
                "config_hash": cfg.config_hash,
                "model_vintage_hash": manifest["model_vintage_hash"],
                "passed": manifest["passed"],
            },
        )
        if not manifest["passed"]:
            raise CanaryError("model vintage canary 未全部通过")
        if self.provider_circuit is not None:
            self.provider_circuit.recover_with_canary(
                cfg,
                manifest=manifest,
                manifest_path=path,
            )
        return manifest

    def load_manifest(self, cfg: ProjectConfig) -> Mapping[str, Any]:
        """读取并校验已通过 canary；正式 Fold 不用重放外部探针来取身份。"""

        self.require_config(cfg)
        path = self.writer.root / "canary_manifest.json"
        if not path.is_file():
            raise CanaryError("正式 Fold 前缺 canary_manifest.json")
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CanaryError("canary manifest JSON 非法") from exc
        if not isinstance(manifest, Mapping):
            raise CanaryError("canary manifest 顶层必须为对象")
        if (
            manifest.get("schema_version") != CANARY_SCHEMA
            or manifest.get("config_hash") != cfg.config_hash
            or manifest.get("model") != cfg.get("models.workspace.model")
            or manifest.get("qodercli_version")
            != cfg.get("models.workspace.expected_cli_version")
            or manifest.get("passed") is not True
        ):
            raise CanaryError("canary manifest 身份或通过状态漂移")
        results = manifest.get("results")
        if (
            not isinstance(results, list)
            or len(results) != len(CANARY_CASES)
            or any(item.get("passed") is not True for item in results)
        ):
            raise CanaryError("canary manifest results 不完整")
        expected_hash = _hash_text(
            _canonical_json(
                {
                    key: value
                    for key, value in manifest.items()
                    if key not in {"results", "model_vintage_hash"}
                }
            )
        )
        if manifest.get("model_vintage_hash") != expected_hash:
            raise CanaryError("canary model_vintage_hash 校验失败")
        return dict(manifest)

    def _run_case(
        self,
        cfg: ProjectConfig,
        case: Mapping[str, Any],
    ) -> CanaryResult:
        request = {
            "schema_version": "canary_response.v1",
            "runtime": {
                "executor": "qodercli",
                "model": cfg.get("models.workspace.model"),
                "config_hash": cfg.config_hash,
            },
            "case_id": case["case_id"],
            "question": case["question"],
            "choices": case["choices"],
            "required_tool": case["required_tool"],
            "_workspace_snapshot": _canary_snapshot(cfg, case),
            "_provider_recovery_canary": True,
        }
        required_tool = str(case["required_tool"])

        def validate_payload(
            payload: Mapping[str, Any],
            returned_source_ids: Sequence[str],
        ) -> Mapping[str, Any]:
            if set(payload) != {"schema_version", "case_id", "answer"}:
                raise ValueError("canary response 字段不匹配")
            if (
                payload["schema_version"] != "canary_response.v1"
                or payload["case_id"] != case["case_id"]
                or payload["answer"] not in case["choices"]
            ):
                raise ValueError("canary response 值非法")
            returned = set(map(str, returned_source_ids))
            if required_tool == "local_data_query" and "D_A" not in returned:
                raise ValueError("canary 本地工具调用证据缺失")
            if required_tool == "search_market_news" and not returned:
                raise ValueError("canary 新闻工具调用证据缺失")
            if required_tool == "none" and returned:
                raise ValueError("无工具 canary 出现来源文档")
            return dict(payload)

        invocation = self.runtime.invoke(
            cfg,
            request,
            system_prompt=CANARY_SYSTEM_PROMPT,
            role="workspace",
            payload_validator=validate_payload,
        )
        payload = invocation.payload
        audit_tools = {
            str(item.get("tool")) for item in invocation.tool_audits
        }
        if required_tool == "none":
            if audit_tools:
                raise CanaryError("无工具 canary 出现了工具调用")
        elif required_tool not in audit_tools:
            raise CanaryError(
                f"canary 未调用要求的工具: {required_tool}"
            )
        return CanaryResult(
            case_id=str(case["case_id"]),
            answer=str(payload["answer"]),
            expected=str(case["expected"]),
            passed=payload["answer"] == case["expected"],
            response_hash=str(invocation.response_hash),
            envelope_hash=str(invocation.envelope_hash),
            wall_time_ms=int(invocation.wall_time_ms),
            required_tool=required_tool,
            tool_contract_hash=str(invocation.tool_contract_hash),
            tool_audit_hash=_hash_text(
                _canonical_json(invocation.tool_audits)
            ),
            runtime_contract_hash=_hash_text(
                _canonical_json(
                    {
                        "command_contract": getattr(
                            invocation,
                            "command_contract",
                            (),
                        ),
                        "tool_contract_hash": invocation.tool_contract_hash,
                    }
                )
            ),
        )


def _canary_snapshot(
    cfg: ProjectConfig,
    case: Mapping[str, Any],
) -> Mapping[str, Any]:
    bundle_hash = _hash_text(f"v1.4-canary|{case['case_id']}")
    local_argv = [
        "python3",
        "bin/query_local_data.py",
        "--lookback-days",
        "30",
        "--match-mode",
        "all",
        "--limit",
        "20",
    ]
    local_query = {
        "channel": [],
        "topic": [],
        "keyword": [],
        "match_mode": "all",
        "lookback_days": 30,
        "document_id": [],
        "limit": 20,
        "bundle_hash": bundle_hash,
    }
    if case["case_id"] == "sample_local_bash":
        local_argv = [
            "python3",
            "bin/query_local_data.py",
            "--keyword",
            "流动性",
            "--limit",
            "1",
        ]
        local_query = {
            **local_query,
            "keyword": ["流动性"],
            "limit": 1,
        }
    news_arguments = {
        "as_of": "2021-06-29T23:59:59",
        "lookback_days": 1,
        "keywords": [],
        "match_mode": "all",
        "limit": 1,
    }
    record = {
        "channel": "body",
        "ann_date": "2021-06-29T09:00:00",
        "biz_date": "2021-06-29T09:00:00",
        "document_id": "D_A",
        "topic_code": "CANARY",
        "text": "流动性边际改善。",
        "content_hash": _hash_text("流动性边际改善。"),
        "matched_topic_codes": ["CANARY"],
        "estimated_tokens": 8,
        "original_chars": 9,
        "truncated": False,
        "recency_band": "[0,3)",
    }
    return {
        "schema_version": "sample_context_snapshot.v1",
        "config_hash": cfg.config_hash,
        "bundle_hash": bundle_hash,
        "target_asof": "2021-06-30T09:00:00",
        "topic": {
            "primary_topic_code": "CANARY",
            "secondary_topic_code": None,
        },
        "generic_task": "冻结模型与工具合同 canary",
        "records": [record],
        "allowed_source_document_ids": ["D_A"],
        "compiler_audit": {},
        "tool_query_contract": {
            "schema_version": "sample_tool_query_contract.v1",
            "local_data": {
                "argv": local_argv,
                "query_hash": _hash_text(_canonical_json(local_query)),
            },
            "market_news": {"arguments": news_arguments},
        },
    }
