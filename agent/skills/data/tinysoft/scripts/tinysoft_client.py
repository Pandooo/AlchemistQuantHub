#!/usr/bin/env python3
"""天软 TinySoft 取数客户端 — pyTSL 连接封装 + L2 取数纪律。

两条通道凭据分开 (见 config/settings.yaml 的 data_sources.tinysoft):
  history  → pyTSL   历史取数 (本文件)
  realtime → tshq_py 盘中 NATS 推送 (见 ts_subscribe.py)

★ 强制纪律 (天软文档明确要求, 不要绕过):
  批量取 L2 指标时开 LV2TradeDataIsCache 加速, 但**每票每日算完必须调 SetTickCacheNil()
  释放缓存** —— 缓存里存的是逐笔明细, 跑全市场不释放会吃爆内存。
  本文件用 symbol_scope() 上下文管理器强制这一点。

⚠ 状态: 2026-09-09 建立, 尚未用真实账号联调 (等销售给凭据)。
  TSL 语句与函数签名均来自天软官方文档, 但真实返回结构需首次连通后校验。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[5]

# ---- 表名后缀: 同一只票的不同 L2 数据类型靠后缀区分 (天软文档 3.2-3.5) ----
TABLE_SUFFIX = {
    "snapshot": "",       # 快照行情   tradetable ... of "SH600000"
    "orderbook": ".c",    # 逐笔委托   of "SH600000.c"
    "tick": ".t",         # 逐笔成交   of "SH600000.t"
    "top50": ".o2",       # 最优价50   of "SH600000.o2"
}

# ---- GetOrderBookData_Cache 的枚举 (天软文档 3.6) ----
CTYPE = {"day_cum": 0, "cycle_cum": 1, "latest": 2}          # 统计类型
KTYPE_CANCEL = "D"                                            # 订单类别: D=删除订单(撤单)
KTYPE_ALL = ""                                                # 空=不限订单类别
RETURN_TYPE = {"value": 0, "ratio_pct": 1, "count": 2, "total_vol": 5, "bid_ask_ratio": 6}


class TinySoftError(RuntimeError):
    pass


# --------------------------------------------------------------------------- 配置


@dataclass
class HistoryConfig:
    server: str = "tsl.tinysoft.com.cn"
    port: int = 443
    username: str = ""
    password: str = ""
    proxy_ip: str = ""
    proxy_port: int = 0
    proxy_user: str = ""
    proxy_password: str = ""
    connect_timeout_seconds: int = 30

    @property
    def configured(self) -> bool:
        return bool(self.username and self.password and self.server)


def load_config() -> dict[str, Any]:
    """settings.example.yaml < settings.yaml < 环境变量 AQH__DATA_SOURCES__TINYSOFT__*"""
    cfg: dict[str, Any] = {}
    for name in ("settings.example.yaml", "settings.yaml"):
        path = PROJECT_ROOT / "config" / name
        if not path.exists():
            continue
        import yaml

        loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        section = (loaded.get("data_sources") or {}).get("tinysoft")
        if isinstance(section, dict):
            for k, v in section.items():
                if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                    cfg[k].update(v)
                else:
                    cfg[k] = v

    # 环境变量覆盖: AQH__DATA_SOURCES__TINYSOFT__HISTORY__PASSWORD 形式
    prefix = "AQH__DATA_SOURCES__TINYSOFT__"
    for env_key, env_val in os.environ.items():
        if not env_key.startswith(prefix):
            continue
        parts = env_key[len(prefix):].lower().split("__")
        node = cfg
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = env_val
    return cfg


def history_config(cfg: dict[str, Any] | None = None) -> HistoryConfig:
    cfg = cfg or load_config()
    h = cfg.get("history") or {}
    return HistoryConfig(
        server=str(h.get("server") or "tsl.tinysoft.com.cn"),
        port=int(h.get("port") or 443),
        username=str(h.get("username") or ""),
        password=str(h.get("password") or ""),
        proxy_ip=str(h.get("proxy_ip") or ""),
        proxy_port=int(h.get("proxy_port") or 0),
        proxy_user=str(h.get("proxy_user") or ""),
        proxy_password=str(h.get("proxy_password") or ""),
        connect_timeout_seconds=int(h.get("connect_timeout_seconds") or 30),
    )


# --------------------------------------------------------------------------- 客户端


class TinySoftClient:
    """pyTSL.Client 的薄封装 — 负责登录、会话复用、取数纪律。

    用法::

        with TinySoftClient() as ts:
            with ts.symbol_scope("SZ000002", "20260325"):   # 退出时自动释放 L2 缓存
                vol = ts.cancel_indicator("买撤单量")
    """

    def __init__(self, cfg: dict[str, Any] | None = None):
        self.cfg = cfg or load_config()
        self.hc = history_config(self.cfg)
        self.fetch_cfg = self.cfg.get("fetch") or {}
        self._client = None

    # -- 连接 --

    def connect(self):
        """幂等登录。pyTSL 在 logout 后再调用会自动重连, 故这里只保证建过一次。"""
        if self._client is not None:
            return self._client
        if not self.hc.configured:
            raise TinySoftError(
                "天软凭据未配置 — 填 config/settings.yaml 的 "
                "data_sources.tinysoft.history.{username,password,server,port}"
            )
        try:
            import pyTSL  # noqa: PLC0415  — lazy import: 未装包时给可执行的提示
        except ImportError as exc:
            raise TinySoftError(
                "缺少 pyTSL — 装: .venv/bin/pip install tspytsl\n"
                "  (纯 Python 包, 不依赖天软客户端, 支持 Linux/macOS/Windows)"
            ) from exc

        if self.hc.proxy_ip:
            client = pyTSL.Client(
                self.hc.username, self.hc.password, self.hc.server, self.hc.port,
                self.hc.proxy_ip, self.hc.proxy_port, self.hc.proxy_user, self.hc.proxy_password,
            )
        else:
            client = pyTSL.Client(self.hc.username, self.hc.password, self.hc.server, self.hc.port)

        # pyTSL 文档 5.2.2: login() 成功返回 1, 失败返回 0 (不是 0=成功的 C 约定)
        rc = client.login()
        if not rc:
            err = getattr(client, "last_error", lambda: "unknown")()
            raise TinySoftError(
                f"天软登录失败 (rc={rc}): {err}\n"
                "  err=[0, ''] 时多半是服务器地址错 — 官方深圳集群是 tsl.tinysoft.com.cn (带 .cn)"
            )
        self._client = client
        return client

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.logout()
            except Exception:
                pass
            self._client = None

    def __enter__(self) -> "TinySoftClient":
        self.connect()
        if self.fetch_cfg.get("lv2_cache_enabled", True):
            self.exec('setsysparam("LV2TradeDataIsCache", 1);return 1;')
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- 执行 --

    def exec(self, tsl: str) -> Any:
        """执行一段 TSL, 返回结果值。错误码非 0 直接抛。"""
        client = self.connect()
        r = client.exec(tsl)
        err = r.error()
        if err != 0:
            raise TinySoftError(f"TSL 执行失败 (error={err}): {r.message()}\n--- TSL ---\n{tsl}")
        return r.value()

    def dataframe(self, tsl: str, parse_date: list[str] | None = None):
        """执行 TSL 并返回 DataFrame。"""
        client = self.connect()
        r = client.exec(tsl)
        err = r.error()
        if err != 0:
            raise TinySoftError(f"TSL 执行失败 (error={err}): {r.message()}\n--- TSL ---\n{tsl}")
        return r.dataframe() if parse_date is None else r.dataframe(parse_date=parse_date)

    # -- 取数纪律 --

    @contextmanager
    def symbol_scope(self, symbol: str, date: str | None = None, cycle: str = "cy_1m()") -> Iterator[None]:
        """设定当前证券/日期/周期, **退出时强制释放 L2 缓存**。

        天软的 L2 指标函数都依赖系统参数 (证券代码/时间/周期), 且会在
        "LV2_*"+代码+日期 下缓存逐笔明细。不释放就跑下一只票 = 内存持续累积。
        """
        stmts = [f'SetSysParam(pn_stock(), "{symbol}");']
        if cycle:
            stmts.append(f"setsysparam(pn_cycle(), {cycle});")
        if date:
            stmts.append(f"SetSysParam(pn_date(), {date}T);")
        self.exec("".join(stmts) + "return 1;")
        try:
            yield
        finally:
            if self.fetch_cfg.get("release_cache_per_symbol", True):
                try:
                    self.exec("SetTickCacheNil();return 1;")
                except Exception as exc:      # 释放失败不该淹没主流程的真实错误
                    print(f"[warn] SetTickCacheNil 失败 ({symbol}): {exc}", file=sys.stderr)

    # -- L2 明细取数 (四种数据类型, 靠表名后缀区分) --

    def fetch_l2(self, symbol: str, date: str, kind: str = "orderbook"):
        """取一只票一天的 L2 明细。kind: snapshot | orderbook | tick | top50"""
        if kind not in TABLE_SUFFIX:
            raise ValueError(f"kind 须为 {list(TABLE_SUFFIX)}, 得到 {kind!r}")
        func = {
            "snapshot": f"TradeDetails2({date}T,{date}T,0,0)",
            "orderbook": f"GetOrderBookData({date}T,{date}T)",
            "tick": f"GetTickByTickData({date}T,{date}T)",
            "top50": f"GetTop50AtBestPrice({date}T,{date}T,0)",
        }[kind]
        return self.dataframe(f'setsysparam(pn_stock(),"{symbol}");return {func};')

    # -- 撤单指标 (核心: 撤单率的分子分母天软都直接给) --

    def cancel_indicators(self, symbol: str, date: str, cycle: str = "cy_1m()") -> dict[str, Any]:
        """一只票一天的撤单指标全集 —— 含撤单率的分子与分母。

        用 GetOrderBookData_Cache(截止时点, 字段名, 统计类型, 订单类别, 买卖方向, 返回类型):
          订单类别 "D" = 删除订单(撤单); 返回类型 1 = 占比(%), 2 = 笔数, 5 = 委买/卖总量
        另有独立函数直接给撤单量/笔数与委买卖总量, 两者可交叉校验。
        """
        with self.symbol_scope(symbol, date, cycle):
            tsl = f"""
            EndT := {date}T + 15/24;
            return array(
              "撤单总量",     TotalCancellVol(),
              "买撤单量",     BuyOrderCancellVol(),
              "卖撤单量",     SellOrderCancellVol(),
              "买撤单笔数",   BuyOrderCancellNum(),
              "卖撤单笔数",   SellOrderCancellNum(),
              "委买总量",     TotalBidVol(),
              "委卖总量",     TotalAskVol(),
              "委比",         BidAskRatio(),
              "买撤单量占比", GetOrderBookData_Cache(EndT,"委托数量",0,"D","B",1),
              "卖撤单量占比", GetOrderBookData_Cache(EndT,"委托数量",0,"D","S",1),
              "买撤单笔数占比", GetOrderBookData_Cache(EndT,"委托笔数",0,"D","B",1),
              "卖撤单笔数占比", GetOrderBookData_Cache(EndT,"委托笔数",0,"D","S",1)
            );
            """
            return self.exec(tsl)

    def cancel_indicators_batch(self, symbols: list[str], date: str, cycle: str = "cy_1m()"):
        """多票批量 —— 每票算完即释放缓存 (天软文档推荐的批量模式)。"""
        rows = []
        for sym in symbols:
            try:
                rows.append({"symbol": sym, "date": date, **_flatten_pairs(self.cancel_indicators(sym, date, cycle))})
            except TinySoftError as exc:
                rows.append({"symbol": sym, "date": date, "error": str(exc)[:200]})
        return rows


def _flatten_pairs(v: Any) -> dict[str, Any]:
    """TSL array("名",值,"名",值,...) → dict。返回结构首次联调后可能需调整。"""
    if isinstance(v, dict):
        return v
    if isinstance(v, (list, tuple)):
        if len(v) % 2 == 0 and all(isinstance(v[i], str) for i in range(0, len(v), 2)):
            return {v[i]: v[i + 1] for i in range(0, len(v), 2)}
        return {f"f{i}": x for i, x in enumerate(v)}
    return {"value": v}


# --------------------------------------------------------------------------- 命令


def cmd_doctor(args: argparse.Namespace) -> int:
    """不需要账号也能跑: 检查配置齐不齐、包装没装、能否连通。"""
    cfg = load_config()
    hc = history_config(cfg)
    rt = cfg.get("realtime") or {}
    print("天软接入体检\n")

    print("[1] 依赖")
    try:
        import pyTSL  # noqa: F401
        print("    ✓ pyTSL 已安装")
        have_pkg = True
    except ImportError:
        print("    ✗ pyTSL 未安装 →  .venv/bin/pip install tspytsl")
        have_pkg = False

    print("\n[2] 历史取数凭据 (pyTSL)")
    for label, val, required in (
        ("server", hc.server, True), ("port", hc.port, True),
        ("username", hc.username, True), ("password", "***" if hc.password else "", True),
        ("proxy_ip", hc.proxy_ip, False),
    ):
        mark = "✓" if val else ("✗" if required else "–")
        print(f"    {mark} {label}: {val if val else '(未填)'}")

    print("\n[3] 推送凭据 (tshq_py / NATS)")
    for label, key, required in (
        ("server", "server", True), ("port", "port", True),
        ("username", "username", True), ("password", "password", True),
        ("guid ★订阅口令", "guid", True),
    ):
        val = rt.get(key)
        val_show = "***" if key == "password" and val else (val if val else "(未填)")
        print(f"    {'✓' if val else '✗'} {label}: {val_show}")

    print("\n[4] 已购数据包声明")
    ents = cfg.get("entitlements") or []
    print(f"    {'✓' if ents else '–'} entitlements: {ents if ents else '(未声明; 向销售确认后填, 供取数前预检)'}")

    print("\n[5] 连通性")
    if not hc.configured:
        print("    – 跳过 (凭据未配齐)")
        print("\n结论: 基础设施就绪, 等凭据。拿到账号后填 settings.yaml 再跑本命令。")
        return 1
    if not have_pkg:
        print("    – 跳过 (pyTSL 未安装)")
        return 1
    try:
        with TinySoftClient(cfg) as ts:
            v = ts.exec('return "ok";')
            print(f"    ✓ 登录成功, 回显: {v!r}")
            try:
                print(f"    · 服务节点: {ts.connect().server_list()}")
            except Exception:
                pass
        print("\n结论: 天软历史通道可用。")
        return 0
    except TinySoftError as exc:
        print(f"    ✗ {exc}")
        return 1


def cmd_cancel(args: argparse.Namespace) -> int:
    syms = [s.strip() for s in args.symbols.split(",") if s.strip()]
    with TinySoftClient() as ts:
        rows = ts.cancel_indicators_batch(syms, args.date, args.cycle)
    print(json.dumps(rows, ensure_ascii=False, indent=2, default=str))
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    with TinySoftClient() as ts:
        df = ts.fetch_l2(args.symbol, args.date, args.kind)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(out)
        print(f"已写 {out}  shape={getattr(df, 'shape', '?')}")
    else:
        print(df.head(20).to_string() if hasattr(df, "head") else df)
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="天软 TinySoft 取数客户端")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("doctor", help="体检: 依赖/凭据/连通性 (无账号也可跑)")
    d.set_defaults(func=cmd_doctor)

    c = sub.add_parser("cancel", help="取撤单指标 (含撤单率分子分母)")
    c.add_argument("--symbols", required=True, help="逗号分隔, 如 SZ000002,SH600000")
    c.add_argument("--date", required=True, help="YYYYMMDD")
    c.add_argument("--cycle", default="cy_1m()")
    c.set_defaults(func=cmd_cancel)

    f = sub.add_parser("fetch", help="取 L2 明细")
    f.add_argument("--symbol", required=True)
    f.add_argument("--date", required=True, help="YYYYMMDD")
    f.add_argument("--kind", default="orderbook", choices=list(TABLE_SUFFIX))
    f.add_argument("--out", help="落 parquet 的路径")
    f.set_defaults(func=cmd_fetch)

    args = p.parse_args()
    try:
        return args.func(args)
    except TinySoftError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
