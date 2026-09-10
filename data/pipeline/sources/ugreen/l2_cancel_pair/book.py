"""逐笔流重建订单簿 + 撤单配对。

## 盘口档距的定义

`档距` = 事件发生**瞬间**(该事件生效前), 委托价格在本方盘口上落后最优价的**有效价位数**:

- ``0``  委托价就是本方最优价, 或优于当时最优价 (挂上去即成为新的最优价)
- ``N``  本方在该委托价与最优价之间还有 N 个有量价位
- ``-1`` 本方盘口当时为空 (典型是开盘集合竞价早段, 或流动性极差的标的)

档距只对**最终被撤销**的委托计算 (下单时一次、撤单时一次): 先扫一遍撤单事件拿到
待测委托号集合, 再重放。查询量因此从「全部委托」降到「撤单笔数 × 2」。

> 与旧版 `wind_l2_cancel_pair` 的档距列**不可比**。旧列实测已退化成二值
> (000001.SZ 2017-01-03 全天只有 0 与 -1 两种取值, 无一正数; 全库正数占比仅 1%),
> 本模块是按逐笔流重建的真实档距。

## 成交如何扣减盘口

两所委托覆盖范围不同, 扣量方式必须分开 (对照表见 `events.py`):

- **深市** 逐笔委托是全量的, 主动单也会入簿, 所以按 `叫买/叫卖序号` **逐单归属**扣量
  —— 从各自委托的挂单价位上扣, 而不是从成交价位上扣。(主动买单挂 10.05, 与 10.00
  的卖单成交, 成交价 10.00; 按成交价扣就扣错价位。)
- **沪市** 逐笔委托只含进簿委托, 主动单从不入簿, 所以只在**被动方**
  (`BS标志` 的反向) 按成交价扣量。

## 两个必须的修正

1. **深市穿价单缓冲** — 主动单先于其成交进入事件流, 若立刻入簿, 在「入簿」到
   「成交扣完」之间盘口是倒挂的, 最优价被主动单顶偏。实测这会让最优买价与真实
   十档快照的完全命中率掉到 91%。故穿价委托先挂起, 待其自身成交扣完、遇到第一个
   非本单成交的事件时, 再把剩余量入簿。
2. **深市占位价委托** — 「本方最优价」(`U`) 与「市价」(`1`) 委托的委托价格字段填的是
   占位价 (买填涨停、卖填跌停), 不是真实挂单价。`U` 按入簿瞬间的本方最优价挂,
   `1` 不留驻盘口。
3. **沪市集合竞价撮合** — 集合竞价按单一价成交, 两侧委托挂在各自限价上, 按成交价
   扣量会扣空, 导致挂在极端价上的委托永久滞留 (实测 600000.SH 盘口会卡在
   买 10.69 / 卖 8.75 且全天不消解)。故盘口倒挂时改为双边从最优价位依次吃。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .events import (BUY, KIND_ADD, KIND_CANCEL, KIND_TRADE,
                     OTYPE_BEST_OWN_SZ, OTYPE_MARKET_SZ, SELL, SymbolEvents)

NO_BOOK = -1


def _eat_from_best(levels: dict[int, int], qty: int, is_bid: bool, stat: dict) -> int:
    """从最优价位向内吃掉 ``qty`` 股, 返回吃完后的最优价 (簿空返回 0)。"""
    # 先排一次再顺序消费; 原实现每吃掉一个价位就重扫一遍字典求 max/min, 是 O(k·L)。
    # 实测盘口 5000 档时全扫一次要 118 ms, 大额吃单会在单个 worker 里停住数秒。
    remain = qty
    if not levels:
        stat["level_underflow"] += 1
        return 0
    for p in sorted(levels, reverse=is_bid):
        v = levels[p]
        if v > remain:
            levels[p] = v - remain
            return p
        remain -= v
        del levels[p]
        if remain <= 0:
            break
    if remain > 0:
        stat["level_underflow"] += 1
    if not levels:
        return 0
    return max(levels) if is_bid else min(levels)


@dataclass
class CancelPairs:
    """一个标的一天的撤单对 + 日频汇总。"""

    order_id: np.ndarray
    side: np.ndarray
    otype: np.ndarray
    order_time_ms: np.ndarray
    cancel_time_ms: np.ndarray
    order_price: np.ndarray
    order_qty: np.ndarray
    cancel_qty: np.ndarray
    dist_at_order: np.ndarray
    dist_at_cancel: np.ndarray
    daily: dict

    def __len__(self) -> int:
        return int(self.order_id.shape[0])


def replay(ev: SymbolEvents, probe_ms: np.ndarray | None = None):
    """重放一个标的一天的事件流, 产出撤单对与日频汇总。

    ``probe_ms`` 给定时额外返回各时点的 (最优买价, 最优卖价), 用于与十档行情
    快照对账 —— 校验走的是本函数本身, 不另写一份重放副本。
    """
    n = len(ev)
    kind = ev.kind.tolist()
    time_l = ev.time_ms.tolist()
    oid_l = ev.order_id.tolist()
    side_l = ev.side.tolist()
    px_l = ev.price.tolist()
    qty_l = ev.qty.tolist()
    oty_l = ev.otype.tolist()
    rb_l = ev.ref_buy.tolist()
    rs_l = ev.ref_sell.tolist()
    is_sz = ev.exchange == "SZ"

    cancelled = set(ev.order_id[ev.kind == KIND_CANCEL].tolist())

    bid: dict[int, int] = {}
    ask: dict[int, int] = {}
    bid_born: dict[int, int] = {}      # 价位建立时刻, 用于识别陈旧价位
    ask_born: dict[int, int] = {}
    best_bid = 0            # 0 表示本方无盘口
    best_ask = 0
    orders: dict[int, tuple] = {}       # oid -> (下单时刻, 方向, 挂单价, 委托量, 委托类型)
    dist_add: dict[int, int] = {}

    # 深市穿价单缓冲 (见模块 docstring 修正 1)
    pend_oid = 0
    pend_side = 0
    pend_px = 0
    pend_qty = 0

    probe = probe_ms.tolist() if probe_ms is not None else []
    probe_out: list[tuple[int, int]] = []
    pi = 0
    npb = len(probe)

    out_oid: list[int] = []
    out_side: list[int] = []
    out_oty: list[str] = []
    out_ot: list[int] = []
    out_ct: list[int] = []
    out_px: list[int] = []
    out_oq: list[int] = []
    out_cq: list[int] = []
    out_da: list[int] = []
    out_dc: list[int] = []

    stat = {"cancel_unmatched": 0, "cancel_dup": 0, "zero_price_orders": 0,
            "trade_ref_missing": 0, "level_underflow": 0, "crossed_add_buffered": 0,
            "auction_uncross_trades": 0, "best_own_orders": 0, "market_orders": 0,
            "stale_levels_evicted": 0, "cancel_side_mismatch": 0,
            "order_qty": 0, "order_amount": 0, "cancel_qty": 0, "cancel_amount": 0,
            "trade_qty": 0, "trade_amount": 0, "cancel_buy": 0, "cancel_sell": 0}

    for i in range(n):
        k = kind[i]
        t_now = time_l[i]

        while pi < npb and probe[pi] <= t_now:
            probe_out.append((best_bid, best_ask))
            pi += 1

        # 缓冲的穿价单: 遇到第一个「不是它自己成交」的事件就把剩余量入簿
        if pend_oid and not (k == KIND_TRADE
                             and (rb_l[i] == pend_oid or rs_l[i] == pend_oid)):
            if pend_qty > 0:
                if pend_side == BUY:
                    if pend_px not in bid:
                        bid_born[pend_px] = t_now
                    bid[pend_px] = bid.get(pend_px, 0) + pend_qty
                    if pend_px > best_bid:
                        best_bid = pend_px
                else:
                    if pend_px not in ask:
                        ask_born[pend_px] = t_now
                    ask[pend_px] = ask.get(pend_px, 0) + pend_qty
                    if best_ask == 0 or pend_px < best_ask:
                        best_ask = pend_px
            pend_oid = 0

        if k == KIND_ADD:
            oid = oid_l[i]
            sd = side_l[i]
            q = qty_l[i]
            oty = oty_l[i]
            # 深市「本方最优价」与「市价」委托的委托价格是占位价 (买填涨停、卖填跌停),
            # 不是真实挂单价 —— 直接用会把最优价顶到涨跌停并长时间卡住 (实测
            # 000001.SZ 一笔 U 买单把最优买价钉在 11.99 长达 19 分钟)。
            if is_sz and oty == OTYPE_BEST_OWN_SZ:
                px = best_bid if sd == BUY else best_ask   # 本方最优, 本方空则不挂
                stat["best_own_orders"] += 1
            elif is_sz and oty == OTYPE_MARKET_SZ:
                px = 0                                     # 市价委托不留驻盘口
                stat["market_orders"] += 1
            else:
                px = px_l[i]
            stat["order_qty"] += q
            stat["order_amount"] += px * q
            if px <= 0:
                stat["zero_price_orders"] += 1
                orders[oid] = (t_now, sd, 0, q, oty)
                if oid in cancelled:
                    dist_add[oid] = NO_BOOK
                continue
            if oid in cancelled:
                # 档距必须在本单入簿前算, 否则会把自己算进去
                if sd == BUY:
                    if not bid:
                        d = NO_BOOK
                    elif px >= best_bid:
                        d = 0
                    else:
                        d = 0
                        for p in bid:
                            if p > px:
                                d += 1
                else:
                    if not ask:
                        d = NO_BOOK
                    elif px <= best_ask:
                        d = 0
                    else:
                        d = 0
                        for p in ask:
                            if p < px:
                                d += 1
                dist_add[oid] = d
            orders[oid] = (t_now, sd, px, q, oty)

            crossing = ((sd == BUY and best_ask and px >= best_ask)
                        or (sd == SELL and best_bid and px <= best_bid))
            if is_sz and crossing:
                pend_oid, pend_side, pend_px, pend_qty = oid, sd, px, q
                stat["crossed_add_buffered"] += 1
            elif sd == BUY:
                if px not in bid:
                    bid_born[px] = t_now
                bid[px] = bid.get(px, 0) + q
                if px > best_bid:
                    best_bid = px
            else:
                if px not in ask:
                    ask_born[px] = t_now
                ask[px] = ask.get(px, 0) + q
                if best_ask == 0 or px < best_ask:
                    best_ask = px

        elif k == KIND_TRADE:
            q = qty_l[i]
            px = px_l[i]
            stat["trade_qty"] += q
            stat["trade_amount"] += px * q
            # 市场硬不变量: 成交价 px 一旦出现, 本不该还存在优于 px 的对手挂单
            # (真有的话早就撮合掉了)。留下来的是不参与撮合的陈旧价位 —— 实测存在
            # 全天挂在簿上、只在 15:00 收盘时点成交的委托, 交易所自己的十档快照里
            # 从不出现它们。放着不管会把最优价永久顶偏 (300185.SZ 最优买价全天钉在
            # 4.00, 而真实买一在 3.58)。本毫秒新建的价位豁免 —— 那是正在撮合中的
            # 主动单自己的剩余量。
            if best_bid and best_bid > px:
                for p in [p for p in bid if p > px and bid_born.get(p, 0) < t_now]:
                    del bid[p]
                    bid_born.pop(p, None)
                    stat["stale_levels_evicted"] += 1
                best_bid = max(bid) if bid else 0
            if best_ask and best_ask < px:
                for p in [p for p in ask if p < px and ask_born.get(p, 0) < t_now]:
                    del ask[p]
                    ask_born.pop(p, None)
                    stat["stale_levels_evicted"] += 1
                best_ask = min(ask) if ask else 0
            if is_sz:
                for ref, rside in ((rb_l[i], BUY), (rs_l[i], SELL)):
                    if ref == 0:
                        continue
                    if ref == pend_oid:
                        pend_qty -= q          # 缓冲中的主动单, 只扣缓冲量
                        continue
                    rec = orders.get(ref)
                    if rec is None:
                        stat["trade_ref_missing"] += 1
                        continue
                    rpx = rec[2]
                    if rpx <= 0:
                        continue
                    bk = bid if rside == BUY else ask
                    v = bk.get(rpx)
                    if v is None:
                        stat["level_underflow"] += 1
                        continue
                    v -= q
                    if v > 0:
                        bk[rpx] = v
                    else:
                        if v < 0:
                            stat["level_underflow"] += 1
                        del bk[rpx]
                        if rside == BUY:
                            if rpx == best_bid:
                                best_bid = max(bid) if bid else 0
                        elif rpx == best_ask:
                            best_ask = min(ask) if ask else 0
            elif bid and ask and best_bid >= best_ask:
                # 盘口倒挂 = 集合竞价撮合, 成交价与两侧挂单价都不同 (见修正 2)
                stat["auction_uncross_trades"] += 1
                best_bid = _eat_from_best(bid, q, True, stat)
                best_ask = _eat_from_best(ask, q, False, stat)
            else:
                sd = side_l[i]                 # 沪市连续竞价: 被动方挂在成交价上
                bk = bid if sd == BUY else ask
                v = bk.get(px)
                if v is None:
                    stat["level_underflow"] += 1
                else:
                    v -= q
                    if v > 0:
                        bk[px] = v
                    else:
                        if v < 0:
                            stat["level_underflow"] += 1
                        del bk[px]
                        if sd == BUY:
                            if px == best_bid:
                                best_bid = max(bid) if bid else 0
                        elif px == best_ask:
                            best_ask = min(ask) if ask else 0

        else:  # KIND_CANCEL
            oid = oid_l[i]
            rec = orders.get(oid)
            if rec is None:
                stat["cancel_unmatched"] += 1
                continue
            ot, osd, rpx, oq, oty = rec
            if ot < 0:
                stat["cancel_dup"] += 1
                continue
            cq = qty_l[i]
            # 方向以**委托记录**为权威: 事件侧的方向来自 np.where 恒为 ±1, 原来的
            # `if side_l[i] != 0 else osd` 兜底是死代码; 一旦买卖列取值意外,
            # 会把撤单量从反向盘口扣掉, 直接破坏最优价且不留痕迹。
            sd = osd
            if side_l[i] != 0 and side_l[i] != osd:
                stat["cancel_side_mismatch"] += 1
            stat["cancel_qty"] += cq
            stat["cancel_amount"] += rpx * cq
            if sd == BUY:
                stat["cancel_buy"] += 1
            else:
                stat["cancel_sell"] += 1

            if rpx <= 0:
                d = NO_BOOK
            elif sd == BUY:
                if not bid:
                    d = NO_BOOK
                elif rpx >= best_bid:
                    d = 0
                else:
                    d = 0
                    for p in bid:
                        if p > rpx:
                            d += 1
            else:
                if not ask:
                    d = NO_BOOK
                elif rpx <= best_ask:
                    d = 0
                else:
                    d = 0
                    for p in ask:
                        if p < rpx:
                            d += 1

            out_oid.append(oid)
            out_side.append(sd)
            out_oty.append(oty)
            out_ot.append(ot)
            out_ct.append(t_now)
            out_px.append(rpx)
            out_oq.append(oq)
            out_cq.append(cq)
            out_da.append(dist_add.get(oid, NO_BOOK))
            out_dc.append(d)
            orders[oid] = (-1, osd, rpx, oq, oty)   # 标记已撤, 防重复配对

            if rpx > 0:
                bk = bid if sd == BUY else ask
                v = bk.get(rpx)
                if v is None:
                    stat["level_underflow"] += 1
                else:
                    v -= cq
                    if v > 0:
                        bk[rpx] = v
                    else:
                        if v < 0:
                            stat["level_underflow"] += 1
                        del bk[rpx]
                        if sd == BUY:
                            if rpx == best_bid:
                                best_bid = max(bid) if bid else 0
                        elif rpx == best_ask:
                            best_ask = min(ask) if ask else 0

    while pi < npb:
        probe_out.append((best_bid, best_ask))
        pi += 1

    daily = dict(ev.stats)
    daily.update(stat)
    daily["matched"] = len(out_oid)
    cp = CancelPairs(
        np.asarray(out_oid, np.int64), np.asarray(out_side, np.int8),
        np.asarray(out_oty, "U1"),
        np.asarray(out_ot, np.int64), np.asarray(out_ct, np.int64),
        np.asarray(out_px, np.int64), np.asarray(out_oq, np.int64),
        np.asarray(out_cq, np.int64), np.asarray(out_da, np.int32),
        np.asarray(out_dc, np.int32), daily)
    if probe_ms is None:
        return cp
    return cp, np.asarray(probe_out, np.int64).reshape(-1, 2)
