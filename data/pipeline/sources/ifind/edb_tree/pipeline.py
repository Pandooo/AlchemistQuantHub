"""iFinD EDB 指标树 Pipeline。

通过 Chrome CDP + get_zb_node BFF API 递归获取 EDB 完整指标分类树。
增量模式: 以二级节点为粒度保存到磁盘，中断/限流后重启自动跳过已完成部分。

前置条件: Chrome 已通过 browse_ifind.py 启动并登录 iFinD。

缓存: .cache/ifind/edb_tree/
  ├── {dir_name}.json        各根分类的指标树 (如 china_macro.json)
  └── README.md              自动生成的缓存状态和探索指南
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
import websockets
import yaml

logger = logging.getLogger(__name__)

_DIR = Path(__file__).resolve().parent
_CONFIG_PATH = _DIR / "config.yaml"


class RateLimitError(Exception):
    """BFF API 429 限流，触发快速保存退出。"""


def _load_config() -> dict[str, Any]:
    with open(_CONFIG_PATH) as f:
        return yaml.safe_load(f)


class EdbTreePipeline:
    """EDB 指标树 pipeline — 递归抓取并缓存完整指标分类树。"""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.cfg = config or _load_config()
        self._rate_limited = False
        self._interrupted = False

    @property
    def _should_stop(self) -> bool:
        return self._rate_limited or self._interrupted

    @property
    def cache_dir(self) -> Path:
        from data.pipeline.base.cache_path import IFIND_CACHE
        d = IFIND_CACHE / self.cfg["datasets"]["tree"]["cache_dir"]
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def readme_path(self) -> Path:
        return self.cache_dir / "README.md"

    def _cat_info(self, cat_id: str) -> dict:
        """获取分类配置信息 {name, dir_name}。"""
        info = self.cfg.get("root_categories", {}).get(cat_id, {})
        if isinstance(info, str):
            # 兼容旧格式 {id: name}
            return {"name": info, "dir_name": cat_id}
        return info

    def _json_path(self, cat_id: str) -> Path:
        """JSON 缓存文件路径: {dir_name}.json。"""
        return self.cache_dir / f"{self._cat_info(cat_id)['dir_name']}.json"

    # ── CDP 连接 ──

    def _get_ws_url(self) -> str:
        """获取 Chrome CDP WebSocket URL，绕过代理。"""
        cdp_url = self.cfg.get("cdp_url", "http://localhost:9222")
        saved_http = os.environ.pop("http_proxy", None)
        saved_https = os.environ.pop("https_proxy", None)
        os.environ["NO_PROXY"] = "localhost,127.0.0.1"
        try:
            pages = requests.get(f"{cdp_url}/json", timeout=5).json()
            if pages:
                return pages[0]["webSocketDebuggerUrl"]
            raise RuntimeError("No CDP pages found")
        except requests.exceptions.ConnectionError:
            raise RuntimeError(
                "无法连接到 Chrome CDP。请先运行:\n"
                "  .venv/bin/python3 skills/ifind/scripts/browse_ifind.py launch-chrome"
            )
        finally:
            if saved_http:
                os.environ["http_proxy"] = saved_http
            if saved_https:
                os.environ["https_proxy"] = saved_https

    # ── BFF API 调用 ──

    async def _fetch_zb_node(self, ws, p_id: str, _retry: int = 0) -> list[dict]:
        """调用 get_zb_node BFF API 获取子节点列表。遇 429 自动重试。"""
        bff_url = self.cfg.get(
            "bff_url",
            "https://quantapi.10jqka.com.cn/quantapigw/macro_service/edb_web/get_zb_node",
        )
        body_json = json.dumps({"p_id": p_id})
        js = f"""
        (async () => {{
            const resp = await fetch('{bff_url}', {{
                method: 'POST',
                credentials: 'include',
                headers: {{'Content-Type': 'application/json'}},
                body: '{body_json}'
            }});
            const text = await resp.text();
            return JSON.stringify({{status: resp.status, body: text}});
        }})()
        """
        msg_id = int(time.time() * 1000) % 100000
        await ws.send(json.dumps({
            "id": msg_id,
            "method": "Runtime.evaluate",
            "params": {"expression": js, "awaitPromise": True},
        }))
        while True:
            resp = json.loads(await ws.recv())
            if resp.get("id") == msg_id:
                raw = resp.get("result", {}).get("result", {}).get("value", "")
                if not raw:
                    return []

                envelope = json.loads(raw)
                status = envelope.get("status", 200)
                text = envelope.get("body", "")

                # 429 限流 — 快速重试后标记限流 (不阻塞，保存已有进度)
                if status == 429:
                    max_429_retries = self.cfg.get("max_429_retries", 1)
                    if _retry >= max_429_retries:
                        logger.error(
                            "p_id=%s: 429 限流，已重试 %d 次，标记限流并保存进度",
                            p_id, _retry,
                        )
                        self._rate_limited = True
                        raise RateLimitError(f"429 at p_id={p_id}")
                    wait = 10 * (2 ** _retry)  # 10s → 20s
                    logger.warning("p_id=%s: 429 限流，等待 %ds 后重试 (%d/%d)", p_id, wait, _retry + 1, max_429_retries)
                    await asyncio.sleep(wait)
                    return await self._fetch_zb_node(ws, p_id, _retry + 1)

                if not text:
                    return []
                outer = json.loads(text)
                data_str = outer.get("data", "")
                if isinstance(data_str, str) and data_str:
                    inner = json.loads(data_str)
                    data = inner.get("data", [])
                    if data and isinstance(data, list) and data[0].get("nodes"):
                        return data[0]["nodes"]
                return []

    # ── 递归树遍历 ──

    async def _explore_tree(
        self, ws, p_id: str, depth: int = 0, max_depth: int = 10,
    ) -> list[dict]:
        """递归探索 EDB 指标树，返回嵌套结构。

        - 单节点失败: 标记 _error 并继续
        - RateLimitError: 向上传播，由 _fetch_category 保存进度
        """
        if depth > max_depth:
            return []
        if self._should_stop:
            raise RateLimitError("Pipeline stopped (rate-limited or interrupted)")

        try:
            nodes = await self._fetch_zb_node(ws, p_id)
        except RateLimitError:
            raise  # 向上传播，触发保存
        except Exception as e:
            logger.error("%s❌ 获取子节点失败 (p_id=%s): %s", "  " * depth, p_id, e)
            return []
        if not nodes:
            return []

        result = []
        for node in nodes:
            if self._should_stop:
                raise RateLimitError("Pipeline stopped mid-exploration")

            node_type = node.get("type", 0)
            entry: dict[str, Any] = {
                "id": node.get("id", ""),
                "name": node.get("name", ""),
                "type": node_type,
            }

            if node_type == 2:
                # 叶子指标
                entry.update({
                    "code": node.get("displayid", ""),
                    "frequency": node.get("frequency", ""),
                    "unit": node.get("unit", ""),
                    "datasource": node.get("datasource", ""),
                    "country": node.get("country", ""),
                    "datebegin": node.get("datebegin", ""),
                    "dateend": node.get("dateend", ""),
                    "rtime": node.get("rtime", ""),
                    "pathName": node.get("pathName", ""),
                })
                logger.debug("  %s%s → %s", "  " * depth, entry["name"], entry["code"])
            elif node_type == 1:
                # 文件夹 — 递归 (带兜底)
                logger.info("%s📁 %s (id=%s)", "  " * depth, entry["name"], entry["id"])
                try:
                    children = await self._explore_tree(
                        ws, str(entry["id"]), depth + 1, max_depth,
                    )
                    entry["children"] = children
                    if not children:
                        entry["_verified_empty"] = True
                except RateLimitError:
                    raise  # 向上传播
                except Exception as e:
                    logger.error(
                        "%s❌ 递归探索失败: %s (id=%s) — %s",
                        "  " * depth, entry["name"], entry["id"], e,
                    )
                    entry["children"] = []
                    entry["_error"] = str(e)
                delay = self.cfg.get("request_delay", 0.05)
                await asyncio.sleep(delay)

            result.append(entry)

        return result

    def _count_tree(self, nodes: list[dict]) -> tuple[int, int]:
        """统计树中的文件夹数和叶子指标数。"""
        folders = 0
        leaves = 0
        for node in nodes:
            if node.get("type") == 1:
                folders += 1
                if "children" in node:
                    f, l = self._count_tree(node["children"])
                    folders += f
                    leaves += l
            elif node.get("type") == 2:
                leaves += 1
        return folders, leaves

    def _collect_leaves(self, nodes: list[dict], path: str = "") -> list[dict]:
        """从嵌套树中提取所有叶子指标（扁平列表）。"""
        leaves = []
        for node in nodes:
            current_path = f"{path}/{node['name']}" if path else node["name"]
            if node.get("type") == 2:
                leaf = {k: v for k, v in node.items() if k != "children"}
                leaf["path"] = current_path
                leaves.append(leaf)
            elif node.get("type") == 1 and "children" in node:
                leaves.extend(self._collect_leaves(node["children"], current_path))
        return leaves

    # ── 构建分类数据 ──

    def _build_category_data(
        self, category_id: str, category_name: str, tree: list[dict],
    ) -> dict:
        """构建分类数据字典（含统计）。"""
        folders, leaves = self._count_tree(tree)
        return {
            "category_id": category_id,
            "category_name": category_name,
            "fetch_time": datetime.now().isoformat(),
            "total_folders": folders,
            "total_indicators": leaves,
            "tree": tree,
        }

    def _is_node_complete(self, node: dict) -> bool:
        """判断节点是否已完成抓取。

        - _error 标记 → 未完成
        - 叶子指标 (type=2) → 完成
        - 文件夹 (type=1):
          - _verified_empty → 完成 (API 确认无子节点)
          - children 为空列表且无 _verified_empty → 未完成 (未展开)
          - children 非空 → 递归检查所有子节点
        """
        if node.get("_error"):
            return False
        if node.get("type") == 2:
            return True
        if node.get("type") == 1:
            if node.get("_verified_empty"):
                return True
            children = node.get("children")
            if children is None or len(children) == 0:
                return False
            return all(self._is_node_complete(c) for c in children)
        return False

    # ── 增量抓取单个根分类 ──

    def _extract_leaf_fields(self, node: dict) -> dict:
        """提取叶子指标的标准字段。"""
        return {
            "code": node.get("displayid", ""),
            "frequency": node.get("frequency", ""),
            "unit": node.get("unit", ""),
            "datasource": node.get("datasource", ""),
            "country": node.get("country", ""),
            "datebegin": node.get("datebegin", ""),
            "dateend": node.get("dateend", ""),
            "rtime": node.get("rtime", ""),
            "pathName": node.get("pathName", ""),
        }

    def _emergency_save(
        self, category_id: str, category_name: str,
        tree_ordered: list[dict], reason: str,
    ) -> None:
        """紧急保存: 限流/中断时保存已有进度。"""
        data = self._build_category_data(category_id, category_name, tree_ordered)
        self.save_category(category_id, data)
        f, l = self._count_tree(tree_ordered)
        logger.warning(
            "⚠️ %s — 紧急保存: %d 个一级节点, %d 个文件夹, %d 个指标",
            reason, len(tree_ordered), f, l,
        )

    async def _fetch_category(self, category_id: str, category_name: str) -> dict:
        """增量抓取一个根分类的指标树。

        以二级节点为粒度保存到磁盘：
        - 一级子节点：先获取列表，已完成的跳过
        - 二级子节点：逐个探索，每完成一个立即持久化
        - 报错兜底：任何层级的失败标记 _error 并继续
        - 限流/中断：立即保存已有进度并退出
        """
        ws_url = self._get_ws_url()
        max_depth = self.cfg.get("max_depth", 10)

        # 加载已有进度 — 一级节点级别
        json_path = self._json_path(category_id)
        existing_map: dict[str, dict] = {}
        if json_path.exists():
            with open(json_path, encoding="utf-8") as f:
                saved = json.load(f)
            for node in saved.get("tree", []):
                existing_map[str(node["id"])] = node

        skipped = sum(1 for n in existing_map.values() if self._is_node_complete(n))
        logger.info(
            "开始抓取: %s (id=%s, max_depth=%d, 已缓存 %d 个一级子树, 其中完成 %d)",
            category_name, category_id, max_depth, len(existing_map), skipped,
        )

        async with websockets.connect(ws_url, max_size=10 * 1024 * 1024) as ws:
            # 获取一级子节点列表
            try:
                top_nodes = await self._fetch_zb_node(ws, category_id)
            except RateLimitError:
                logger.error("获取根分类 %s 一级子节点时限流", category_name)
                tree = list(existing_map.values())
                return self._build_category_data(category_id, category_name, tree)
            except Exception as e:
                logger.error("获取根分类 %s 一级子节点失败: %s", category_name, e)
                tree = list(existing_map.values())
                return self._build_category_data(category_id, category_name, tree)

            if not top_nodes:
                logger.warning("根分类 %s 无子节点", category_name)
                tree = list(existing_map.values())
                return self._build_category_data(category_id, category_name, tree)

            total = len(top_nodes)
            tree_ordered: list[dict] = []

            for i, node in enumerate(top_nodes, 1):
                # ── 限流/中断检查 ──
                if self._should_stop:
                    logger.warning("⚠️ 限流/中断，跳过剩余一级节点 (%d/%d)", i, total)
                    self._emergency_save(category_id, category_name, tree_ordered, "限流/中断")
                    break

                node_id = str(node.get("id", ""))
                node_type = node.get("type", 0)
                node_name = node.get("name", "")

                # ── 一级节点已完整缓存 → 复用 ──
                if node_id in existing_map and self._is_node_complete(existing_map[node_id]):
                    tree_ordered.append(existing_map[node_id])
                    logger.info("[%d/%d] 跳过已完成: %s", i, total, node_name)
                    continue

                entry: dict[str, Any] = {
                    "id": node_id,
                    "name": node_name,
                    "type": node_type,
                }

                if node_type == 2:
                    # 叶子
                    entry.update(self._extract_leaf_fields(node))
                elif node_type == 1:
                    # ── 文件夹: 以二级节点为粒度逐个探索 ──
                    logger.info("[%d/%d] 📁 探索一级: %s (id=%s)", i, total, node_name, node_id)

                    try:
                        sub_nodes = await self._fetch_zb_node(ws, node_id)
                    except RateLimitError:
                        logger.warning("[%d/%d] ⚠️ 获取二级节点时限流: %s", i, total, node_name)
                        entry["children"] = []
                        entry["_error"] = "429 rate limited"
                        tree_ordered.append(entry)
                        self._emergency_save(category_id, category_name, tree_ordered, f"限流 at {node_name}")
                        break
                    except Exception as e:
                        logger.error("[%d/%d] ❌ 获取二级节点失败: %s — %s", i, total, node_name, e)
                        if node_id in existing_map:
                            tree_ordered.append(existing_map[node_id])
                        else:
                            entry["children"] = []
                            entry["_error"] = f"获取二级节点失败: {e}"
                            tree_ordered.append(entry)
                        continue

                    # 已有的二级子节点 (用于增量跳过)
                    existing_children_map: dict[str, dict] = {}
                    if node_id in existing_map and "children" in existing_map[node_id]:
                        for child in existing_map[node_id]["children"]:
                            existing_children_map[str(child["id"])] = child

                    children: list[dict] = []
                    sub_total = len(sub_nodes)
                    stopped = False

                    for j, sub_node in enumerate(sub_nodes, 1):
                        if self._should_stop:
                            logger.warning("  ⚠️ 限流/中断，跳过剩余二级节点 (%d/%d)", j, sub_total)
                            stopped = True
                            break

                        sub_id = str(sub_node.get("id", ""))
                        sub_name = sub_node.get("name", "")
                        sub_type = sub_node.get("type", 0)

                        # 已完成的二级节点 → 复用
                        if sub_id in existing_children_map and self._is_node_complete(existing_children_map[sub_id]):
                            children.append(existing_children_map[sub_id])
                            logger.info("  [%d/%d][%d/%d] 跳过已完成: %s", i, total, j, sub_total, sub_name)
                            continue

                        sub_entry: dict[str, Any] = {
                            "id": sub_id,
                            "name": sub_name,
                            "type": sub_type,
                        }

                        try:
                            if sub_type == 2:
                                sub_entry.update(self._extract_leaf_fields(sub_node))
                            elif sub_type == 1:
                                logger.info("  [%d/%d][%d/%d] 📁 探索二级: %s (id=%s)", i, total, j, sub_total, sub_name, sub_id)
                                sub_children = await self._explore_tree(ws, sub_id, depth=2, max_depth=max_depth)
                                sub_entry["children"] = sub_children
                                if not sub_children:
                                    sub_entry["_verified_empty"] = True
                                delay = self.cfg.get("request_delay", 2.0)
                                await asyncio.sleep(delay)
                        except RateLimitError:
                            logger.warning("  [%d/%d][%d/%d] ⚠️ 限流: %s", i, total, j, sub_total, sub_name)
                            if sub_type == 1:
                                sub_entry["children"] = []
                            sub_entry["_error"] = "429 rate limited"
                            children.append(sub_entry)
                            stopped = True
                            break
                        except Exception as e:
                            logger.error("  [%d/%d][%d/%d] ❌ 探索失败: %s — %s", i, total, j, sub_total, sub_name, e)
                            if sub_type == 1:
                                sub_entry["children"] = []
                            sub_entry["_error"] = str(e)

                        children.append(sub_entry)

                        # ── 每完成一个二级节点，立即持久化 ──
                        entry_snapshot = {**entry, "children": list(children)}
                        tree_snapshot = tree_ordered + [entry_snapshot]
                        data = self._build_category_data(category_id, category_name, tree_snapshot)
                        self.save_category(category_id, data)
                        f, l = self._count_tree(children)
                        logger.info("  [%d/%d][%d/%d] ✅ 已保存: %s (累计 %d 指标)", i, total, j, sub_total, sub_name, l)

                    entry["children"] = children

                    if stopped:
                        # 一级节点部分完成，标记 _error
                        entry["_error"] = "partially explored (rate limited or interrupted)"
                        tree_ordered.append(entry)
                        self._emergency_save(category_id, category_name, tree_ordered, "限流/中断 at 二级节点")
                        break

                tree_ordered.append(entry)

                # 一级节点全部二级处理完 → 再保存一次确保完整
                data = self._build_category_data(category_id, category_name, tree_ordered)
                self.save_category(category_id, data)
                f, l = self._count_tree(tree_ordered)
                logger.info("[%d/%d] ✅ 一级节点完成: %s (总计 %d 指标)", i, total, node_name, l)

        return self._build_category_data(category_id, category_name, tree_ordered)

    # ── 存储 ──

    def save_category(self, category_id: str, data: dict) -> Path:
        """保存单个分类的树到 JSON，文件名用 dir_name。"""
        info = self._cat_info(category_id)
        data["dir_name"] = info["dir_name"]
        path = self._json_path(category_id)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.info("写入 %s (%d 指标)", path, data["total_indicators"])
        return path

    # ── README 生成 ──

    def generate_readme(self) -> Path:
        """生成 README.md，说明分类树缓存状态和探索方法。"""
        categories = self.cfg.get("root_categories", {})
        lines = [
            "# EDB 指标分类树缓存",
            "",
            f"> 自动生成于 {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            "",
            "## 缓存状态",
            "",
            "| 分类 | dir_name | ID | 指标数 | 文件 |",
            "|------|----------|----|-------|------|",
        ]

        total = 0
        for cat_id in categories:
            info = self._cat_info(cat_id)
            json_path = self._json_path(cat_id)
            count = 0
            if json_path.exists():
                with open(json_path, encoding="utf-8") as f:
                    count = json.load(f).get("total_indicators", 0)
            total += count
            status = f"{info['dir_name']}.json" if count > 0 else "❌ 待获取"
            lines.append(f"| {info['name']} | `{info['dir_name']}` | {cat_id} | {count} | {status} |")
        lines.append(f"| **合计** | — | — | **{total}** | — |")

        lines.extend([
            "",
            "## 如何探索分类树",
            "",
            "### 1. 搜索指标",
            "",
            "```bash",
            '# 按名称关键词搜索',
            '.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli search "CPI"',
            '.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli search "国债收益率"',
            '.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli search "PMI"',
            "",
            "# 按指标代码搜索",
            '.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli search "M002826730"',
            "```",
            "",
            "### 2. 浏览 JSON 文件",
            "",
            "每个 `{dir_name}.json` 文件包含完整的嵌套指标树：",
            "",
            "```",
            "tree[] → 一级分类节点",
            "  ├── type=1 (文件夹) → children[] 递归",
            "  └── type=2 (叶子指标) → code, name, frequency, unit, datebegin, dateend, ...",
            "```",
            "",
            "用 Python 加载并浏览：",
            "",
            "```python",
            "import json",
            "with open('.cache/ifind/edb_tree/interest_rate.json') as f:",
            "    data = json.load(f)",
            "",
            "# 查看顶层分类",
            "for node in data['tree']:",
            "    print(f\"{node['name']} (id={node['id']})\")",
            "",
            "# 递归查找叶子指标",
            "def find_leaves(nodes, path=''):",
            "    for n in nodes:",
            "        p = f\"{path}/{n['name']}\" if path else n['name']",
            "        if n.get('type') == 2:",
            "            yield {'code': n['code'], 'name': n['name'], 'path': p}",
            "        elif 'children' in n:",
            "            yield from find_leaves(n['children'], p)",
            "```",
            "",
            "### 3. 补充缓存",
            "",
            "```bash",
            "# 抓取缺失的分类 (需 Chrome CDP 在线)",
            ".venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli run",
            "",
            "# 强制重新抓取某个分类",
            ".venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli run --category 2136504 --force",
            "```",
            "",
            "### 4. 获取数据",
            "",
            "找到指标代码后，添加到 `edb/config.yaml` 并运行数据管线：",
            "",
            "```bash",
            ".venv/bin/python3 -m data_pipeline.sources.ifind.edb.cli run --group <group_name>",
            "```",
            "",
            "详见 `data_pipeline/sources/ifind/edb/README.md`。",
            "",
        ])

        with open(self.readme_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

        logger.info("README 已生成: %s", self.readme_path)
        return self.readme_path

    # ── 搜索 ──

    def search(self, keyword: str) -> list[dict]:
        """在缓存的指标树中搜索指标。"""
        results = []
        categories = self.cfg.get("root_categories", {})

        for cat_id in categories:
            info = self._cat_info(cat_id)
            json_path = self._json_path(cat_id)
            if not json_path.exists():
                continue

            with open(json_path, encoding="utf-8") as f:
                data = json.load(f)

            leaves = self._collect_leaves(data.get("tree", []))
            for leaf in leaves:
                if (keyword.lower() in leaf.get("name", "").lower()
                        or keyword.upper() in leaf.get("code", "").upper()):
                    leaf["category"] = info["name"]
                    results.append(leaf)

        return results

    # ── 主流程 ──

    def run(
        self,
        force: bool = False,
        categories: list[str] | None = None,
    ) -> dict[str, int]:
        """执行完整 pipeline。

        Args:
            force: 强制重跑，覆盖已有缓存
            categories: 只抓取指定的根分类ID列表，None=全部
        Returns:
            {category_id: indicator_count}
        """
        # ── SIGINT/SIGTERM 优雅退出 ──
        original_sigint = signal.getsignal(signal.SIGINT)
        original_sigterm = signal.getsignal(signal.SIGTERM)

        def _graceful_stop(signum, frame):
            sig_name = "SIGINT" if signum == signal.SIGINT else "SIGTERM"
            logger.warning("收到 %s 信号，标记中断并保存进度...", sig_name)
            self._interrupted = True

        signal.signal(signal.SIGINT, _graceful_stop)
        signal.signal(signal.SIGTERM, _graceful_stop)

        all_categories = self.cfg.get("root_categories", {})
        target_ids = categories or list(all_categories.keys())

        stats: dict[str, int] = {}

        try:
            for cat_id in target_ids:
                if self._should_stop:
                    logger.warning("⚠️ 中断/限流，跳过剩余分类")
                    break

                info = self._cat_info(cat_id)
                cat_name = info.get("name", f"未知({cat_id})")
                json_path = self._json_path(cat_id)

                if force and json_path.exists():
                    json_path.unlink()
                    logger.info("已删除缓存: %s", json_path.name)

                logger.info("=== 抓取 %s (id=%s) ===", cat_name, cat_id)
                data = asyncio.run(self._fetch_category(cat_id, cat_name))
                stats[cat_id] = data["total_indicators"]
        finally:
            # 恢复原始信号处理
            signal.signal(signal.SIGINT, original_sigint)
            signal.signal(signal.SIGTERM, original_sigterm)

        # 生成 README
        self.generate_readme()

        total = sum(stats.values())
        stopped_msg = " (因限流/中断提前结束)" if self._should_stop else ""
        logger.info("=== EDB Tree Pipeline 完成: %d 个分类, %d 个指标%s ===", len(stats), total, stopped_msg)
        return stats
