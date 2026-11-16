"""博主点位抽取 (确定性规则): 正文 + 图片 OCR → 结构化点位表。

产物: exploration/data/levels.parquet, 每行 = (帖子, 标的, 点位, 类型, 来源)
- 类型 kind: target 目标 / limit 极限 / monitor 监测点 / support 支撑 / resist 压力 /
  range_lo, range_hi 区间端点 / brk 条件位 (不跌破/跌破/突破 X) / fib 显式比例位 (带 ratio)
- claim=True: 同一行出现「到达/实现/到了/果然/完成」→ 事后宣称, 不进事前检验
- avail_time: 公开可得时间 = 所在帖子的发布时间 (截图里声称的原帖日期另存 claimed_date, 不采信)
- 标的归属: 图内/正文别名 > 子代理抽取的该帖 asset_key; 多候选时取点位/发帖时价格最接近 1 的;
  点位必须落在发帖时价格的 [1/3, 3] 倍内 (BTC 按博主「指数=BTC/10」写法 ×10 后再判)
运行 (项目根): .venv/bin/python3 strategy/panyue/timing/elliott_wave_weibo/exploration/levels.py
"""
from __future__ import annotations

import glob
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import px  # noqa: E402

DS = px.ROOT / ".data/weibo_cache/波浪理论学习"
START = pd.Timestamp("2023-12-01")

ALIAS = {
    "XAUUSD": ["黄金", "XAU", "金价", "伦敦金"], "XAGUSD": ["白银", "XAG"], "CLUSD": ["原油", "WTI", "CL"],
    "BZUSD": ["布伦特"], "HGUSD": ["铜"], "DXY": ["美元指数", "DXY"], "USDCNH": ["人民币", "离岸"],
    "BTCUSD": ["比特币", "指数", "大饼", "BTC"], "ETHUSD": ["以太坊", "ETH"],
    "^IXIC": ["纳斯达克", "纳指", "IXIC"], "^GSPC": ["标普", "SPX", "S&P"], "^DJI": ["道琼斯", "道指"],
    "^KS11": ["韩国综指", "KOSPI"], "^N225": ["日经"], "^HSI": ["恒生指数", "恒指"],
    "000688.SH": ["科创50", "科创板"], "000001.SH": ["上证", "沪指"], "399006.SZ": ["创业板"],
    "NVDA": ["英伟达", "NVIDIA", "NVDA"], "AAPL": ["苹果", "AAPL"], "TSLA": ["特斯拉", "Tesla", "TSLA"],
    "MSFT": ["微软", "MSFT"], "GOOGL": ["谷歌", "GOOG"], "AMZN": ["亚马逊"], "META": ["Meta", "META"],
    "INTC": ["英特尔", "鹰特", "INTC", "Intel"], "AMD": ["AMD"], "MU": ["美光", "Micron", "MU"],
    "SNDK": ["闪迪", "SNDK", "Sandisk"], "AVGO": ["博通", "AVGO"], "TSM": ["台积电", "TSM"],
    "ASML": ["阿斯麦", "ASML"], "ORCL": ["甲骨文", "ORCL"], "IBM": ["IBM"], "DELL": ["戴尔", "DELL"],
    "MSTR": ["微策略", "策略", "MSTR"], "CRCL": ["Circle", "CRCL", "circle"], "PLTR": ["Palantir", "PLTR", "帕兰提尔"],
    "NBIS": ["Nebius", "NBIS"], "LITE": ["LITE", "Lumentum"], "BE": ["Bloom", "BE"], "GLW": ["康宁", "GLW"],
    "MP": ["MP"], "SMCI": ["超微", "SMCI"], "MRVL": ["迈威尔", "MRVL"], "ARM": ["ARM", "Arm"],
    "ZM": ["Zoom", "ZM"], "TEM": ["Tempus", "TEM"], "LLY": ["礼来", "LLY"], "NVO": ["诺和诺德", "NVO"],
    "BIDU": ["百度", "BIDU"], "PDD": ["拼多多", "PDD"], "BABA": ["阿里", "BABA"], "COIN": ["Coinbase", "COIN"],
    "ISRG": ["直觉外科", "ISRG"], "GILD": ["吉利德", "GILD"], "MRNA": ["莫德纳", "MRNA"], "CRWV": ["CRWV", "CoreWeave"],
    "000660.KS": ["海力士", "SK hynix", "SK Hynix", "000660"], "005930.KS": ["三星", "Samsung", "005930"],
    "1810.HK": ["小米", "1810"], "0700.HK": ["腾讯", "0700"], "9988.HK": ["阿里巴巴-W", "9988"],
}
_ASCII_ALIAS = re.compile(r"^[A-Za-z&]+$")

