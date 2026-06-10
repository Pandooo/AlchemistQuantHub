"""远程三方因子池探索工具 — 浏览因子列表、查看属性、采样数据。"""

from __future__ import annotations

import pandas as pd

from data.pipeline.sources.remote_factor.client import RemoteFactorClient, _load_config


BROKER_IDS = ("gf", "zxjt", "hy", "df", "fz")


def list_brokers() -> pd.DataFrame:
    """列出所有已配置的券商。"""
    cfg = _load_config()
    rows = []
    for bid, bcfg in cfg["brokers"].items():
        rows.append({
            "broker_id": bid,
            "name": bcfg["name"],
            "host": bcfg["host"],
            "port": bcfg["port"],
        })
    return pd.DataFrame(rows)


def list_factors(broker: str) -> pd.DataFrame:
    """列出指定券商的全部因子。"""
    with RemoteFactorClient(broker) as client:
        return client.list_factors()


def list_all_factors() -> pd.DataFrame:
    """列出所有券商的全部因子 (汇总)。"""
    frames = []
    for broker in BROKER_IDS:
        try:
            with RemoteFactorClient(broker) as client:
                df = client.list_factors()
                df.insert(0, "broker", broker)
                frames.append(df)
        except Exception as e:
            print(f"[WARN] {broker}: {e}")
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def describe_factor(broker: str, factor_code: str) -> dict:
    """获取因子详细信息 (时间范围、行数)。"""
    with RemoteFactorClient(broker) as client:
        stats = client.get_factor_stats(factor_code)
        return {
            "broker": broker,
            "broker_name": client.name,
            "factor_code": factor_code,
            **stats,
        }


def sample_factor(
    broker: str,
    factor_code: str,
    n_dates: int = 3,
    recent: bool = True,
) -> pd.DataFrame:
    """采样因子数据 (最近或最早的 N 个交易日)。"""
    with RemoteFactorClient(broker) as client:
        stats = client.get_factor_stats(factor_code)
        if recent:
            start = stats["max_date"][:8] if len(stats["max_date"]) >= 8 else "20260101"
            end = start
            for offset in range(30):
                dt = pd.Timestamp(start) - pd.Timedelta(days=offset * n_dates)
                start = dt.strftime("%Y%m%d")
        else:
            start = stats["min_date"][:8] if len(stats["min_date"]) >= 8 else "20070101"
            end_dt = pd.Timestamp(start) + pd.Timedelta(days=30)
            end = end_dt.strftime("%Y%m%d")
        df = client.fetch_factor(factor_code, start=start, end=end)
        if df.empty:
            return df
        dates = df.index[-n_dates:] if recent else df.index[:n_dates]
        return df.loc[dates]
