"""iFinD EDB 宏观经济数据 Pipeline。

通过 THS_EDB API (edb_service) 获取宏观经济指标时序数据。
按指标组分组管理，每组存储为独立 parquet 文件。

缓存: .cache/ifind/edb_data/{group_name}.parquet

注意:
  - EDB API 只需 indicators 参数，不需要 codes
  - 指标代码格式: M+9位数字 或 L+9位数字
  - EDB 响应格式特殊: id 是单元素列表，time/value 是 N 元素列表
  - 指标发现: 先通过 edb_tree pipeline 缓存指标树，再按需添加到 config.yaml
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

logger = logging.getLogger(__name__)

_DIR = Path(__file__).resolve().parent
_CONFIG_PATH = _DIR / "config.yaml"


def _load_config() -> dict[str, Any]:
    with open(_CONFIG_PATH) as f:
        return yaml.safe_load(f)


PREFIX_TO_CATEGORY = {
    "M": "china_macro",
    "L": "interest_rate",
    "G": "global_macro",
    "S": "industry_economy",
    "W": "world_economy",
    "Q": "regional_macro",
}


class EdbDataPipeline:
    """EDB 宏观经济数据 pipeline — 按指标组获取时序数据。"""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.cfg = config or _load_config()
        self._client = None

    @property
    def client(self):
        """正式通道 = ThsClient (要 refresh_token); 令牌缺失时改走 iFinD MCP 直连 (2026-11-24, 同形接口)。"""
        if self._client is None:
            from data.pipeline.clients.ths_client import ThsTokenError, create_ths_client
            try:
                self._client = create_ths_client()
            except ThsTokenError:
                from data.pipeline.clients.ifind_mcp_client import IfindMcpEdbClient
                name_map = {ind["code"]: ind["name"] for g in self.cfg.get("indicator_groups", {}).values() for ind in g.get("indicators", [])}
                logger.warning("ifind.refresh_token 缺失, 改走 iFinD MCP 直连通道 (按指标名称取数并校验名称)")
                self._client = IfindMcpEdbClient(name_map)
        return self._client

    @property
    def cache_dir(self) -> Path:
        from data.pipeline.base.cache_path import IFIND_CACHE
        d = IFIND_CACHE / self.cfg["datasets"]["edb_data"]["cache_dir"]
        d.mkdir(parents=True, exist_ok=True)
        return d

    def parquet_path(self, group_name: str) -> Path:
        return self.cache_dir / f"{group_name}.parquet"

    # ── 前缀校验 ──

    def _validate_groups(self) -> None:
        """校验所有指标 code 前缀与组名匹配，不匹配时 raise。"""
        errors = []
        for gname, gcfg in self.cfg.get("indicator_groups", {}).items():
            expected_prefix = gcfg.get("prefix")
            if not expected_prefix:
                continue
            for ind in gcfg.get("indicators", []):
                code = ind.get("code", "")
                if code and code[0] != expected_prefix:
                    correct = PREFIX_TO_CATEGORY.get(code[0], "unknown")
                    errors.append(
                        f"  {code} ({ind.get('name','')}) 前缀 '{code[0]}' "
                        f"应在 '{correct}', 不是 '{gname}'"
                    )
        if errors:
            msg = f"PREFIX 校验失败 ({len(errors)} 条):\n" + "\n".join(errors)
            logger.error(msg)
            raise ValueError(msg)

    # ── EDB API 调用 ──

    def _parse_edb_response(self, resp: dict, code_name_map: dict[str, str]) -> pd.DataFrame:
        """解析 EDB API 响应为 DataFrame。

        EDB 响应格式特殊:
          tables[i].id = [单个代码]
          tables[i].time = [日期列表]
          tables[i].value = [值列表]
          tables[i].rtime = [发布时间列表]
          tables[i].index_name = [指标名]
        """
        all_dfs = []
        for t in resp.get("tables", []):
            code = t.get("id", [""])[0]
            api_name = t.get("index_name", [""])[0] if t.get("index_name") else ""
            name = code_name_map.get(code, api_name)
            times = t.get("time", [])
            values = t.get("value", [])
            rtimes = t.get("rtime", [])
            n = len(times)
            if n == 0:
                continue
            df = pd.DataFrame({
                "code": [code] * n,
                "name": [name] * n,
                "date": times,
                "value": values,
                "rtime": rtimes[:n] if rtimes else [""] * n,
            })
            all_dfs.append(df)

        if not all_dfs:
            return pd.DataFrame(columns=["code", "name", "date", "value", "rtime"])

        out = pd.concat(all_dfs, ignore_index=True)
        # 统一类型 (避免与 existing parquet 类型冲突)
        out["date"] = pd.to_datetime(out["date"], errors="coerce")
        out["value"] = pd.to_numeric(out["value"], errors="coerce")
        return out

    def fetch_group(self, group_name: str, group_cfg: dict) -> pd.DataFrame:
        """获取一个指标组的全部数据。

        Args:
            group_name: 指标组名称
            group_cfg: 指标组配置 (indicators, startdate 等)
        """
        indicators = group_cfg.get("indicators", [])
        codes = [ind["code"] for ind in indicators]
        code_name_map = {ind["code"]: ind["name"] for ind in indicators}

        startdate = group_cfg.get("startdate", "2000-01-01")
        enddate = datetime.now().strftime("%Y-%m-%d")

        codes_str = ",".join(codes)
        logger.info(
            "获取 %s: %d 个指标, %s ~ %s",
            group_cfg.get("name", group_name), len(codes), startdate, enddate,
        )

        # EDB API: 只需 indicators, 不需要 codes
        result = self.client._post("/edb_service", {
            "indicators": codes_str,
            "startdate": startdate,
            "enddate": enddate,
        })

        errorcode = result.get("errorcode", -1)
        if errorcode != 0:
            logger.error(
                "%s 获取失败: errorcode=%s errmsg=%s",
                group_name, errorcode, result.get("errmsg", ""),
            )
            return pd.DataFrame(columns=["code", "name", "date", "value", "rtime"])

        df = self._parse_edb_response(result, code_name_map)
        logger.info(
            "%s: %d 行, dataVol=%s",
            group_name, len(df), result.get("dataVol", "?"),
        )
        return df

    # ── 增量更新 ──

    def _incremental_fetch(self, group_name: str, group_cfg: dict, existing_df: pd.DataFrame) -> pd.DataFrame:
        """增量更新: 只获取已有数据最后日期之后的新数据。"""
        if existing_df.empty:
            return self.fetch_group(group_name, group_cfg)

        last_date = existing_df["date"].max()
        # Timestamp → str for JSON serialization
        last_date_str = pd.Timestamp(last_date).strftime("%Y-%m-%d")
        logger.info("%s 增量更新: 从 %s 开始", group_name, last_date_str)

        indicators = group_cfg.get("indicators", [])
        codes = [ind["code"] for ind in indicators]
        code_name_map = {ind["code"]: ind["name"] for ind in indicators}
        enddate = datetime.now().strftime("%Y-%m-%d")

        # 如果 existing 缺少 config 中的某些指标(新增指标), 需要回溯到该指标的 startdate
        existing_codes = set(existing_df["code"].unique())
        new_codes = [c for c in codes if c not in existing_codes]
        old_codes = [c for c in codes if c in existing_codes]
        # 新增指标从 group 的 startdate 全量拉; 已有指标按**各自**的最后日期续取 (2026-11-24: 原先用整组最大日期,
        # 某个指标一次取数失败后会被整组水位越过, 永久缺一段; 也不再因新增指标把整组回溯全量)
        batches = []
        if new_codes:
            logger.info("%s: 检测到新增指标 %s, 从 %s 全量拉取", group_name, new_codes, group_cfg.get("startdate", last_date_str))
            batches.append((new_codes, group_cfg.get("startdate", last_date_str)))
        if old_codes:
            per_code = existing_df[existing_df["code"].isin(old_codes)].groupby("code")["date"].max().dt.strftime("%Y-%m-%d")
            for start_str, grp in per_code.groupby(per_code):
                batches.append((list(grp.index), start_str))

        parts = []
        for bcodes, bstart in batches:
            result = self.client._post("/edb_service", {
                "indicators": ",".join(bcodes),
                "startdate": bstart,
                "enddate": enddate,
            })
            if result.get("errorcode", -1) != 0:
                logger.error("增量获取失败 (%d 个指标, 起 %s): %s", len(bcodes), bstart, result.get("errmsg", ""))
                continue
            parts.append(self._parse_edb_response(result, code_name_map))
        new_df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["code", "name", "date", "value", "rtime"])
        if new_df.empty:
            logger.info("%s: 无新数据", group_name)
            return existing_df

        # 合并并去重
        merged = pd.concat([existing_df, new_df], ignore_index=True)
        merged = merged.drop_duplicates(subset=["code", "date"], keep="last")
        merged = merged.sort_values(["code", "date"]).reset_index(drop=True)

        logger.info("%s 增量合并: %d → %d 行 (+%d)", group_name, len(existing_df), len(merged), len(merged) - len(existing_df))
        return merged

    # ── 存储 ──

    def save(self, group_name: str, df: pd.DataFrame) -> Path:
        """写入 parquet，写前去重。"""
        path = self.parquet_path(group_name)
        if df.empty:
            logger.warning("%s: 空 DataFrame，跳过写入", group_name)
            return path

        df = df.drop_duplicates(subset=["code", "date"], keep="last")
        df = df.sort_values(["code", "date"]).reset_index(drop=True)
        df.to_parquet(path, index=False)
        logger.info("写入 %s: %d 行", path, len(df))
        return path

    # ── 主流程 ──

    def run(
        self,
        force: bool = False,
        groups: list[str] | None = None,
        codes: list[str] | None = None,
    ) -> dict[str, int]:
        """执行 pipeline。

        Args:
            force: True=全量重跑, False=增量更新
            groups: 指定要运行的指标组名称列表, None=全部 enabled 的组
            codes: 只取这些指标 (2026-11-24; 仅增量模式, 组内其余指标的已有数据原样保留)
        Returns:
            {group_name: row_count}
        """
        self._validate_groups()
        if codes and force:
            raise ValueError("--codes 只能用于增量模式: 全量模式会用指标子集覆盖整组文件")

        all_groups = self.cfg.get("indicator_groups", {})
        stats: dict[str, int] = {}

        for gname, gcfg in all_groups.items():
            if not gcfg.get("enabled", True):
                continue
            if groups and gname not in groups:
                continue
            if codes:
                gcfg = {**gcfg, "indicators": [i for i in gcfg.get("indicators", []) if i["code"] in codes]}
                if not gcfg["indicators"]:
                    continue

            path = self.parquet_path(gname)

            if not force and path.exists():
                existing = pd.read_parquet(path)
                df = self._incremental_fetch(gname, gcfg, existing)
            else:
                df = self.fetch_group(gname, gcfg)

            self.save(gname, df)
            stats[gname] = len(df)

        logger.info("=== EDB Data Pipeline 完成: %d 组 ===", len(stats))
        return stats
