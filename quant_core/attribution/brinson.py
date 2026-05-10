"""Brinson 归因 (BHB / BF)

BHB (Brinson-Hood-Beebower):
  total_active = allocation + selection + interaction
  allocation = Σ (w_p - w_b) * r_b
  selection = Σ w_b * (r_p - r_b)
  interaction = Σ (w_p - w_b) * (r_p - r_b)

BF (Brinson-Fachler):
  allocation = Σ (w_p - w_b) * (r_b - r_b_total)
  selection = Σ w_p * (r_p - r_b)
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass
class BrinsonResult:
    total_p: float
    total_b: float
    total_active: float
    allocation: float
    selection: float
    interaction: float
    by_sector: pd.DataFrame
    method: str

    def closure_residual(self) -> float:
        return abs(self.total_active - (self.allocation + self.selection + self.interaction))


def brinson_bhb(
    weights_p: pd.Series,
    weights_b: pd.Series,
    returns_p: pd.Series,
    returns_b: pd.Series,
) -> BrinsonResult:
    """BHB 三分解; 所有输入 Series.index = sector。"""
    sectors = weights_p.index.union(weights_b.index)
    wp = weights_p.reindex(sectors).fillna(0.0)
    wb = weights_b.reindex(sectors).fillna(0.0)
    rp = returns_p.reindex(sectors).fillna(0.0)
    rb = returns_b.reindex(sectors).fillna(0.0)
    alloc = ((wp - wb) * rb).rename("allocation")
    selec = (wb * (rp - rb)).rename("selection")
    inter = ((wp - wb) * (rp - rb)).rename("interaction")
    by_sector = pd.concat([alloc, selec, inter], axis=1)
    return BrinsonResult(
        total_p=float((wp * rp).sum()),
        total_b=float((wb * rb).sum()),
        total_active=float((wp * rp).sum() - (wb * rb).sum()),
        allocation=float(alloc.sum()),
        selection=float(selec.sum()),
        interaction=float(inter.sum()),
        by_sector=by_sector,
        method="BHB",
    )


def brinson_bf(
    weights_p: pd.Series,
    weights_b: pd.Series,
    returns_p: pd.Series,
    returns_b: pd.Series,
) -> BrinsonResult:
    """BF 二分解; allocation 用 (r_b - r_b_total)。"""
    sectors = weights_p.index.union(weights_b.index)
    wp = weights_p.reindex(sectors).fillna(0.0)
    wb = weights_b.reindex(sectors).fillna(0.0)
    rp = returns_p.reindex(sectors).fillna(0.0)
    rb = returns_b.reindex(sectors).fillna(0.0)
    rb_total = float((wb * rb).sum())
    alloc = ((wp - wb) * (rb - rb_total)).rename("allocation")
    selec = (wp * (rp - rb)).rename("selection")
    inter = (alloc * 0).rename("interaction")
    by_sector = pd.concat([alloc, selec, inter], axis=1)
    return BrinsonResult(
        total_p=float((wp * rp).sum()),
        total_b=rb_total,
        total_active=float((wp * rp).sum() - rb_total),
        allocation=float(alloc.sum()),
        selection=float(selec.sum()),
        interaction=0.0,
        by_sector=by_sector,
        method="BF",
    )


class BrinsonBHB:
    def attribute(
        self,
        weights_p: pd.Series,
        weights_b: pd.Series,
        returns_p: pd.Series,
        returns_b: pd.Series,
    ) -> BrinsonResult:
        return brinson_bhb(weights_p, weights_b, returns_p, returns_b)


class BrinsonBF:
    def attribute(
        self,
        weights_p: pd.Series,
        weights_b: pd.Series,
        returns_p: pd.Series,
        returns_b: pd.Series,
    ) -> BrinsonResult:
        return brinson_bf(weights_p, weights_b, returns_p, returns_b)
