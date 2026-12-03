"""iFinD 宏观 (EDB) 的 MCP 直连客户端 —— 正式管线缺 refresh_token 时的备用取数通道。

2026-11-24 新增 (用户同意「在 iFinD 技能里加 MCP 直连」): 正式管线 (`ths_client`, QuantAPI HTTP)
要求 config/settings.yaml 的 ``ifind.refresh_token``; 令牌缺失时改走用户已配置的 iFinD MCP 宏观端点。

- 凭据: 读用户级 Claude 配置 ``~/.claude.json`` 顶层 ``mcpServers['hexin-ifind-ds-edb-mcp']``
  (url + headers); 可用环境变量 ``IFIND_MCP_CONFIG`` 指向别的 json。凭据只在内存里使用, 不写项目文件、不打印。
- 协议: JSON-RPC over HTTP —— ``initialize`` → ``notifications/initialized`` → ``tools/call get_edb_data``;
  响应可能是 JSON 也可能是事件流 (取最后一条 ``data:``)。
- 取数: ``get_edb_data`` 只认「指标名称 + 日期区间」的自然语言, 不认指标代码。本客户端用配置里的名称查询,
  并**强制校验**返回的 ``指标名称`` 与配置名称完全一致, 不一致即判失败 (不静默接受模糊匹配到的别的序列)。
  日频 / 周频序列按自然年分段取 (单次返回行数有限)。
- 对外接口与 ``ThsClient._post('/edb_service', {...})`` 同形 (返回 errorcode / tables / dataVol), 管线代码不用分叉。
"""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.request
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

SERVER = "hexin-ifind-ds-edb-mcp"


class IfindMcpError(RuntimeError):
    pass


def _server_cfg() -> tuple[str, dict]:
    p = Path(os.environ.get("IFIND_MCP_CONFIG", str(Path.home() / ".claude.json")))
    if not p.exists():
        raise IfindMcpError(f"找不到 MCP 配置文件 {p}")
    cfg = json.loads(p.read_text(encoding="utf-8"))
    s = (cfg.get("mcpServers") or {}).get(SERVER)
    if not s or not s.get("url"):
        raise IfindMcpError(f"{p} 里没有 mcpServers['{SERVER}'] 的 url")
    return s["url"], dict(s.get("headers") or {})