NUM = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
PATTERNS = [
    ("fib", re.compile(r"(0\.\d{1,3})\s*(?:的)?(?:回撤|回撒|回调|反弹|延伸|扩展)(?:位|点)?(?:在|为|是|：|:)?\s*" + NUM)),
    ("range", re.compile(NUM + r"\s*(?:--|—|-|~|～|至|到)\s*" + NUM + r"\s*(?:之间|区间|范围|区)")),
    ("range", re.compile(r"(?:范围|区间|区)\s*(?:在|为|是|：|:)?\s*" + NUM + r"\s*(?:--|—|-|~|～|至|到)\s*" + NUM)),
    ("target", re.compile(r"目标(?:位|价)?(?:是|在|为|：|:|到)?\s*" + NUM)),
    ("target", re.compile(r"(?:冲击|看到|涨到|跌到|下跌到|上涨到|回落到|回撤到)\s*" + NUM)),
    ("limit", re.compile(r"极限(?:是|在|为)?\s*" + NUM)),
    ("monitor", re.compile(r"(?:监测点|观测点|观察点)(?:在|为|是|：|:)?\s*" + NUM)),
    ("support", re.compile(r"支撑(?:位)?(?:在|为|是|：|:)?\s*" + NUM + r"((?:\s*/\s*" + NUM + r")*)")),
    ("resist", re.compile(r"压力(?:位)?(?:在|为|是|：|:)?\s*" + NUM)),
    ("brk", re.compile(r"(?:不跌破|跌破|击穿|冲破|突破|冲过|站上|升破|回到|返回)\s*" + NUM)),
]
CLAIM = re.compile(r"(到达|实现|到了|果然|完成了|已达|达到了|如期|命中|兑现)")
NOISE = re.compile(r"(开=|高=|低=|收=|開=|换手|量比|MA\d|MA5|均线|收益|万股|市值|成交|%）|涨跌幅|市盈率|PE|股息)")
DATE_LIKE = re.compile(r"(\d{4}年|\d{1,2}月\d{1,2}[日号]|\d{1,2}:\d{2})")
SHOT_DATE = re.compile(r"(?:^|\s)(\d{1,2})-(\d{1,2})\s*[p上下]?\s*\d{1,2}:\d{2}\s*来自|(\d{4})年(\d{1,2})月(\d{1,2})日")


def _f(s: str) -> float:
    return float(s.replace(",", ""))


def find_assets(text: str) -> list[str]:
    hits = []
    for k, al in ALIAS.items():
        for a in al:
            if _ASCII_ALIAS.match(a):
                if re.search(r"(?<![A-Za-z])" + re.escape(a) + r"(?![A-Za-z])", text):
                    hits.append(k)
                    break
            elif a in text:
                hits.append(k)
                break
    return hits


def extract_line(line: str) -> list[dict]:
    if NOISE.search(line):
        return []
    clean = DATE_LIKE.sub(" ", line)
    out = []
    claim = bool(CLAIM.search(line))
    for kind, rx in PATTERNS:
        for m in rx.finditer(clean):
            g = [x for x in m.groups() if x]
            try:
                if kind == "fib":
                    out.append(dict(kind="fib", level=_f(g[1]), ratio=float(g[0])))
                elif kind == "range":
                    a, b = sorted([_f(g[0]), _f(g[1])])
                    out += [dict(kind="range_lo", level=a), dict(kind="range_hi", level=b)]
                elif kind == "support":
                    out.append(dict(kind="support", level=_f(g[0])))
                    for extra in re.findall(NUM, m.group(0)[m.group(0).find(g[0]) + len(g[0]):]):
                        out.append(dict(kind="support", level=_f(extra)))
                else:
                    out.append(dict(kind=kind, level=_f(g[0])))
            except (ValueError, IndexError):
                continue
    for o in out:
        o["claim"] = claim
        o["line"] = line[:120]
    return out


