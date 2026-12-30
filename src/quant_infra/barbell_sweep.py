"""High-Water-Mark (HWM) Barbell Profit-Sweep Counterfactual Simulator.

Models periodic extraction of new high-water-mark profits from an active trading
account into long-term Inflow-Only accumulation vaults (0 sells, 0 leverage).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class VaultSpec:
    vault_id: str
    buy_friction_bps: float = 20.0
    lot_step_shares: float = 1.0


class BarbellSweepSimulator:
    """Inflow-Only HWM profit-sweep engine (0 sells, never withdraws principal)."""

    def __init__(self, initial_equity: float, sweep_ratio: float = 0.50, vault: VaultSpec | None = None) -> None:
        if initial_equity <= 0.0:
            raise ValueError("initial_equity must be positive")
        if not (0.0 <= sweep_ratio <= 1.0):
            raise ValueError("sweep_ratio must be in [0.0, 1.0]")
        self.initial_equity = float(initial_equity)
        self.broker_equity = float(initial_equity)
        self.hwm = float(initial_equity)
        self.sweep_ratio = float(sweep_ratio)
        self.vault = vault or VaultSpec("default_etf_vault")
        self.vault_shares = 0.0
        self.vault_cash = 0.0
        self.total_swept = 0.0
        self.sell_orders_count = 0
        self.ledger: List[Dict[str, float]] = []

    def step_period(self, broker_return_pct: float, vault_asset_price: float) -> Dict[str, float]:
        if vault_asset_price <= 0.0:
            raise ValueError("vault_asset_price must be positive")

        self.broker_equity *= 1.0 + float(broker_return_pct)
        swept = 0.0
        if self.broker_equity > self.hwm:
            new_profit = self.broker_equity - self.hwm
            swept = new_profit * self.sweep_ratio
            self.broker_equity -= swept
            self.hwm = self.broker_equity
            self.total_swept += swept
            net_inflow = swept * (1.0 - self.vault.buy_friction_bps / 10_000.0)
            available = self.vault_cash + net_inflow
            lot_cost = self.vault.lot_step_shares * vault_asset_price
            lots = int(available // lot_cost) if lot_cost > 0 else 0
            if lots > 0:
                shares_bought = lots * self.vault.lot_step_shares
                self.vault_shares += shares_bought
                self.vault_cash = available - shares_bought * vault_asset_price
            else:
                self.vault_cash = available

        vault_nav = self.vault_shares * vault_asset_price + self.vault_cash
        combined_nav = self.broker_equity + vault_nav
        row = {
            "broker_equity": round(self.broker_equity, 2),
            "hwm": round(self.hwm, 2),
            "swept": round(swept, 2),
            "vault_nav": round(vault_nav, 2),
            "combined_nav": round(combined_nav, 2),
            "vault_share_pct": round((vault_nav / combined_nav) * 100.0, 2) if combined_nav > 0 else 0.0,
            "sell_orders_count": self.sell_orders_count,
        }
        self.ledger.append(row)
        return row
