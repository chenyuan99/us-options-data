# -*- coding: utf-8 -*-
"""
summarize_polars.py — polars 向量化版本的期权汇总。

这个模块是一个「学习 polars」的对照实现：用 polars 的 DataFrame /
表达式（expression）重写 `options_cli.summarize_options` 的聚合逻辑，
输出字段与原版完全一致，便于逐字段对比验证。

设计原则
--------
1. 输入：复用 `options_cli.parse_options` 的解析结果（同一个 `dict`）。
2. 核心：把 calls/puts 两个 list[dict] 合并成一个 polars DataFrame，
   然后全部用表达式（不是 Python for 循环）做聚合：
   - 总成交量 / 总未平仓量（按 type 分组 sum）
   - Put/Call Ratio（两次 sum 的比值）
   - 平均隐含波动率（IV > 0 的均值）
   - 成交量 / 未平仓量 / IV 最大的合约（分组内 sort + first）
   - 异常高 IV 合约（filter + sort + head）
3. 输出：字段结构与 `summarize_options` 完全一致，方便 `==` 直接对比。

为什么值得用 polars 学？
------------------------
- `pl.DataFrame(...)` 直接从 list[dict] 推断 schema，零手动建列；
- `group_by("type").agg(...)` 一条表达式同时算 call/put 两个方向；
- `filter / sort / head / select` 用惰性链式写法替代手写循环；
- `pl.col("iv") > 2 * avg` 这类布尔掩码天然向量化。

注意：本模块**不是**默认路径，只是可选对照；原 `options_cli` 仅依赖
`requests` 的轻量特性保持不变，polars 作为 optional dependency 引入。
"""

from __future__ import annotations

import datetime
from typing import List, Optional

import polars as pl

# 与 options_cli 一致的 leader 合约输出字段
_LEADER_COLS = ["type", "strike", "expiry", "volume", "open_interest", "iv", "last_price"]


