"""Capped Equal Risk Contribution (ERC) & 4-Tier Drawdown Risk Governor.

Prevents unconstrained inverse-volatility / ERC concentration blowups by enforcing
per-sleeve hard weight caps, gross leverage limits, and progressive drawdown scaling.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class SleeveRiskInput:
    sleeve_id: str
    annualized_vol: float
    hard_weight_cap: float
    active: bool = True


@dataclass(frozen=True)
class DrawdownTier:
    threshold_pct: float
    risk_multiplier: float
    state_label: str


DEFAULT_DD_TIERS: Tuple[DrawdownTier, ...] = (
    DrawdownTier(20.0, 0.00, "HALT"),
    DrawdownTier(15.0, 0.25, "SEVERE_THROTTLE"),
    DrawdownTier(10.0, 0.50, "MODERATE_THROTTLE"),
    DrawdownTier(5.0, 0.75, "CAUTION_THROTTLE"),
)


class CappedERCGovernor:
    """Allocates risk budgets across orthogonal sleeves with strict hard caps."""

    def __init__(
        self,
        gross_leverage_cap: float = 1.00,
        dd_tiers: Tuple[DrawdownTier, ...] = DEFAULT_DD_TIERS,
    ) -> None:
        if gross_leverage_cap <= 0.0:
            raise ValueError("gross_leverage_cap must be positive")
        self.gross_leverage_cap = float(gross_leverage_cap)
        self.dd_tiers = tuple(sorted(dd_tiers, key=lambda t: t.threshold_pct, reverse=True))

    def evaluate_drawdown_multiplier(self, drawdown_pct: float) -> Tuple[str, float]:
        dd = max(0.0, float(drawdown_pct))
        for tier in self.dd_tiers:
            if dd >= tier.threshold_pct:
                return tier.state_label, tier.risk_multiplier
        return "NORMAL", 1.00

    def allocate(
        self,
        sleeves: List[SleeveRiskInput],
        current_drawdown_pct: float = 0.0,
        reconciliation_ok: bool = True,
    ) -> Dict[str, object]:
        if not reconciliation_ok:
            return {
                "risk_state": "HALT",
                "risk_multiplier": 0.0,
                "gross_weight": 0.0,
                "weights": {s.sleeve_id: 0.0 for s in sleeves},
                "reason": "FAIL_CLOSED_RECONCILIATION_MISMATCH",
            }

        risk_state, dd_mult = self.evaluate_drawdown_multiplier(current_drawdown_pct)
        if dd_mult <= 0.0:
            return {
                "risk_state": risk_state,
                "risk_multiplier": 0.0,
                "gross_weight": 0.0,
                "weights": {s.sleeve_id: 0.0 for s in sleeves},
                "reason": "HARD_DRAWDOWN_HALT",
            }

        active = [s for s in sleeves if s.active and s.annualized_vol > 0.0 and s.hard_weight_cap > 0.0]
        if not active:
            return {
                "risk_state": risk_state,
                "risk_multiplier": dd_mult,
                "gross_weight": 0.0,
                "weights": {s.sleeve_id: 0.0 for s in sleeves},
                "reason": "NO_ACTIVE_SLEEVES",
            }

        weights: Dict[str, float] = {s.sleeve_id: 0.0 for s in sleeves}
        remaining = min(self.gross_leverage_cap, sum(s.hard_weight_cap for s in active))
        unlocked = {s.sleeve_id: s for s in active}

        for _ in range(len(active) + 1):
            if remaining <= 1e-12 or not unlocked:
                break
            inv_vols = {sid: 1.0 / s.annualized_vol for sid, s in unlocked.items()}
            inv_sum = sum(inv_vols.values())
            capped_this_round = []
            for sid, s in unlocked.items():
                proposed = remaining * (inv_vols[sid] / inv_sum)
                if proposed >= s.hard_weight_cap - 1e-12:
                    weights[sid] = s.hard_weight_cap
                    remaining -= s.hard_weight_cap
                    capped_this_round.append(sid)
            if not capped_this_round:
                for sid in unlocked:
                    weights[sid] = remaining * (inv_vols[sid] / inv_sum)
                remaining = 0.0
                break
            for sid in capped_this_round:
                unlocked.pop(sid, None)

        scaled = {sid: round(w * dd_mult, 6) for sid, w in weights.items()}
        return {
            "risk_state": risk_state,
            "risk_multiplier": dd_mult,
            "gross_weight": round(sum(scaled.values()), 6),
            "weights": scaled,
            "reason": "OK",
        }
