#!/usr/bin/env python3
"""arXiv 检索 / 查看 / 下载客户端 (literature-arxiv skill 专用)。

为什么是一个 deterministic 脚本而不是让 LLM 手解析:
arXiv 返回 Atom XML, 字段嵌套且带命名空间, 逐行肉眼解析既慢又易错。
按 P1 (LLM 不直接做计算), 把"抓取 + 解析 + 落 catalog + 下载正文"全部
收敛到这里, skill 只负责判断 (查什么 / 留哪些 / 入不入池)。

网络层与解析层刻意拆开:
- `fetch_feed()` / `fetch_pdf()` 负责 HTTP (依赖外网, 跑在研究员本机)
- `parse_feed()` 是纯函数 (吃 XML 字符串吐 dict 列表), 可离线用 fixture 测

arXiv API 约定 (务必遵守, 否则会被封):
- 必须带描述性 User-Agent, 默认 python-urllib UA 会被 403
- 礼貌限速: 连续请求间隔 >= 3 秒 (本脚本 search 单次单请求, download / harvest 自带 sleep)
- 端点 http://export.arxiv.org/api/query, 返回 Atom 1.0 feed

★ 检索接口被拦时的兜底 (2026-12-02 实测): export.arxiv.org/api/query 自 2026-12-01 前后对美国代理出口、
阿里云、上海移动家宽三条线路一律返回防火墙 403 (同域名首页 / 摘要页仍 200, 状态页显示正常, 其他开源项目
同日也报同样的 403), 不是本机配置问题, 换代理无效。被拦 (403/406) 时自动改走 arXiv 官方 OAI-PMH 接口
(https://oaipmh.arxiv.org/oai, metadataPrefix=arXivRaw):
- view / download: GetRecord 按编号取单篇元数据; PDF 仍从 arxiv.org/pdf 下载 (robots 允许)
- search: 按分类把元数据增量收割到 .data/literature/mirror/arxiv/<集合>.parquet, 本地按关键词检索;
  命中结果照旧写 catalog + triage。镜像只覆盖收割过的集合与时间段, 输出会标注覆盖范围
- 不做的事: 不抓 arxiv.org/search (robots 禁止), 不伪装浏览器身份绕过拦截

CLI:
    python arxiv_client.py search --query "momentum" --category q-fin --max-results 20 [--no-triage] [--json]
                                  [--source auto|api|mirror]
    python arxiv_client.py view   --id 2401.12345 [--json]
    python arxiv_client.py download --id 2401.12345 [--json]
    python arxiv_client.py harvest --set cs.LG --from 2024-01-01      # 预先收割本地镜像 (分类名或 OAI 集合名)

离线测试:
    python arxiv_client.py search --query x --fixture sample_feed.xml --no-triage --json
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# AQH 项目根: agent/skills/literature/literature-arxiv/scripts/arxiv_client.py -> parents[5]
_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_LIT_ROOT = _PROJECT_ROOT / ".data" / "literature"
_CATALOG_DIR = _LIT_ROOT / "catalog" / "arxiv"
_DOCS_DIR = _LIT_ROOT / "docs" / "arxiv"
# OAI-PMH 本地镜像: 不放 catalog/arxiv/ (UnifiedCatalog 会把那里的 parquet 全当检索命中展示)
_MIRROR_DIR = _LIT_ROOT / "mirror" / "arxiv"
_MIRROR_STATE = _MIRROR_DIR / "state.json"

_API = "http://export.arxiv.org/api/query"
_OAI = "https://oaipmh.arxiv.org/oai"
_USER_AGENT = "AlchemistQuantHub-literature/1.0 (https://github.com/; mailto:panyue005@gmail.com)"
_NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
_OAI_NS = {"o": "http://www.openarchives.org/OAI/2.0/", "r": "http://arxiv.org/OAI/arXivRaw/"}
_BLOCKED_CODES = (403, 406)        # 检索接口被拦 → 走 OAI-PMH 兜底
_OAI_PAUSE = 3.0                   # arXiv 旧版接口 (含 OAI-PMH) 限速: 每 3 秒 1 次、单连接
_MIRROR_DEFAULT_FROM = {"q-fin": "2007-01-01"}   # q-fin 全量小 (数万篇); 其余大集合默认只收近两年
_MIRROR_DEFAULT_FROM_OTHER = "2024-01-01"
_SET_ARCHIVES = ("cs", "stat", "math", "econ", "eess", "q-bio")

# q-fin 全部子分类 (用户给 --category q-fin 时展开为 OR)
_QFIN_CATS = [
    "q-fin.CP", "q-fin.EC", "q-fin.GN", "q-fin.MF",
    "q-fin.PM", "q-fin.PR", "q-fin.RM", "q-fin.ST", "q-fin.TR",
]


# ---------------------------------------------------------------- 解析层 (纯函数)

def _strip_version(arxiv_id: str) -> str:
    """2401.12345v2 -> 2401.12345 (作为稳定 doc_id)。"""
    return re.sub(r"v\d+$", "", arxiv_id)


def _text(el: ET.Element | None) -> str:
    return re.sub(r"\s+", " ", el.text).strip() if el is not None and el.text else ""


def parse_feed(xml_str: str) -> list[dict[str, Any]]:
    """Atom feed 字符串 -> 论文 dict 列表 (纯函数, 可离线测)。"""
    root = ET.fromstring(xml_str)
    papers: list[dict[str, Any]] = []
    for entry in root.findall("a:entry", _NS):
        raw_id = _text(entry.find("a:id", _NS))  # http://arxiv.org/abs/2401.12345v2
        short = raw_id.rsplit("/abs/", 1)[-1] if "/abs/" in raw_id else raw_id
        doc_id = _strip_version(short)

        published = _text(entry.find("a:published", _NS))  # 2024-01-22T18:00:00Z
        updated = _text(entry.find("a:updated", _NS))
        pub_ymd = published[:10].replace("-", "") if published else ""

        authors = [_text(a.find("a:name", _NS)) for a in entry.findall("a:author", _NS)]
        authors = [x for x in authors if x]

        prim = entry.find("arxiv:primary_category", _NS)
        primary_category = prim.get("term") if prim is not None else ""
        categories = [c.get("term") for c in entry.findall("a:category", _NS) if c.get("term")]

        pdf_url = ""
        for link in entry.findall("a:link", _NS):
            if link.get("title") == "pdf":
                pdf_url = link.get("href", "")
                break
        if not pdf_url and short:
            pdf_url = f"http://arxiv.org/pdf/{short}"

        doi_el = entry.find("arxiv:doi", _NS)
        comment_el = entry.find("arxiv:comment", _NS)

        papers.append({
            "arxiv_id": doc_id,
            "version_id": short,
            "title": _text(entry.find("a:title", _NS)),
            "authors": ", ".join(authors),
            "abstract": _text(entry.find("a:summary", _NS)),
            "primary_category": primary_category,
            "categories": ", ".join(categories),
            "published": pub_ymd,
            "updated": updated[:10].replace("-", "") if updated else "",
            "pdf_url": pdf_url,
            "doi": _text(doi_el),
            "comment": _text(comment_el),
        })
    return papers


def _oai_date(s: str) -> str:
    """arXivRaw 版本日期 'Tue, 03 Feb 2026 11:16:43 GMT' -> '20260203'。"""
    s = re.sub(r"\s+", " ", s or "").strip()
    try:
        return datetime.strptime(s, "%a, %d %b %Y %H:%M:%S %Z").strftime("%Y%m%d")
    except ValueError:
        return ""


def parse_oai_raw(xml_str: str) -> tuple[list[dict[str, Any]], str]:
    """OAI-PMH (metadataPrefix=arXivRaw) 响应 -> (论文 dict 列表, resumptionToken) (纯函数)。

    字段与 parse_feed 一致: published = v1 提交日, updated = 最新版本日, version_id = 编号 + 最新版本号,
    primary_category = categories 的第一个。已删除记录跳过; 无匹配 / 编号不存在返回空列表。
    """
    root = ET.fromstring(xml_str)
    err = root.find("o:error", _OAI_NS)
    if err is not None:
        code = err.get("code", "")
        if code in ("noRecordsMatch", "idDoesNotExist"):
            return [], ""
        raise RuntimeError(f"OAI-PMH 错误 {code}: {_text(err)}")
    papers: list[dict[str, Any]] = []
    for rec in root.iter(f"{{{_OAI_NS['o']}}}record"):
        header = rec.find("o:header", _OAI_NS)
        if header is not None and header.get("status") == "deleted":
            continue
        meta = rec.find("o:metadata/r:arXivRaw", _OAI_NS)
        if meta is None:
            continue
        aid = _text(meta.find("r:id", _OAI_NS))
        versions = meta.findall("r:version", _OAI_NS)
        last_tag = versions[-1].get("version", "") if versions else ""
        version_id = f"{aid}{last_tag}"
        cats = _text(meta.find("r:categories", _OAI_NS)).split()
        papers.append({
            "arxiv_id": _strip_version(aid),
            "version_id": version_id,
            "title": _text(meta.find("r:title", _OAI_NS)),
            "authors": _text(meta.find("r:authors", _OAI_NS)),
            "abstract": _text(meta.find("r:abstract", _OAI_NS)),
            "primary_category": cats[0] if cats else "",
            "categories": ", ".join(cats),
            "published": _oai_date(_text(versions[0].find("r:date", _OAI_NS))) if versions else "",
            "updated": _oai_date(_text(versions[-1].find("r:date", _OAI_NS))) if versions else "",
            "pdf_url": f"http://arxiv.org/pdf/{version_id}",
            "doi": _text(meta.find("r:doi", _OAI_NS)),
            "comment": _text(meta.find("r:comments", _OAI_NS)),
        })
    tok = root.find(".//o:resumptionToken", _OAI_NS)
    return papers, (tok.text or "").strip() if tok is not None else ""


def _norm_text(s: str) -> str:
    """本地检索归一: 小写、连字符/斜杠当空格、压空白 ('Multi-Horizon' 与 'multi horizon' 等价)。"""
    return re.sub(r"\s+", " ", re.sub(r"[-_/]", " ", (s or "").lower())).strip()


def _expand_cats(category: str | None) -> list[str]:
    """--category 取值 -> 分类列表 (q-fin 展开为全部子类)。"""
    if not category:
        return []
    out: list[str] = []
    for c in (x.strip() for x in category.split(",")):
        if not c:
            continue
        out.extend(_QFIN_CATS if c.lower() in ("q-fin", "qfin") else [c])
    return out


def _cat_to_set(cat: str) -> str:
    """分类 -> OAI-PMH 集合名: q-fin.* 一律收整个 q-fin (小); cs.LG -> cs:cs:LG; 已是集合名原样返回。"""
    c = cat.strip()
    if ":" in c:
        return c
    if c.lower() in ("q-fin", "qfin") or c.startswith("q-fin."):
        return "q-fin"
    if "." in c:
        arch, sub = c.split(".", 1)
        if arch in _SET_ARCHIVES:
            return f"{arch}:{arch}:{sub}"
    elif c in _SET_ARCHIVES:
        return c
    raise ValueError(f"分类 {c} 无法自动映射到 OAI 集合; 用 harvest --set <集合名> 指定 (集合名见 {_OAI}?verb=ListSets)")


def search_papers_local(papers: list[dict], query: str | None, category: str | None,
                        max_results: int, date_start: str | None = None) -> list[dict]:
    """在镜像记录上做与检索接口同语义的过滤: 关键词按短语匹配标题+摘要, 分类取交集, 按提交日倒序 (纯函数)。"""
    cats = set(_expand_cats(category))
    phrase = _norm_text(query) if query else ""
    ds = date_start.replace("-", "") if date_start else ""
    hits = []
    for p in papers:
        if cats and not cats & {c.strip() for c in str(p.get("categories", "")).split(",")}:
            continue
        if phrase and phrase not in _norm_text(f"{p.get('title', '')} {p.get('abstract', '')}"):
            continue
        if ds and str(p.get("published", "")) < ds:
            continue
        hits.append(p)
    hits.sort(key=lambda p: str(p.get("published", "")), reverse=True)
    return hits[:max_results]


# ---------------------------------------------------------------- 网络层

def _build_search_query(query: str | None, category: str | None) -> str:
    """拼 arXiv search_query 语法 (all:<kw> AND (cat:.. OR cat:..))。"""
    parts: list[str] = []
    if query:
        # 多词作为短语 (all 字段), 含空格用引号
        q = query.strip()
        parts.append(f'all:"{q}"' if " " in q else f"all:{q}")
    cats = _expand_cats(category)
    if cats:
        cat_clause = " OR ".join(f"cat:{c}" for c in cats)
        parts.append(f"({cat_clause})" if len(cats) > 1 else cat_clause)
    return " AND ".join(parts) if parts else "all:*"


def _api_blocked(e: Exception) -> bool:
    return isinstance(e, urllib.error.HTTPError) and e.code in _BLOCKED_CODES


def fetch_oai(params: dict, retries: int = 5) -> str:
    """请求 OAI-PMH; 503 (流控) 按 Retry-After 等待后重试。"""
    url = f"{_OAI}?{urllib.parse.urlencode(params)}"
    for i in range(retries):
        req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                return resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code != 503 or i == retries - 1:
                raise
            wait = e.headers.get("Retry-After") or "10"
            time.sleep(min(max(float(wait) if wait.isdigit() else 10.0, _OAI_PAUSE), 120.0))
    raise RuntimeError("unreachable")


def fetch_record_oai(arxiv_id: str) -> list[dict]:
    """OAI-PMH GetRecord 取单篇 (检索接口被拦时 view / download 的兜底)。"""
    xml = fetch_oai({"verb": "GetRecord", "identifier": f"oai:arXiv.org:{_strip_version(arxiv_id)}",
                     "metadataPrefix": "arXivRaw"})
    return parse_oai_raw(xml)[0]


def fetch_feed(query: str | None, category: str | None, max_results: int,
               date_start: str | None = None) -> str:
    """请求 arXiv API, 返回原始 Atom XML 字符串。"""
    search_query = _build_search_query(query, category)
    params = {
        "search_query": search_query,
        "start": "0",
        "max_results": str(max_results),
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    url = f"{_API}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def fetch_by_ids(ids: list[str]) -> str:
    """按 id_list 精确取若干篇 (view 用)。"""
    params = {"id_list": ",".join(ids), "max_results": str(len(ids))}
    url = f"{_API}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def fetch_pdf(version_id: str, dest: Path) -> None:
    """下载 PDF 到 dest。"""
    url = f"http://arxiv.org/pdf/{version_id}"
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as fh:
        fh.write(resp.read())


# ---------------------------------------------------------------- catalog 落地

def _post_filter_date(papers: list[dict], date_start: str | None) -> list[dict]:
    if not date_start:
        return papers
    ds = date_start.replace("-", "")
    return [p for p in papers if p.get("published", "") >= ds]


def write_catalog(papers: list[dict], query_label: str) -> int:
    """合并写入 .data/literature/catalog/arxiv/<year>.parquet, 按 arxiv_id 去重。

    返回本次新增条数。无 pandas 时抛错 (生产环境 .venv 必有 pandas)。
    """
    import pandas as pd

    _CATALOG_DIR.mkdir(parents=True, exist_ok=True)
    fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for p in papers:
        r = dict(p)
        r["fetched_at"] = fetched_at
        r["query"] = query_label
        rows.append(r)
    new_df = pd.DataFrame(rows)
    if new_df.empty:
        return 0

    # 按 published 年份分文件 (对齐 gangtise <year>.parquet 布局)
    added = 0
    for year, grp in new_df.groupby(new_df["published"].str.slice(0, 4)):
        year = year or "unknown"
        path = _CATALOG_DIR / f"{year}.parquet"
        if path.exists():
            old = pd.read_parquet(path)
            before = set(old["arxiv_id"]) if "arxiv_id" in old else set()
            merged = pd.concat([old, grp], ignore_index=True)
            merged = merged.drop_duplicates(subset=["arxiv_id"], keep="first")
            added += len(set(merged["arxiv_id"]) - before)
        else:
            merged = grp.drop_duplicates(subset=["arxiv_id"], keep="first")
            added += len(merged)
        merged.to_parquet(path, index=False)
    return added


def add_papers_to_triage(papers: list[dict], query_label: str) -> int:
    """把论文写进 triage 池 (复用 domain PoolManager)。返回新增条数。"""
    sys.path.insert(0, str(_PROJECT_ROOT))
    from agent.skills.literature.literature import PoolManager  # noqa: E402

    pm = PoolManager()
    existing = {pm.find_doc_pool(p["arxiv_id"]) for p in papers}
    before = pm.get_stats()["triage_count"]
    for p in papers:
        if pm.find_doc_pool(p["arxiv_id"]) is not None:
            continue  # 任意池已有 -> 跳过
        pm.add_to_triage(
            doc_id=p["arxiv_id"], source="arxiv", title=p["title"],
            screened_by="agent", screen_reason=f"arxiv search: {query_label}",
            priority="normal",
        )
    return pm.get_stats()["triage_count"] - before


# ---------------------------------------------------------------- OAI-PMH 本地镜像

def _load_mirror_state() -> dict:
    return json.loads(_MIRROR_STATE.read_text(encoding="utf-8")) if _MIRROR_STATE.exists() else {}


def _mirror_path(set_spec: str) -> Path:
    return _MIRROR_DIR / f"{set_spec.replace(':', '_')}.parquet"


def _write_mirror(set_spec: str, papers: list[dict]) -> int:
    """合并写镜像 (新记录优先, 按 arxiv_id 去重), 先写临时文件再改名。返回镜像总条数。"""
    import pandas as pd

    _MIRROR_DIR.mkdir(parents=True, exist_ok=True)
    path = _mirror_path(set_spec)
    new = pd.DataFrame(papers)
    old = pd.read_parquet(path) if path.exists() else pd.DataFrame()
    merged = pd.concat([new, old], ignore_index=True)
    if not merged.empty:
        merged = merged.drop_duplicates(subset=["arxiv_id"], keep="first")
    tmp = path.with_suffix(".parquet.tmp")
    merged.to_parquet(tmp, index=False)
    tmp.replace(path)
    return len(merged)


def harvest_set(set_spec: str, from_date: str, until: str | None = None, checkpoint_pages: int = 20) -> dict:
    """OAI-PMH ListRecords 增量收割一个集合到本地镜像 (按记录最后修改日期 from/until)。

    每 checkpoint_pages 页落一次盘; 中断后用同一 from 重跑即可 (按 arxiv_id 去重, 幂等)。
    state.json 只在整段收割完成后更新 harvested_until。
    """
    params: dict = {"verb": "ListRecords", "set": set_spec, "from": from_date, "metadataPrefix": "arXivRaw"}
    if until:
        params["until"] = until
    buf: list[dict] = []
    pages = total_new = 0
    total = 0
    while True:
        if pages:
            time.sleep(_OAI_PAUSE)
        batch, token = parse_oai_raw(fetch_oai(params))
        pages += 1
        buf.extend(batch)
        total_new += len(batch)
        print(f"[harvest {set_spec}] 第 {pages} 页 +{len(batch)} (累计 {total_new})", file=sys.stderr, flush=True)
        if buf and (not token or pages % checkpoint_pages == 0):
            total = _write_mirror(set_spec, buf)
            buf = []
        if not token:
            break
        params = {"verb": "ListRecords", "resumptionToken": token}
    state = _load_mirror_state()
    prev = state.get(set_spec, {})
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    state[set_spec] = {
        "from": min(prev.get("from", from_date), from_date),
        "harvested_until": until or today,
        "records": total or (len(_read_mirror([set_spec])) if _mirror_path(set_spec).exists() else 0),
    }
    _MIRROR_DIR.mkdir(parents=True, exist_ok=True)
    _MIRROR_STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"set": set_spec, "pages": pages, "fetched": total_new, **state[set_spec]}


def _read_mirror(sets: list[str]) -> list[dict]:
    import pandas as pd

    frames = [pd.read_parquet(_mirror_path(s)) for s in sets if _mirror_path(s).exists()]
    if not frames:
        return []
    df = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["arxiv_id"], keep="first")
    return df.to_dict("records")


def search_mirror(query: str | None, category: str | None, max_results: int,
                  date_start: str | None = None, refresh: bool = True) -> tuple[list[dict], dict]:
    """检索接口被拦时的检索: 先把所需集合增量收割到今天, 再在本地镜像上检索。返回 (命中, 覆盖范围)。"""
    state = _load_mirror_state()
    cats = _expand_cats(category)
    sets = sorted({_cat_to_set(c) for c in cats}) if cats else sorted(state)
    if not sets:
        raise RuntimeError("本地镜像为空且未指定分类: 先 harvest --set <分类> --from <日期>")
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for i, s in enumerate(sets):
        if not refresh:
            break
        st = state.get(s)
        if st and st.get("harvested_until", "") >= today:
            continue
        start = st["harvested_until"] if st else _MIRROR_DEFAULT_FROM.get(s, _MIRROR_DEFAULT_FROM_OTHER)
        if i:
            time.sleep(_OAI_PAUSE)
        harvest_set(s, start)
    state = _load_mirror_state()
    coverage = {s: {k: state.get(s, {}).get(k) for k in ("from", "harvested_until", "records")} for s in sets}
    return search_papers_local(_read_mirror(sets), query, category, max_results, date_start), coverage


def extract_pdf_text(pdf_path: Path, md_path: Path, meta: dict) -> None:
    """pdftotext 抽正文 + frontmatter 写 .md (对齐 docs/<source>/ 布局)。"""
    md_path.parent.mkdir(parents=True, exist_ok=True)
    body = ""
    try:
        out = subprocess.run(
            ["pdftotext", "-layout", str(pdf_path), "-"],
            capture_output=True, timeout=120,
        )
        body = out.stdout.decode("utf-8", "ignore")
    except Exception as e:  # noqa: BLE001
        body = f"[pdftotext 失败: {e}]"
    fm = [
        "---",
        f"arxiv_id: {meta.get('arxiv_id', '')}",
        f"title: {meta.get('title', '')}",
        f"authors: {meta.get('authors', '')}",
        f"primary_category: {meta.get('primary_category', '')}",
        f"published: {meta.get('published', '')}",
        f"pdf_url: {meta.get('pdf_url', '')}",
        "---",
        "",
    ]
    md_path.write_text("\n".join(fm) + body, encoding="utf-8")


# ---------------------------------------------------------------- CLI 动作

def cmd_search(args) -> dict:
    source, coverage = "api", None
    if args.fixture:
        papers = parse_feed(Path(args.fixture).read_text(encoding="utf-8"))
    else:
        papers = None
        if args.source in ("auto", "api"):
            try:
                papers = parse_feed(fetch_feed(args.query, args.category, args.max_results, args.date_start))
            except urllib.error.HTTPError as e:
                if not (_api_blocked(e) and args.source == "auto"):
                    raise
                print(f"[arxiv] 检索接口返回 {e.code} (被 arXiv 防火墙拦截), 改用 OAI-PMH 本地镜像检索",
                      file=sys.stderr)
        if papers is None:
            papers, coverage = search_mirror(args.query, args.category, args.max_results, args.date_start)
            source = "oai_mirror"
    papers = _post_filter_date(papers, args.date_start)
    query_label = (args.query or "") + (f" [{args.category}]" if args.category else "")
    catalog_added = write_catalog(papers, query_label.strip())
    triage_added = 0
    if not args.no_triage:
        triage_added = add_papers_to_triage(papers, query_label.strip())
    return {
        "action": "search", "query": query_label.strip(), "source": source,
        "mirror_coverage": coverage,
        "found": len(papers), "catalog_added": catalog_added,
        "triage_added": triage_added,
        "papers": papers,
    }


def _lookup_by_id(arxiv_id: str) -> tuple[list[dict], str]:
    """按编号取元数据: 先走检索接口, 被拦时改走 OAI-PMH GetRecord。返回 (论文列表, 来源)。"""
    try:
        return parse_feed(fetch_by_ids([arxiv_id])), "api"
    except urllib.error.HTTPError as e:
        if not _api_blocked(e):
            raise
    time.sleep(_OAI_PAUSE)
    return fetch_record_oai(arxiv_id), "oai"


def cmd_view(args) -> dict:
    if args.fixture:
        papers, source = parse_feed(Path(args.fixture).read_text(encoding="utf-8")), "fixture"
    else:
        papers, source = _lookup_by_id(args.id)
    return {"action": "view", "id": args.id, "source": source, "papers": papers}


def cmd_harvest(args) -> dict:
    set_spec = _cat_to_set(args.set)
    start = args.from_date or _load_mirror_state().get(set_spec, {}).get("harvested_until") \
        or _MIRROR_DEFAULT_FROM.get(set_spec, _MIRROR_DEFAULT_FROM_OTHER)
    return {"action": "harvest", **harvest_set(set_spec, start, args.until)}


def cmd_download(args) -> dict:
    papers, _ = _lookup_by_id(args.id)
    if not papers:
        return {"action": "download", "id": args.id, "error": "未找到该 arxiv id"}
    p = papers[0]
    pdf_path = _DOCS_DIR / f"{p['arxiv_id']}.pdf"
    md_path = _DOCS_DIR / f"{p['arxiv_id']}.md"
    fetch_pdf(p["version_id"], pdf_path)
    time.sleep(3)  # arXiv 礼貌限速
    extract_pdf_text(pdf_path, md_path, p)
    return {
        "action": "download", "id": p["arxiv_id"],
        "pdf_path": str(pdf_path.relative_to(_PROJECT_ROOT)),
        "md_path": str(md_path.relative_to(_PROJECT_ROOT)),
        "title": p["title"],
    }


def _print(result: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    act = result.get("action")
    if act == "search":
        print(f"arXiv 检索: {result['query']}")
        if result.get("source") == "oai_mirror":
            cov = "; ".join(f"{s} {c['from']}~{c['harvested_until']} 共 {c['records']} 篇"
                            for s, c in (result.get("mirror_coverage") or {}).items())
            print(f"来源: OAI-PMH 本地镜像 (检索接口被拦), 覆盖 {cov}")
        print(f"命中 {result['found']} 篇 | catalog 新增 {result['catalog_added']} | triage 新增 {result['triage_added']}")
        for i, p in enumerate(result["papers"][:10], 1):
            print(f"\n[{i}] {p['arxiv_id']} ({p['primary_category']}, {p['published']})")
            print(f"    {p['title']}")
            print(f"    {p['authors'][:80]}")
    elif act == "view":
        for p in result["papers"]:
            print(f"{p['arxiv_id']} ({p['primary_category']}, {p['published']})")
            print(f"标题: {p['title']}")
            print(f"作者: {p['authors']}")
            print(f"分类: {p['categories']}")
            print(f"摘要: {p['abstract']}")
            print(f"PDF : {p['pdf_url']}")
    elif act == "download":
        if result.get("error"):
            print("下载失败:", result["error"])
        else:
            print(f"已下载 {result['id']}: {result['title']}")
            print(f"  PDF: {result['pdf_path']}")
            print(f"  正文: {result['md_path']}")
    elif act == "harvest":
        print(f"已收割 {result['set']}: {result['pages']} 页 {result['fetched']} 条, "
              f"镜像覆盖 {result['from']} ~ {result['harvested_until']} 共 {result['records']} 篇")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="arXiv 检索/查看/下载")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("search", help="检索并落 catalog + 入 triage")
    s.add_argument("--query", help="关键词 (all 字段)")
    s.add_argument("--category", default="q-fin", help="分类, 默认 q-fin (全子类); 可逗号多值如 cs.LG,stat.ML")
    s.add_argument("--date-start", help="起始日期 YYYY-MM-DD, 客户端后过滤")
    s.add_argument("--max-results", type=int, default=20)
    s.add_argument("--no-triage", action="store_true", help="只落 catalog, 不入 triage")
    s.add_argument("--fixture", help="离线测试: 读本地 XML 代替网络")
    s.add_argument("--source", choices=("auto", "api", "mirror"), default="auto",
                   help="auto=检索接口被拦 (403/406) 时改用 OAI-PMH 本地镜像; mirror=直接用镜像")
    s.add_argument("--json", action="store_true")

    v = sub.add_parser("view", help="按 id 查看元数据 + 摘要")
    v.add_argument("--id", required=True)
    v.add_argument("--fixture", help="离线测试: 读本地 XML")
    v.add_argument("--json", action="store_true")

    d = sub.add_parser("download", help="按 id 下载 PDF + 抽正文")
    d.add_argument("--id", required=True)
    d.add_argument("--json", action="store_true")

    h = sub.add_parser("harvest", help="OAI-PMH 增量收割一个分类到本地镜像 (.data/literature/mirror/arxiv/)")
    h.add_argument("--set", required=True, help="分类 (q-fin / cs.LG / stat.ML) 或 OAI 集合名 (cs:cs:LG)")
    h.add_argument("--from", dest="from_date", help="起始日期 YYYY-MM-DD (按记录最后修改日); 缺省接上次收割日")
    h.add_argument("--until", help="截止日期 YYYY-MM-DD (可选)")
    h.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "search":
        result = cmd_search(args)
    elif args.cmd == "view":
        result = cmd_view(args)
    elif args.cmd == "harvest":
        result = cmd_harvest(args)
    else:
        result = cmd_download(args)
    _print(result, getattr(args, "json", False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