def summarize_options_polars(parsed: dict) -> dict:
    """
    与 `options_cli.summarize_options` 等价的 polars 向量化实现。

    输入 `parsed` 是 `options_cli.parse_options` 的返回值（dict）。
    若输入带 `error`，原样透传，保持与原版一致的行为。
    """
    if "error" in parsed:
        return parsed

    calls: List[dict] = parsed.get("calls", [])
    puts: List[dict] = parsed.get("puts", [])
    underlying: dict = parsed.get("underlying", {})

    # ── 1. 合并 calls + puts 成一个 DataFrame ────────────────────────────
    # 每个合约 dict 里已有 type 字段（"call"/"put"），polars 自动推断列类型。
    # 加一个空的 schema 兜底：若某一天既无 call 也无 put，仍能得到空 DF，
    # 避免后续表达式报错。
    df = pl.DataFrame(calls + puts, schema_overrides={})
    if df.height == 0:
        # 用显式 schema 建一个空 DataFrame，保证下游列名齐全
        df = pl.DataFrame(
            {
                "type": pl.Series([], dtype=pl.Utf8),
                "strike": pl.Series([], dtype=pl.Float64),
                "last_price": pl.Series([], dtype=pl.Float64),
                "volume": pl.Series([], dtype=pl.Int64),
                "open_interest": pl.Series([], dtype=pl.Int64),
                "iv": pl.Series([], dtype=pl.Float64),
                "expiry": pl.Series([], dtype=pl.Utf8),
            }
        )

    # ── 2. 按 type 分组，一次算出成交量/未平仓量的总和 ──────────────────
    # group_by("type") 得到 call 和 put 两个方向，agg 里多条表达式并行求值。
    # 用 sum 得到总量；因为 call/put 各有独立 total_*_volume/oi 字段，
    # 这里先聚合，再在下文用 filter 取回单侧。
    by_type = df.group_by("type").agg(
        pl.col("volume").sum().alias("total_volume"),
        pl.col("open_interest").sum().alias("total_oi"),
        # IV > 0 的均值：与 options_cli 里「只对 IV>0 的合约取平均」一致
        pl.col("iv").filter(pl.col("iv") > 0).mean().alias("avg_iv"),
    )

    def _side_total(side: str, col: str) -> int:
        """取出 call 或 put 单侧的聚合值，缺失时返回 0。"""
        row = by_type.filter(pl.col("type") == side)
        if row.height == 0:
            return 0
        val = row[0, col]
        return int(val) if val is not None else 0

    total_call_vol = _side_total("call", "total_volume")
    total_put_vol = _side_total("put", "total_volume")
    total_call_oi = _side_total("call", "total_oi")
    total_put_oi = _side_total("put", "total_oi")

    # ── 3. Put/Call Ratio ────────────────────────────────────────────────
    pc_ratio = round(total_put_vol / total_call_vol, 3) if total_call_vol > 0 else None

    # ── 4. 平均 IV（跨 call+put 所有 IV>0 合约的均值）───────────────────
    # 注意：原版 avg_iv 是「所有 IV>0 合约」的简单平均（不按 type 分开），
    # 所以这里重新在整个 df 上算，而不是取 by_type 里两个分组的均值。
    positive_iv = df.filter(pl.col("iv") > 0)
    if positive_iv.height > 0:
        avg_iv = round(positive_iv["iv"].mean(), 1)
    else:
        avg_iv = 0

    # ── 5. Leader 合约：分组内按某列降序取第一 ──────────────────────────
    def _leader(side: str, key: str) -> Optional[dict]:
        """
        取某侧（call/put）按 key 降序排第一的合约；
        key 全为 0（无有效数据）时返回 None，与原版 _find_max 一致。
        """
        subset = df.filter(pl.col("type") == side)
        if subset.height == 0:
            return None
        top = subset.sort(key, descending=True).head(1)
        if top.height == 0 or top[0, key] in (None, 0):
            return None
        return _fmt(top.row(0, named=True))

    vol_call = _leader("call", "volume")
    vol_put = _leader("put", "volume")
    oi_call = _leader("call", "open_interest")
    oi_put = _leader("put", "open_interest")
    iv_call = _leader("call", "iv")
    iv_put = _leader("put", "iv")

    # ── 6. 异常高 IV：IV > 2×avg 且 IV > 0，按 IV 降序取前 5 ───────────
    threshold = avg_iv * 2 if avg_iv > 0 else 200
    abnormal = (
        df.filter((pl.col("iv") > threshold) & (pl.col("iv") > 0))
        .sort("iv", descending=True)
        .head(5)
        .select(["type", "strike", "iv", "volume", "open_interest", "expiry"])
    )
    abnormal_iv = abnormal.to_dicts()

    # ── 7. 组装输出，字段顺序与原版完全一致 ─────────────────────────────
    return {
        "symbol": underlying.get("symbol", ""),
        "fetched_at_utc": datetime.datetime.now(datetime.timezone.utc)
        .isoformat()
        .replace("+00:00", "Z"),
        "underlying_market_time_utc": underlying.get("market_time_utc"),
        "data_source": "Yahoo Finance",
        "underlying_price": underlying.get("price", 0),
        "underlying_change_pct": underlying.get("change_pct", 0),
        "current_expiry": parsed.get("current_expiry", ""),
        "num_expiries": parsed.get("num_expiries", 0),
        "num_calls": len(calls),
        "num_puts": len(puts),
        "total_call_volume": total_call_vol,
        "total_put_volume": total_put_vol,
        "total_call_oi": total_call_oi,
        "total_put_oi": total_put_oi,
        "total_volume": total_call_vol + total_put_vol,
        "total_oi": total_call_oi + total_put_oi,
        "put_call_ratio": pc_ratio,
        "avg_iv": avg_iv,
        "volume_leader_call": vol_call,
        "volume_leader_put": vol_put,
        "oi_leader_call": oi_call,
        "oi_leader_put": oi_put,
        "highest_iv_call": iv_call,
        "highest_iv_put": iv_put,
        "abnormal_high_iv": abnormal_iv,
    }


def _fmt(contract: dict) -> dict:
    """把一个 leader 合约裁剪成与原版 _fmt_contract 一致的字段集。"""
    return {k: contract.get(k) for k in _LEADER_COLS}