class IfindMcpEdbClient:
    """与 ThsClient 同形的 EDB 取数客户端 (只实现 /edb_service)。name_map: 指标代码 → 指标名称 (来自管线配置)。"""

    def __init__(self, name_map: dict[str, str], sleep: float = 0.3) -> None:
        self.url, self.headers = _server_cfg()
        self.name_map = dict(name_map)
        self.sleep = sleep
        self.sid: str | None = None
        self._id = 0
        self._initialize()

    # ── JSON-RPC ──
    def _send(self, payload: dict, notify: bool = False):
        h = {"Content-Type": "application/json; charset=utf-8", "Accept": "application/json, text/event-stream", **self.headers}
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(self.url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers=h, method="POST")
        with urllib.request.urlopen(req, timeout=180) as r:
            sid = r.headers.get("Mcp-Session-Id")
            if sid:
                self.sid = sid
            body = r.read().decode("utf-8")
        if notify:
            return None
        body = body.strip()
        if body.startswith("{"):
            msg = json.loads(body)
        else:
            datas = [ln[5:].strip() for ln in body.splitlines() if ln.startswith("data:")]
            if not datas:
                raise IfindMcpError("MCP 响应既不是 JSON 也没有 data: 行")
            msg = json.loads(datas[-1])
        if "error" in msg:
            raise IfindMcpError(f"MCP 报错: {msg['error']}")
        return msg.get("result", {})

    def _initialize(self) -> None:
        self._id += 1
        self._send({"jsonrpc": "2.0", "id": self._id, "method": "initialize",
                    "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "aqh-ifind-edb-pipeline", "version": "1.0"}}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"}, notify=True)

    def _call(self, tool: str, args: dict) -> dict:
        self._id += 1
        res = self._send({"jsonrpc": "2.0", "id": self._id, "method": "tools/call", "params": {"name": tool, "arguments": args}})
        txt = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        try:
            out = json.loads(txt)
        except json.JSONDecodeError as e:
            raise IfindMcpError(f"{tool} 返回的不是 JSON: {txt[:120]}") from e
        if out.get("code") != 1:
            raise IfindMcpError(f"{tool} 失败: {out.get('msg')}")
        return out.get("data") or {}

    # ── 单指标取数 ──
    #: ★ 2026-11-24 实测: 区间写成「YYYY年M月D日至YYYY年M月D日」接口才对各频率都按区间返回;
    #:   「(YYYYMMDD-YYYYMMDD)」「月度 (…)」对部分序列被忽略, 静默返回最近 60 行
    #: 各频率每段的天数 (保证单段行数 < 60)
    CHUNK_DAYS = {"D": 60, "W": 365, "M": 365 * 4, "Q": 365 * 12, "S": 365 * 25, "Y": 365 * 50}

    def _query(self, name: str, start: pd.Timestamp | None, end: pd.Timestamp | None, freq: str | None = None) -> tuple[pd.DataFrame, dict]:
        q = name if start is None else f"{name} {start.year}年{start.month}月{start.day}日至{end.year}年{end.month}月{end.day}日"
        data = self._call("get_edb_data", {"query": q})
        time.sleep(self.sleep)
        desc = (data.get("indicator_description") or [{}])[0]
        rows = []
        for ln in (data.get("answer") or "").splitlines():
            ln = ln.strip()
            if not ln.startswith("|") or ln.startswith("|---") or ln.startswith("|日期"):
                continue
            cells = [c.strip() for c in ln.strip("|").split("|")]
            if len(cells) >= 2:
                rows.append((cells[0], cells[1]))
        df = pd.DataFrame(rows, columns=["date", "value"])
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df["value"] = pd.to_numeric(df["value"], errors="coerce")
        return df.dropna(subset=["date"]), desc

    def _window(self, code: str, name: str, freq: str, s: pd.Timestamp, e: pd.Timestamp, depth: int = 0) -> pd.DataFrame:
        """取 [s, e]; ★ 接口单次最多返回 ROW_CAP 行 (2026-11-24 实测 60), 返回满额就对半拆区间再取。"""
        df, desc = self._query(name, s, e, freq)
        got = desc.get("指标名称")
        if df.empty:
            return df
        if got != name:
            raise IfindMcpError(f"{code}: 按名称「{name}」取回的是「{got}」, 名称不一致, 不接受")
        tol = pd.Timedelta(days=40)                                  # 报告期日期按期末记, 留一个月余量
        outside = df["date"].min() < s - tol or df["date"].max() > e + tol
        if outside and len(df) < self.ROW_CAP:                       # 没按区间但已是全量 (不足 60 行): 截取本段即可
            return df[(df["date"] >= s - tol) & (df["date"] <= e + tol)]
        if outside:
            raise IfindMcpError(f"{code}: 请求 {s.date()}~{e.date()} 却返回 {df['date'].min().date()}~{df['date'].max().date()}, 接口没按区间取, 停止 (防止无限拆分)")
        if len(df) < self.ROW_CAP or (e - s).days < 2:
            return df
        if depth > 8:
            raise IfindMcpError(f"{code}: 区间拆分过深仍满额, 疑似接口行为变化")
        mid = pd.Timestamp((s + (e - s) / 2).date())
        return pd.concat([self._window(code, name, freq, s, mid, depth + 1), self._window(code, name, freq, mid + pd.Timedelta(days=1), e, depth + 1)], ignore_index=True)

    ROW_CAP = 60

    def series(self, code: str, start: str, end: str) -> pd.DataFrame:
        name = self.name_map.get(code)
        if not name:
            raise IfindMcpError(f"{code} 不在管线配置里, 无法按名称取数")
        # 先取元信息 (频率、起止)。★ 接口的名称匹配是模糊且不稳定的: 同一名称不带区间时可能命中别的序列
        # (如「预测中位值:工业增加值:当月同比」→ 实际值), 带区间时反而命中正确 —— 先带近两年区间查, 不对再不带区间查
        today = pd.Timestamp.today().normalize()
        _, desc = self._query(name, today - pd.Timedelta(days=730), today)
        if desc.get("指标名称") != name:
            _, desc = self._query(name, None, None)
        if desc.get("指标名称") != name:
            raise IfindMcpError(f"{code}: 按名称「{name}」取回的是「{desc.get('指标名称')}」, 名称不一致, 不接受")
        freq = desc.get("频率") or "M"
        s = max(pd.Timestamp(start), pd.Timestamp(str(desc.get("起始日期") or start)))
        e = pd.Timestamp(end)
        step = pd.Timedelta(days=self.CHUNK_DAYS.get(freq, 365))
        parts, cur = [], s
        while cur <= e:
            nxt = min(e, cur + step)
            parts.append(self._window(code, name, freq, cur, nxt))
            cur = nxt + pd.Timedelta(days=1)
        df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["date", "value"])
        return df.drop_duplicates("date").sort_values("date")

    # ── 与 ThsClient 同形的入口 ──
    def _post(self, endpoint: str, payload: dict) -> dict:
        if endpoint != "/edb_service":
            return {"errorcode": -1, "errmsg": f"MCP 备用通道只支持 /edb_service, 收到 {endpoint}"}
        codes = [c for c in str(payload.get("indicators", "")).split(",") if c]
        tables, fails = [], []
        for code in codes:
            try:
                df = self.series(code, payload["startdate"], payload["enddate"])
            except (IfindMcpError, OSError) as err:
                fails.append(f"{code}: {err}")
                logger.error("MCP 取数失败 %s", err)
                continue
            if df.empty:
                continue
            tables.append({"id": [code], "index_name": [self.name_map[code]], "time": df["date"].dt.strftime("%Y-%m-%d").tolist(),
                           "value": df["value"].tolist(), "rtime": []})
        if fails and not tables:
            return {"errorcode": -2, "errmsg": "; ".join(fails)}
        if fails:
            logger.warning("MCP 通道 %d 个指标失败 (其余照常落盘): %s", len(fails), "; ".join(fails))
        return {"errorcode": 0, "tables": tables, "dataVol": sum(len(t["time"]) for t in tables), "failed": fails}
