"""v4 训练跟踪可视化：把 forward / loss / backward 的输入输出汇成单页 HTML。

数据全部来自已落盘的运行产物，不调用模型也不改任何状态：

* ``<scope>/node_runtime/workspaces/**/attempt-*/`` —— 每次物理 activation 的
  ``input/request.json``（节点看到的全部授权输入）与执行器 envelope（节点产出的
  原始文本），以及 ``audit/activation_audit.json`` 的身份、用量与工具覆盖；
* ``<scope>/calls/**.json`` —— 成功 activation 的结构化 payload（schema 校验后的输出）；
* ``<scope>/training/`` —— epoch / 年度控制面与 accepted checkpoint；
* ``preflight/preflight_status.json`` —— 门控与血缘状态。

产出是一个自包含 HTML：左侧按 窗口 → 阶段 → 节点 浏览，右侧展示该节点这一次的
语义输入与语义输出，顶部是训练进度与调用成本。
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from quant_core.runtime import resolve_cache_dir

from .config import V4ProjectConfig, load_v4_config
from .lineage import V4ConfigLineage


def _plain(value: Any) -> Any:
    """把冻结 config 的 mappingproxy/tuple 还原成可 JSON 序列化的结构。"""

    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


STAGE_ORDER = ("forward", "loss", "backward")
LAYER_ORDER = ("workflow", "beta", "alpha", "evaluator", "optimizer")
DEFAULT_MAX_ACTIVATIONS = 400
DEFAULT_TEXT_CHARS = 20000


class V4MonitorError(RuntimeError):
    """监控页所需产物缺失或结构非法。"""


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _clip(value: Any, limit: int) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n…（已截断，共 {len(text)} 字符）"


def parse_call_id(call_id: str) -> dict[str, str]:
    """把 ``<window_id>:<stage 段>`` 还原成窗口、阶段、层与节点。"""

    parts = [part for part in str(call_id).split(":") if part]
    stage = "other"
    pass_kind = ""
    layer = ""
    node = ""
    window_parts: list[str] = []
    index = 0
    while index < len(parts):
        token = parts[index]
        if token in {"student", "target"}:
            stage, pass_kind = "forward", token
            layer = parts[index + 1] if index + 1 < len(parts) else ""
            node = ":".join(parts[index + 2 :])
            break
        if token == "loss":
            stage, layer = "loss", "evaluator"
            node = ":".join(parts[index + 1 :])
            break
        if token == "optimizer":
            stage, layer = "backward", "optimizer"
            node = ":".join(parts[index + 1 :])
            break
        window_parts.append(token)
        index += 1
    return {
        "window_id": ":".join(window_parts) or "(unbound)",
        "stage": stage,
        "pass_kind": pass_kind,
        "layer": layer or "other",
        "node": node or "(node)",
    }


class V4TrainingMonitor:
    """只读扫描 run 产物，生成自包含训练跟踪页面。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        run_root: Path | None = None,
        max_activations: int = DEFAULT_MAX_ACTIVATIONS,
        text_chars: int = DEFAULT_TEXT_CHARS,
    ) -> None:
        namespace = str(cfg.get(cfg, "project.cache_namespace"))
        cache_root = resolve_cache_dir("panyue", "agent", namespace)
        self._cfg = cfg
        self._run_root = Path(run_root) if run_root is not None else cache_root / "runs" / cfg.config_hash
        self._lineage = V4ConfigLineage(cfg, cache_root=cache_root)
        self._max_activations = int(max_activations)
        self._text_chars = int(text_chars)

    # ------------------------------------------------------------------
    # 采集
    # ------------------------------------------------------------------
    def collect(self) -> dict[str, Any]:
        cfg = self._cfg
        activations = self._activations()
        payloads = self._payloads()
        for item in activations:
            payload = payloads.get(item["request_hash"])
            item["output_payload"] = _clip(payload, self._text_chars) if payload is not None else ""
        windows = self._windows(activations)
        return {
            "schema_version": "v4_training_monitor.v1",
            "config_hash": cfg.config_hash,
            "run_root": str(self._run_root),
            "generated_from": "filesystem_artifacts_only",
            "identity": self._identity(),
            "preflight": self._preflight(),
            "training": self._training(),
            "windows": windows,
            "activations": activations,
            "cost": self._cost(activations),
        }

    def _scope_of(self, path: Path) -> str:
        try:
            return path.relative_to(self._run_root).parts[0]
        except ValueError:
            return "unknown"

    def _identity(self) -> dict[str, Any]:
        cfg = self._cfg
        try:
            binding = self._lineage.resolve(cfg, "topic")
            lineage = {
                "topic_scope_hash": binding.scope_hash,
                "topic_source_config_hash": binding.source_config_hash,
                "topic_inherited": binding.inherited,
            }
        except Exception as exc:  # 血缘缺失不应阻塞只读监控
            lineage = {"error": f"{type(exc).__name__}: {exc}"}
        roles = (*LAYER_ORDER, "target_pass", "node_runtime")
        models = {role: _plain(cfg.get(cfg, f"models.{role}")) for role in roles}
        return {
            "spec_version": str(cfg.get(cfg, "project.spec_version")),
            "executor": str(cfg.get(cfg, "models.node_runtime.executor")),
            "model": str(cfg.get(cfg, "models.node_runtime.model")),
            "sandbox_mode": str(cfg.get(cfg, "models.node_runtime.sandbox_mode")),
            "projection_policy": str(cfg.get(cfg, "data.matrix_contract.projection_policy")),
            "windows": _plain(cfg.get(cfg, "data.windows")),
            "training_policy": _plain(cfg.get(cfg, "training")),
            "models": models,
            "lineage": lineage,
        }

    def _preflight(self) -> dict[str, Any]:
        value = _read_json(self._run_root / "preflight" / "preflight_status.json")
        if not isinstance(value, Mapping):
            return {"status": "MISSING"}
        return {
            "status": str(value.get("status")),
            "data_coverage": (value.get("data_coverage") or {}).get("status"),
            "output_matrix": (value.get("output_matrix") or {}).get("status"),
            "topic_registry": (value.get("topic_registry") or {}).get("status"),
            "training_policy": (value.get("training_policy") or {}).get("status"),
            "window_counts": (value.get("architecture") or {}).get("window_counts"),
            "config_lineage": value.get("config_lineage"),
        }

    def _training(self) -> dict[str, Any]:
        epochs: list[dict[str, Any]] = []
        annual: list[dict[str, Any]] = []
        for path in sorted(self._run_root.rglob("epochs/*.json")):
            value = _read_json(path)
            if not isinstance(value, Mapping):
                continue
            payload = value.get("result") if isinstance(value.get("result"), Mapping) else value
            epochs.append(
                {
                    "scope": self._scope_of(path),
                    "epoch_id": str(payload.get("epoch_id") or path.stem),
                    "model_year": payload.get("model_year"),
                    "status": payload.get("status"),
                    "historical_test_loss": payload.get("historical_test_loss"),
                    "test_losses": payload.get("test_losses") or {},
                    "checkpoint_hash": payload.get("checkpoint_hash"),
                }
            )
        for path in sorted(self._run_root.rglob("annual/*.json")):
            value = _read_json(path)
            if not isinstance(value, Mapping):
                continue
            state = value.get("state") if isinstance(value.get("state"), Mapping) else value
            annual.append(
                {
                    "scope": self._scope_of(path),
                    "file": path.name,
                    "model_year": value.get("model_year"),
                    "status": state.get("status"),
                    "next_epoch": state.get("next_epoch"),
                    "patience": state.get("patience"),
                    "best_loss": state.get("best_loss"),
                    "stop_reason": state.get("stop_reason"),
                    "epoch_records": state.get("epoch_records") or [],
                }
            )
        canary = _read_json(self._run_root / "real_canary" / "latest.json")
        return {
            "epochs": epochs,
            "annual": annual,
            "real_canary": (canary.get("result") if isinstance(canary, Mapping) else None),
        }

    def _payloads(self) -> dict[str, Any]:
        payloads: dict[str, Any] = {}
        for path in self._run_root.rglob("calls/*/*.json"):
            record = _read_json(path)
            if not isinstance(record, Mapping):
                continue
            invocation = record.get("invocation")
            if isinstance(invocation, Mapping):
                payloads[str(invocation.get("request_hash"))] = invocation.get("payload")
        return payloads

    def _activations(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for audit_path in self._run_root.rglob("workspaces/*/*/attempt-*/audit/activation_audit.json"):
            audit = _read_json(audit_path)
            if not isinstance(audit, Mapping):
                continue
            identity = audit.get("identity")
            if not isinstance(identity, Mapping):
                continue
            attempt_root = audit_path.parent.parent
            parsed = parse_call_id(str(identity.get("call_id") or ""))
            envelope = _read_json(attempt_root / "audit" / "qoder_envelope.json")
            raw_text = envelope.get("result") if isinstance(envelope, Mapping) else None
            items.append(
                {
                    "scope": self._scope_of(audit_path),
                    "call_id": str(identity.get("call_id") or ""),
                    "node_id": str(identity.get("node_id") or ""),
                    "model_role": str(identity.get("model_role") or ""),
                    "model": str(identity.get("model") or ""),
                    "tools": list(identity.get("tools") or []),
                    "bundle_hash": identity.get("bundle_hash"),
                    "request_hash": str(identity.get("request_hash") or ""),
                    "status": str(audit.get("status") or ""),
                    "error": str(audit.get("error") or ""),
                    "attempt": int(audit.get("attempt_number") or 1),
                    "wall_time_ms": int(audit.get("wall_time_ms") or 0),
                    "physical_turns": int(audit.get("physical_model_turns") or 0),
                    "input_tokens": int(audit.get("input_tokens") or 0),
                    "output_tokens": int(audit.get("output_tokens") or 0),
                    "tool_calls": int(audit.get("tool_call_count") or 0),
                    "tool_coverage": audit.get("tool_coverage") or {},
                    "sandbox_active": bool(audit.get("sandbox_active")),
                    "input_request": _read_json(attempt_root / "input" / "request.json"),
                    "raw_output_text": raw_text,
                    **parsed,
                }
            )
        items.sort(
            key=lambda item: (
                item["window_id"],
                STAGE_ORDER.index(item["stage"]) if item["stage"] in STAGE_ORDER else 9,
                item["layer"],
                item["node"],
                item["attempt"],
            )
        )
        if len(items) > self._max_activations:
            items = items[-self._max_activations :]
        for item in items:
            item["input_request"] = (
                _clip(item["input_request"], self._text_chars) if item["input_request"] is not None else ""
            )
            item["raw_output_text"] = (
                _clip(item["raw_output_text"], self._text_chars) if item["raw_output_text"] else ""
            )
            item["output_payload"] = (
                _clip(item["output_payload"], self._text_chars) if item.get("output_payload") is not None else ""
            )
        return items

    @staticmethod
    def _windows(activations: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        grouped: dict[str, dict[str, Any]] = {}
        for item in activations:
            window = grouped.setdefault(
                str(item["window_id"]),
                {"window_id": str(item["window_id"]), "stages": {}, "activation_count": 0, "failed": 0},
            )
            window["activation_count"] += 1
            window["failed"] += int(item["status"] != "success")
            stage = window["stages"].setdefault(str(item["stage"]), {})
            layer = stage.setdefault(str(item["layer"]), [])
            layer.append(str(item["call_id"]))
        return [grouped[key] for key in sorted(grouped)]

    @staticmethod
    def _cost(activations: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        by_role: dict[str, dict[str, int]] = {}
        totals = {
            "activations": 0,
            "physical_turns": 0,
            "tool_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "retries": 0,
            "failures": 0,
        }
        for item in activations:
            role = str(item["model_role"]) or "unknown"
            bucket = by_role.setdefault(
                role,
                {
                    "activations": 0,
                    "physical_turns": 0,
                    "tool_calls": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "wall_time_ms": 0,
                },
            )
            bucket["activations"] += 1
            bucket["physical_turns"] += int(item["physical_turns"])
            bucket["tool_calls"] += int(item["tool_calls"])
            bucket["input_tokens"] += int(item["input_tokens"])
            bucket["output_tokens"] += int(item["output_tokens"])
            bucket["wall_time_ms"] += int(item["wall_time_ms"])
            totals["activations"] += 1
            totals["physical_turns"] += int(item["physical_turns"])
            totals["tool_calls"] += int(item["tool_calls"])
            totals["input_tokens"] += int(item["input_tokens"])
            totals["output_tokens"] += int(item["output_tokens"])
            totals["retries"] += max(0, int(item["attempt"]) - 1)
            totals["failures"] += int(item["status"] != "success")
        return {"totals": totals, "by_role": by_role}

    # ------------------------------------------------------------------
    # 渲染
    # ------------------------------------------------------------------
    def render(self, data: Mapping[str, Any]) -> str:
        payload = json.dumps(data, ensure_ascii=False)
        title = f"AQH v4 训练跟踪 · {str(data['config_hash'])[:12]}"
        return _TEMPLATE.replace("__TITLE__", html.escape(title)).replace("__DATA__", payload.replace("</", "<\\/"))

    def write(self, output: Path) -> Path:
        data = self.collect()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(self.render(data), encoding="utf-8")
        return output


_TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<style>
:root{--ink:#18211d;--muted:#66736b;--paper:#f3f1e9;--card:#fffefa;--line:#d9d4c6;--green:#1d6b52;--green2:#dcefe7;--blue:#255b87;--blue2:#e0ecf5;--red:#9f3b32;--red2:#f7e4df;--amber:#9b651c;--amber2:#faedd2;--gray2:#eceeeb;--shadow:0 12px 30px rgba(41,46,42,.08)}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB",sans-serif;font-size:14px;line-height:1.6}
button,select,input{font:inherit}button{cursor:pointer}
code,pre,.mono{font-family:"SFMono-Regular",Consolas,"Liberation Mono",monospace}
.top{position:sticky;top:0;z-index:30;background:rgba(243,241,233,.96);backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}
.head{padding:16px 24px 10px;display:flex;gap:20px;align-items:flex-start;justify-content:space-between}
.eyebrow{font-size:11px;letter-spacing:.14em;color:var(--green);font-weight:800;text-transform:uppercase}
.head h1{font-family:Georgia,"Noto Serif SC",serif;font-size:23px;line-height:1.2;margin:3px 0 5px}
.sub{color:var(--muted);font-size:12px}
.identity{max-width:46%;text-align:right;font-size:11px;color:var(--muted);word-break:break-all}
.tabs{display:flex;gap:4px;padding:0 20px 10px;overflow:auto}
.tab{border:0;background:transparent;color:var(--muted);padding:8px 12px;border-radius:8px;white-space:nowrap}
.tab.active{background:var(--ink);color:#fff}
.app{max-width:1640px;margin:0 auto;padding:20px 24px 80px}
.grid{display:grid;gap:14px}
.metrics{grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin:14px 0}
.metric{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:13px;box-shadow:var(--shadow)}
.metric .v{font-size:22px;font-weight:760;line-height:1.15}
.metric .k{font-size:11px;color:var(--muted);margin-top:5px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;box-shadow:var(--shadow);margin-bottom:14px}
.card h2{font-family:Georgia,"Noto Serif SC",serif;font-size:19px;margin:0 0 10px}
.card h3{font-family:Georgia,"Noto Serif SC",serif;font-size:15px;margin:0 0 8px}
.muted{color:var(--muted)}.tiny{font-size:11px}
.pill{display:inline-flex;align-items:center;gap:5px;border-radius:999px;padding:3px 9px;background:var(--gray2);color:#4e5651;font-size:11px;margin:2px}
.pill.ok{background:var(--green2);color:var(--green)}.pill.bad{background:var(--red2);color:var(--red)}
.pill.warn{background:var(--amber2);color:var(--amber)}.pill.blue{background:var(--blue2);color:var(--blue)}
table{width:100%;border-collapse:collapse;font-size:12.5px}
th,td{text-align:left;padding:7px 9px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
.split{display:grid;grid-template-columns:minmax(240px,320px) 1fr;gap:14px;align-items:start}
.tree{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px;box-shadow:var(--shadow);max-height:74vh;overflow:auto}
.tree details{margin:2px 0}.tree summary{cursor:pointer;padding:4px 6px;border-radius:6px;font-size:12.5px}
.tree summary:hover{background:var(--gray2)}
.node{display:block;width:100%;text-align:left;border:0;background:transparent;padding:4px 8px 4px 18px;border-radius:6px;font-size:12px;color:var(--ink)}
.node:hover{background:var(--blue2)}.node.active{background:var(--ink);color:#fff}
.node.fail{color:var(--red)}
.io{display:grid;grid-template-columns:1fr 1fr;gap:12px}
@media(max-width:1100px){.io{grid-template-columns:1fr}.split{grid-template-columns:1fr}}
pre.box{background:#fbfaf5;border:1px solid var(--line);border-radius:9px;padding:11px;max-height:52vh;overflow:auto;white-space:pre-wrap;word-break:break-word;font-size:12px;margin:0}
.bar{height:9px;border-radius:5px;background:var(--gray2);overflow:hidden}
.bar>span{display:block;height:100%;background:var(--green)}
.hidden{display:none}
.spark{width:100%;height:120px}
.legend{font-size:11px;color:var(--muted);margin-top:6px}
.controls{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:10px}
.controls select,.controls input{border:1px solid var(--line);border-radius:8px;padding:6px 9px;background:var(--card)}
</style>
</head>
<body>
<div class="top">
  <div class="head">
    <div>
      <div class="eyebrow">Agent Market Research Training · v4</div>
      <h1 id="title">训练跟踪</h1>
      <div class="sub" id="subtitle"></div>
    </div>
    <div class="identity" id="identity"></div>
  </div>
  <div class="tabs" id="tabs"></div>
</div>
<div class="app">
  <div id="view-overview"></div>
  <div id="view-progress" class="hidden"></div>
  <div id="view-io" class="hidden"></div>
  <div id="view-cost" class="hidden"></div>
</div>
<script id="monitor-data" type="application/json">__DATA__</script>
<script>
const DATA = JSON.parse(document.getElementById('monitor-data').textContent);
const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num = (v) => (v == null ? '—' : Number(v).toLocaleString());
const STAGE_LABEL = {forward:'Forward（学生/目标推理）', loss:'Loss（评审距离）', backward:'Backward（Bundle 更新）', other:'其他'};

function pill(text, kind){ return `<span class="pill ${kind||''}">${esc(text)}</span>`; }
function statusKind(s){ return s === 'success' ? 'ok' : (s ? 'bad' : ''); }

function renderHeader(){
  const id = DATA.identity;
  document.getElementById('title').textContent = `训练跟踪 · ${id.executor} / ${id.model}`;
  document.getElementById('subtitle').textContent =
    `SPEC v${id.spec_version} · 投影 ${id.projection_policy} · 沙箱 ${id.sandbox_mode} · 首个 train-update ${id.windows.train_update_start}`;
  const lin = id.lineage || {};
  document.getElementById('identity').innerHTML =
    `config_hash ${esc(DATA.config_hash)}<br>topic scope ${esc(lin.topic_scope_hash || '—')}` +
    `<br>topic 来源 ${esc(lin.topic_source_config_hash || '—')} ${lin.topic_inherited ? '(继承)' : '(自产)'}`;
}

function renderOverview(){
  const p = DATA.preflight, c = DATA.cost.totals, t = DATA.training;
  const wc = p.window_counts || {};
  const gates = [
    ['预检', p.status], ['数据覆盖', p.data_coverage], ['输出 Matrix', p.output_matrix],
    ['Topic Registry', p.topic_registry], ['训练策略', p.training_policy]
  ];
  const canary = t.real_canary;
  document.getElementById('view-overview').innerHTML = `
  <div class="card"><h2>门控状态</h2>
    <div>${gates.map(([k,v]) => pill(`${k}: ${v || '—'}`, String(v||'').includes('READY')||String(v||'').includes('FROZEN')?'ok':'warn')).join('')}</div>
    <div class="tiny muted" style="margin-top:8px">窗口计划：train-update ${num(wc.train_update)} · historical-test ${num(wc.historical_test)} · unseen ${num(wc.unseen)}</div>
  </div>
  <div class="grid metrics">
    ${[['物理 activation', num(c.activations)], ['模型 turn', num(c.physical_turns)], ['工具调用', num(c.tool_calls)],
       ['输入 token', num(c.input_tokens)], ['输出 token', num(c.output_tokens)], ['重试', num(c.retries)], ['失败尝试', num(c.failures)]]
      .map(([k,v]) => `<div class="metric"><div class="v">${v}</div><div class="k">${k}</div></div>`).join('')}
  </div>
  <div class="card"><h2>训练策略</h2>
    <table><tbody>
      <tr><th>max_epochs</th><td>${num(DATA.identity.training_policy.max_epochs)}</td>
          <th>patience</th><td>${num(DATA.identity.training_policy.early_stopping.patience)}</td></tr>
      <tr><th>跑满动作</th><td>${esc(DATA.identity.training_policy.early_stopping.max_epoch_action)}</td>
          <th>provider 安全上限</th><td>${num(DATA.identity.training_policy.provider_safety_budget.max_physical_turns)} turn</td></tr>
    </tbody></table>
  </div>
  ${canary ? `<div class="card"><h2>真实单窗 canary</h2>
    <div>${pill(canary.status || '—', String(canary.status||'').includes('PASSED')?'ok':'warn')}
    ${pill('window ' + (canary.window_id||'—'), 'blue')}</div>
    <pre class="box" style="max-height:24vh">${esc(JSON.stringify(canary, null, 2))}</pre></div>` : ''}
  `;
}

function renderProgress(){
  const t = DATA.training;
  const rows = [];
  t.annual.forEach(a => (a.epoch_records||[]).forEach(r => rows.push({year:a.model_year, ...r})));
  const losses = rows.map(r => r.historical_test_loss).filter(v => typeof v === 'number');
  let spark = '<div class="muted tiny">尚无 epoch 结果。</div>';
  if (losses.length) {
    const min = Math.min(...losses), max = Math.max(...losses), span = (max - min) || 1;
    const pts = losses.map((v,i) => `${(i/(Math.max(1,losses.length-1)))*100},${100 - ((v-min)/span)*100}`).join(' ');
    spark = `<svg class="spark" viewBox="0 0 100 100" preserveAspectRatio="none">
      <polyline fill="none" stroke="#1d6b52" stroke-width="1.6" points="${pts}"/></svg>
      <div class="legend">historical-test loss：最低 ${min.toFixed(4)} · 最高 ${max.toFixed(4)}</div>`;
  }
  document.getElementById('view-progress').innerHTML = `
  <div class="card"><h2>年度控制面</h2>
    ${t.annual.length ? `<table><thead><tr><th>年度</th><th>状态</th><th>下一 epoch</th><th>patience</th><th>最优 loss</th><th>停止原因</th></tr></thead>
    <tbody>${t.annual.map(a => `<tr><td>${esc(a.model_year)}</td><td>${pill(a.status||'—', String(a.status||'').includes('ACCEPTED')?'ok':'warn')}</td>
      <td>${num(a.next_epoch)}</td><td>${num(a.patience)}</td><td>${a.best_loss==null?'—':Number(a.best_loss).toFixed(6)}</td>
      <td class="tiny">${esc(a.stop_reason||'—')}</td></tr>`).join('')}</tbody></table>`
    : '<div class="muted tiny">尚未启动正式年度训练。</div>'}
  </div>
  <div class="card"><h2>epoch → historical-test loss</h2>${spark}
    ${rows.length ? `<table style="margin-top:10px"><thead><tr><th>epoch</th><th>起点</th><th>loss</th><th>此前最优</th><th>判定</th><th>patience</th></tr></thead>
    <tbody>${rows.map(r => `<tr><td>${esc(r.epoch_id||r.epoch)}</td><td class="tiny">${esc(r.start_source||'—')}</td>
      <td>${r.historical_test_loss==null?'—':Number(r.historical_test_loss).toFixed(6)}</td>
      <td>${r.previous_best_loss==null?'—':Number(r.previous_best_loss).toFixed(6)}</td>
      <td>${pill(r.verdict||'—', r.verdict==='ACCEPTED'?'ok':'warn')}</td><td>${num(r.patience_after)}</td></tr>`).join('')}</tbody></table>` : ''}
  </div>
  <div class="card"><h2>窗口执行覆盖</h2>
    ${DATA.windows.length ? `<table><thead><tr><th>窗口</th><th>activation</th><th>失败尝试</th><th>阶段</th></tr></thead>
    <tbody>${DATA.windows.map(w => `<tr><td>${esc(w.window_id)}</td><td>${num(w.activation_count)}</td>
      <td>${w.failed ? pill(w.failed,'bad') : pill('0','ok')}</td>
      <td class="tiny">${Object.keys(w.stages).map(s => esc(s)).join(' · ')}</td></tr>`).join('')}</tbody></table>`
    : '<div class="muted tiny">尚无窗口 activation。</div>'}
  </div>`;
}

let selected = null;
function renderIO(){
  const acts = DATA.activations;
  const byWindow = {};
  acts.forEach((a, i) => {
    (((byWindow[a.window_id] ||= {})[a.stage] ||= {})[a.layer] ||= []).push(i);
  });
  const tree = Object.keys(byWindow).sort().map(win => {
    const stages = byWindow[win];
    const inner = Object.keys(stages).sort().map(stage => {
      const layers = stages[stage];
      const nodes = Object.keys(layers).sort().map(layer => layers[layer].map(i => {
        const a = acts[i];
        const cls = a.status === 'success' ? '' : ' fail';
        return `<button class="node${cls}" data-i="${i}">${esc(layer)} · ${esc(a.node)}${a.attempt>1?` <span class="tiny">#${a.attempt}</span>`:''}</button>`;
      }).join('')).join('');
      return `<details open><summary>${esc(STAGE_LABEL[stage]||stage)} <span class="tiny muted">(${Object.values(layers).flat().length})</span></summary>${nodes}</details>`;
    }).join('');
    return `<details open><summary><b>${esc(win)}</b></summary>${inner}</details>`;
  }).join('') || '<div class="muted tiny">尚无 activation 产物。</div>';

  document.getElementById('view-io').innerHTML = `
  <div class="controls">
    <input id="filter" placeholder="过滤节点 / 窗口 / 角色" style="min-width:260px">
    <span class="tiny muted">共 ${acts.length} 次物理 activation（含失败尝试），点左侧节点查看该次的语义输入与输出。</span>
  </div>
  <div class="split">
    <div class="tree" id="tree">${tree}</div>
    <div id="detail"><div class="card muted">选择左侧任一节点。</div></div>
  </div>`;

  document.getElementById('tree').addEventListener('click', (ev) => {
    const btn = ev.target.closest('.node');
    if (!btn) return;
    document.querySelectorAll('.node.active').forEach(el => el.classList.remove('active'));
    btn.classList.add('active');
    showDetail(Number(btn.dataset.i));
  });
  document.getElementById('filter').addEventListener('input', (ev) => {
    const q = ev.target.value.trim().toLowerCase();
    document.querySelectorAll('#tree .node').forEach(el => {
      const a = acts[Number(el.dataset.i)];
      const hay = `${a.window_id} ${a.stage} ${a.layer} ${a.node} ${a.model_role}`.toLowerCase();
      el.classList.toggle('hidden', Boolean(q) && !hay.includes(q));
    });
  });
  if (acts.length) { const first = document.querySelector('#tree .node'); if (first) { first.classList.add('active'); showDetail(Number(first.dataset.i)); } }
}

function showDetail(i){
  const a = DATA.activations[i];
  selected = i;
  const cov = a.tool_coverage || {};
  document.getElementById('detail').innerHTML = `
  <div class="card">
    <h2>${esc(a.layer)} · ${esc(a.node)}</h2>
    <div>${pill(a.status || '—', statusKind(a.status))}${pill(STAGE_LABEL[a.stage]||a.stage,'blue')}${pill('role ' + a.model_role)}
      ${pill('尝试 #' + a.attempt, a.attempt>1?'warn':'')}${pill(a.sandbox_active ? '沙箱生效' : '无外层沙箱', a.sandbox_active?'ok':'warn')}
      ${(a.tools||[]).length ? pill('工具 ' + a.tools.join(','), 'blue') : pill('无工具')}</div>
    <div class="tiny muted" style="margin-top:6px">call_id ${esc(a.call_id)} · 窗口 ${esc(a.window_id)} · 用时 ${num(a.wall_time_ms)} ms
      · turn ${num(a.physical_turns)} · 工具调用 ${num(a.tool_calls)} · token ${num(a.input_tokens)}/${num(a.output_tokens)}</div>
    ${a.error ? `<div class="tiny" style="color:var(--red);margin-top:6px">${esc(a.error)}</div>` : ''}
    ${cov.topic_codes && cov.topic_codes.length ? `<div class="tiny muted" style="margin-top:6px">TensorTool 覆盖 Topic：${cov.topic_codes.map(esc).join(' · ')}（返回文档 ${num((cov.returned_document_ids||[]).length)}，读正文 ${num((cov.content_document_ids||[]).length)}）</div>` : ''}
  </div>
  <div class="io">
    <div class="card"><h3>INPUT · 该节点被授权看到的全部内容</h3><pre class="box">${esc(a.input_request || '（无 request 产物）')}</pre></div>
    <div class="card"><h3>OUTPUT · 通过 schema 校验的结构化产出</h3><pre class="box">${esc(a.output_payload || a.raw_output_text || '（本次尝试未产出合规输出）')}</pre></div>
  </div>
  ${a.raw_output_text && a.output_payload ? `<div class="card"><h3>原始模型文本</h3><pre class="box" style="max-height:30vh">${esc(a.raw_output_text)}</pre></div>` : ''}`;
}

function renderCost(){
  const roles = DATA.cost.by_role;
  const keys = Object.keys(roles).sort();
  const maxTurns = Math.max(1, ...keys.map(k => roles[k].physical_turns));
  document.getElementById('view-cost').innerHTML = `
  <div class="card"><h2>按角色的调用成本</h2>
    <table><thead><tr><th>角色</th><th>activation</th><th>模型 turn</th><th>工具调用</th><th>输入 token</th><th>输出 token</th><th>累计用时</th><th></th></tr></thead>
    <tbody>${keys.map(k => { const r = roles[k]; return `<tr><td>${esc(k)}</td><td>${num(r.activations)}</td><td>${num(r.physical_turns)}</td>
      <td>${num(r.tool_calls)}</td><td>${num(r.input_tokens)}</td><td>${num(r.output_tokens)}</td><td>${(r.wall_time_ms/1000).toFixed(1)} s</td>
      <td style="width:180px"><div class="bar"><span style="width:${(r.physical_turns/maxTurns*100).toFixed(1)}%"></span></div></td></tr>`; }).join('')
      || '<tr><td colspan="8" class="muted tiny">尚无调用记录。</td></tr>'}</tbody></table>
  </div>
  <div class="card"><h2>安全预算</h2>
    <div class="tiny muted">provider 安全上限 ${num(DATA.identity.training_policy.provider_safety_budget.max_physical_turns)} turn，
      触发后状态 ${esc(DATA.identity.training_policy.provider_safety_budget.action)}。当前已用 ${num(DATA.cost.totals.physical_turns)} turn。</div>
    <div class="bar" style="margin-top:8px"><span style="width:${Math.min(100, DATA.cost.totals.physical_turns / Math.max(1, DATA.identity.training_policy.provider_safety_budget.max_physical_turns) * 100).toFixed(2)}%"></span></div>
  </div>`;
}

const VIEWS = [['overview','概览'],['progress','训练进度'],['io','Forward / Loss / Backward'],['cost','调用成本']];
document.getElementById('tabs').innerHTML = VIEWS.map(([k,label],i) =>
  `<button class="tab${i===0?' active':''}" data-view="${k}">${label}</button>`).join('');
document.getElementById('tabs').addEventListener('click', (ev) => {
  const btn = ev.target.closest('.tab'); if (!btn) return;
  document.querySelectorAll('.tab').forEach(el => el.classList.toggle('active', el === btn));
  VIEWS.forEach(([k]) => document.getElementById('view-' + k).classList.toggle('hidden', k !== btn.dataset.view));
});

renderHeader(); renderOverview(); renderProgress(); renderIO(); renderCost();
</script>
</body>
</html>
"""


def build_monitor(
    config_path: str | Path,
    *,
    output: str | Path,
    max_activations: int = DEFAULT_MAX_ACTIVATIONS,
    text_chars: int = DEFAULT_TEXT_CHARS,
) -> Path:
    cfg = load_v4_config(config_path)
    monitor = V4TrainingMonitor(
        cfg,
        max_activations=max_activations,
        text_chars=text_chars,
    )
    return monitor.write(Path(output).expanduser())


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--max-activations", type=int, default=DEFAULT_MAX_ACTIVATIONS)
    parser.add_argument("--text-chars", type=int, default=DEFAULT_TEXT_CHARS)
    args = parser.parse_args(list(argv) if argv is not None else None)
    path = build_monitor(
        args.config,
        output=args.out,
        max_activations=args.max_activations,
        text_chars=args.text_chars,
    )
    print(json.dumps({"status": "V4_TRAINING_MONITOR_WRITTEN", "path": str(path)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
