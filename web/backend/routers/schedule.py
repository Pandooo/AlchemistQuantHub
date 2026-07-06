"""schedule — 池侧调度监控/触发 API + 自包含监控页 (/schedule)。

读: 调度线状态 / 运行历史 / 任务明细 / matrix 新鲜度 (统一状态库 journal 三表)。
写: 手动触发 (投递 schedule_trigger, daemon 消费) — 配置 token 后强制校验
    (第二重验证; 第一重是堡垒机 MFA + SSH 隧道)。
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import yaml
from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

router = APIRouter()
page_router = APIRouter()

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_freshness_cache: dict = {"at": 0.0, "data": None}


def _token() -> str:
    env = os.environ.get("AQH_SCHEDULE_TOKEN", "").strip()
    if env:
        return env
    p = _PROJECT_ROOT / "config" / "settings.yaml"
    if p.exists():
        cfg = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        return str(((cfg.get("web") or {}).get("schedule_token")) or "").strip()
    return ""


def _check_token(x_aqh_token: str | None) -> None:
    expected = _token()
    if not expected:
        raise HTTPException(503, "未配置 schedule_token (settings web.schedule_token) — 拒绝写操作")
    if x_aqh_token != expected:
        raise HTTPException(401, "token 校验失败")


@router.get("/lines")
def lines() -> dict:
    from quant_core.scheduler import journal
    from quant_core.scheduler.config import load_config

    cfg = load_config()
    out = []
    for line in cfg.lines:
        out.append({
            "name": line.name, "window": line.window, "at": line.at,
            "factor": line.factor, "backtest": line.backtest,
            "last_run": journal.last_run_of_line(line.name),
        })
    return {"patience_minutes": cfg.patience_minutes, "poll_seconds": cfg.poll_seconds, "lines": out}


@router.get("/runs")
def runs(limit: int = 30) -> list[dict]:
    from quant_core.scheduler import journal

    return journal.list_runs(limit)


@router.get("/runs/{run_id}")
def run_detail(run_id: int) -> dict:
    from quant_core.scheduler import journal

    out = journal.get_run(run_id)
    if out is None:
        raise HTTPException(404, f"run {run_id} 不存在")
    return out


@router.get("/freshness")
def freshness(ttl: int = 120) -> dict:
    """matrix 新鲜度 (stale 扫描有 I/O 成本, 默认 120s 缓存)。"""
    from quant_core.scheduler import dag

    now = time.time()
    if _freshness_cache["data"] is None or now - _freshness_cache["at"] > ttl:
        names = dag.matrix_names()
        stale = set(dag.stale_matrices(names))
        _freshness_cache["data"] = {
            "total": len(names), "stale": sorted(stale),
            "fresh": [n for n in names if n not in stale],
        }
        _freshness_cache["at"] = now
    return _freshness_cache["data"]


class TriggerBody(BaseModel):
    line: str | None = None
    requested_by: str = "web"


@router.post("/trigger")
def trigger(body: TriggerBody, x_aqh_token: str | None = Header(default=None)) -> dict:
    _check_token(x_aqh_token)
    from quant_core.scheduler import journal

    tid = journal.request_trigger(body.requested_by, body.line)
    return {"trigger_id": tid, "status": "pending"}


_PAGE = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>AQH 调度监控</title>
<style>
body{font-family:ui-sans-serif,system-ui,'PingFang SC',sans-serif;margin:24px;background:#0f1419;color:#d8dee4}
h1{font-size:20px} h2{font-size:15px;margin:18px 0 8px;color:#8ab4f8}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border:1px solid #2a3138;padding:5px 9px;text-align:left}
th{background:#1a2027} tr:nth-child(even){background:#141a20}
.ok{color:#7ee787}.bad{color:#ff7b72}.run{color:#e3b341}.mut{color:#7d8590}
button{background:#1f6feb;color:#fff;border:0;border-radius:5px;padding:4px 12px;cursor:pointer}
button:hover{background:#388bfd} #msg{margin-left:12px;font-size:13px}
</style></head><body>
<h1>AQH 池侧调度监控 <span class="mut" id="ts"></span></h1>
<h2>调度线</h2><table id="lines"><tr><th>线</th><th>窗口/定点</th><th>Wave2/3</th><th>最近批次</th><th>状态</th><th>操作</th></tr></table>
<h2>matrix 新鲜度</h2><div id="fresh" class="mut">载入中…</div>
<h2>最近运行</h2><table id="runs"><tr><th>#</th><th>线</th><th>模式</th><th>状态</th><th>开始</th><th>结束</th><th>W1 matrix</th></tr></table>
<script>
const tok=()=>localStorage.aqhToken||(localStorage.aqhToken=prompt('调度 token (第二重验证):')||'');
const cls=s=>s==='success'?'ok':(s==='running'?'run':(s?'bad':'mut'));
async function fire(line){
  const r=await fetch('/api/schedule/trigger',{method:'POST',headers:{'Content-Type':'application/json','X-AQH-Token':tok()},body:JSON.stringify({line})});
  document.getElementById('msg').textContent=r.ok?'已投递 (daemon 下一轮消费)':'失败: '+r.status;
  if(r.status===401) delete localStorage.aqhToken;
}
async function refresh(){
  document.getElementById('ts').textContent='@ '+new Date().toLocaleTimeString();
  const L=await (await fetch('/api/schedule/lines')).json();
  const lt=document.getElementById('lines');
  lt.innerHTML='<tr><th>线</th><th>窗口/定点</th><th>Wave2/3</th><th>最近批次</th><th>状态</th><th>操作</th></tr>'+
    L.lines.map(l=>{const lr=l.last_run||{};return `<tr><td>${l.name}</td><td>${l.window||('定点 '+l.at)}</td>`+
    `<td>${l.factor?'F':''}${l.backtest?'+B':''}</td><td>${lr.started_at||'-'}</td>`+
    `<td class="${cls(lr.status)}">${lr.status||'-'}</td>`+
    `<td><button onclick="fire('${l.name}')">触发</button></td></tr>`}).join('')+
    `<tr><td>manual</td><td class="mut">全图 sweep</td><td>F</td><td colspan=2></td><td><button onclick="fire(null)">触发</button><span id="msg"></span></td></tr>`;
  const F=await (await fetch('/api/schedule/freshness')).json();
  document.getElementById('fresh').innerHTML=`共 ${F.total} 张 — <span class="ok">${F.total-F.stale.length} 新鲜</span>`+
    (F.stale.length?` / <span class="bad">${F.stale.length} 过期: ${F.stale.join(', ')}</span>`:'');
  const R=await (await fetch('/api/schedule/runs?limit=20')).json();
  document.getElementById('runs').innerHTML='<tr><th>#</th><th>线</th><th>模式</th><th>状态</th><th>开始</th><th>结束</th><th>W1 matrix</th></tr>'+
    R.map(r=>`<tr><td>${r.id}</td><td>${r.line}</td><td>${r.mode}</td><td class="${cls(r.status)}">${r.status}</td>`+
    `<td>${r.started_at}</td><td>${r.finished_at||''}</td><td>${(r.stats.wave1?.total??0)}建/${(r.stats.wave1?.failed??0)}败</td></tr>`).join('');
}
refresh(); setInterval(refresh,15000);
</script></body></html>"""


@page_router.get("/schedule", response_class=HTMLResponse, include_in_schema=False)
def schedule_page() -> str:
    return _PAGE