def load_posts() -> pd.DataFrame:
    rows = []
    for l in open(DS / "posts.jsonl", encoding="utf-8"):
        d = json.loads(l)
        t = pd.Timestamp(pd.to_datetime(d["created_at"], format="%a %b %d %H:%M:%S %z %Y")).tz_convert("Asia/Shanghai").tz_localize(None)
        if t < START:
            continue
        rt = d.get("rt") or {}
        rows.append(dict(post_id=d["id"], mblogid=d["mblogid"], time=t, text=(d.get("longText") or d.get("text_raw") or ""),
                         rt_text=(rt.get("longText") or rt.get("text_raw") or "") if rt and not rt.get("paid_stub") else "",
                         rt_paid=bool(rt.get("paid_stub")) if rt else False, edit_count=d.get("edit_count", 0)))
    return pd.DataFrame(rows)


def agent_assets() -> dict[str, list[str]]:
    m: dict[str, list[str]] = {}
    for f in glob.glob(str(HERE / "extract/predictions_part*.jsonl")):
        for l in open(f, encoding="utf-8"):
            try:
                d = json.loads(l)
            except json.JSONDecodeError:
                continue
            k = d.get("asset_key") or ""
            if k and not k.startswith("OTHER"):
                m.setdefault(str(d["post_id"]), [])
                if k not in m[str(d["post_id"])]:
                    m[str(d["post_id"])].append(k)
    return m


def price_at(asset: str, t: pd.Timestamp) -> float | None:
    P = px.get_px()
    if asset not in P:
        return None
    i0, _ = px.locate(asset, t)
    if i0 < 0:
        return None
    return float(P[asset]["close"].iloc[i0])


def scale_level(asset: str, level: float, p0: float) -> float:
    s = px.BLOGGER_SCALE.get(asset)
    if s and level * s / p0 < 3 and level / p0 < 1 / 3:
        return level * s
    return level


def assign(level: float, cands: list[str], t: pd.Timestamp) -> tuple[str | None, float | None, float | None]:
    best = (None, None, None, np.inf)
    for a in cands:
        p0 = price_at(a, t)
        if not p0:
            continue
        lv = scale_level(a, level, p0)
        r = lv / p0
        if 1 / 3 <= r <= 3 and abs(np.log(r)) < best[3]:
            best = (a, lv, p0, abs(np.log(r)))
    return best[:3]


def main() -> pd.DataFrame:
    posts = load_posts()
    ag = agent_assets()
    imgs = pd.read_json(DS / "images.jsonl", lines=True, dtype={"post_id": str})
    ocr = {json.loads(l)["pid"]: json.loads(l) for l in open(DS / "images_ocr.jsonl", encoding="utf-8")}
    recs = []
    for p in posts.itertuples():
        post_assets = find_assets(p.text) + [a for a in ag.get(str(p.post_id), []) if a not in find_assets(p.text)]
        units = [("text", None, p.text, None)]
        if p.rt_text:
            units.append(("rt_text", None, p.rt_text, None))
        for im in imgs[imgs.post_id == str(p.post_id)].itertuples():
            o = ocr.get(im.pid)
            if not o or not o.get("lines"):
                continue
            ltxt = [x["t"] for x in o["lines"] if x.get("c", 0) >= 0.3 and x["b"][0] < 0.9]  # 去掉右侧价格轴
            full = "\n".join(ltxt)
            claimed = None
            m = SHOT_DATE.search(full)
            if m:
                claimed = m.group(0).strip()[:24]
            units.append(("ocr", im.pid, full, claimed))
        for src, pid, txt, claimed in units:
            unit_assets = find_assets(txt)
            cands = unit_assets + [a for a in post_assets if a not in unit_assets]
            for line in re.split(r"[\n。；;！!？?]", txt):
                for e in extract_line(line):
                    la = find_assets(line)
                    order = la + [a for a in cands if a not in la]
                    a, lv, p0 = assign(e["level"], order, p.time)
                    recs.append(dict(post_id=str(p.post_id), mblogid=p.mblogid, avail_time=p.time, src=src, pid=pid,
                                     claimed_date=claimed, asset=a, level_raw=e["level"], level=lv, p0=p0,
                                     kind=e["kind"], ratio=e.get("ratio"), claim=e["claim"], line=e["line"],
                                     rt_paid=p.rt_paid, edit_count=p.edit_count))
    df = pd.DataFrame(recs)
    out = HERE / "data" / "levels.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    return df


if __name__ == "__main__":
    df = main()
    print("抽取行", len(df), "可归属标的", df.asset.notna().sum())
    ok = df[df.asset.notna()]
    print(ok.groupby(["src", "claim"]).size())
    print(ok[~ok.claim].kind.value_counts())
    print(ok[~ok.claim].asset.value_counts().head(20))
    print(df[df.asset.isna()].line.head(15).to_string())
