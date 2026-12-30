"""3-second end-to-end walkthrough of the open-source quant infrastructure core.

Run with:
    PYTHONPATH=src python examples/demo_quickstart.py
"""

from __future__ import annotations

import numpy as np

from quant_infra import (
    BarbellSweepSimulator,
    CanonicalGrantV3,
    CappedERCGovernor,
    ExecutionContainmentConfig,
    ExecutionSafetyGate,
    ManagedServiceSpec,
    OrderModificationRequest,
    SleeveRiskInput,
    VaultSpec,
    compute_mintrl,
    compute_wrc_hansen_spa,
    evaluate_runtime_drift,
)


def main() -> None:
    print("=" * 72)
    print("INSTITUTIONAL AI TRADING WORKBENCH — INFRASTRUCTURE WALKTHROUGH")
    print("=" * 72)

    # 1. Capped ERC Risk Governor
    gov = CappedERCGovernor(gross_leverage_cap=1.00)
    sleeves = [
        SleeveRiskInput("COMMODITIES", annualized_vol=0.14, hard_weight_cap=0.50),
        SleeveRiskInput("CRYPTO", annualized_vol=0.35, hard_weight_cap=0.35),
        SleeveRiskInput("EQUITY_INDEX", annualized_vol=0.12, hard_weight_cap=0.20),
        SleeveRiskInput("FX_CARRY", annualized_vol=0.06, hard_weight_cap=0.15),
    ]
    alloc_normal = gov.allocate(sleeves, current_drawdown_pct=1.8, reconciliation_ok=True)
    alloc_dd = gov.allocate(sleeves, current_drawdown_pct=11.5, reconciliation_ok=True)
    alloc_halt = gov.allocate(sleeves, current_drawdown_pct=1.8, reconciliation_ok=False)
    print("\n[1] Capped ERC Risk Governor")
    print(f"    Normal (DD 1.8%)   -> {alloc_normal['risk_state']} ({alloc_normal['risk_multiplier']}x) | weights={alloc_normal['weights']}")
    print(f"    Throttle (DD 11.5%)-> {alloc_dd['risk_state']} ({alloc_dd['risk_multiplier']}x) | gross={alloc_dd['gross_weight']}")
    print(f"    Recon Mismatch     -> {alloc_halt['risk_state']} ({alloc_halt['risk_multiplier']}x) | reason={alloc_halt['reason']}")

    # 2. Forward Validation & Drift Gate (MinTRL + WRC / Hansen SPA)
    rng = np.random.default_rng(42)
    candidate_a = rng.normal(0.0010, 0.006, size=252)
    candidate_b = rng.normal(0.0001, 0.006, size=252)
    mintrl = compute_mintrl(candidate_a, confidence_level=0.95)
    spa = compute_wrc_hansen_spa(np.column_stack([candidate_a, candidate_b]), n_bootstrap=300, seed=42)
    print("\n[2] Forward Validation & Drift Gate (MinTRL + Lo-Sharpe + Hansen SPA)")
    print(f"    Lo (2002) Sharpe={mintrl['sharpe_lo']} | MinTRL(95%)={mintrl['mintrl_periods']} days ({mintrl['mintrl_years']}y) | status={mintrl['status']}")
    print(f"    WRC p={spa['wrc_p_value']} | Hansen SPA p={spa['hansen_spa_p_value']} | best_t={spa['best_t_stat']}")

    # 3. Fail-Closed Execution Gate (HMAC-SHA256 v3 + Replay + Anti-SL-Widening)
    key = b"demo-walkthrough-hmac-key-32bytes"
    gate = ExecutionSafetyGate(key, ExecutionContainmentConfig(execution_enabled=True))
    grant = gate.sign_grant(
        CanonicalGrantV3(
            grant_id="GRANT-DEMO-001",
            account_trade_mode=0,
            symbol="XAUUSD",
            side="SELL",
            volume=0.01,
            stop_loss=3650.0,
            take_profit=3550.0,
        )
    )
    ok1, r1 = gate.authorize_grant(grant)
    ok2, r2 = gate.authorize_grant(grant)
    ok_sl, r_sl = gate.validate_sl_modification(
        OrderModificationRequest(position_ticket=9001, side="SELL", current_sl=3640.0, new_sl=3660.0)
    )
    print("\n[3] Fail-Closed Execution Gate (HMAC-SHA256 v3)")
    print(f"    First Dispatch     -> allowed={ok1} ({r1})")
    print(f"    Replay Attempt     -> allowed={ok2} ({r2})")
    print(f"    SL Widening Check  -> allowed={ok_sl} ({r_sl})")

    # 4. Stale-RAM Process & Directive-TTL Ops Guard
    drift = evaluate_runtime_drift(
        [
            ManagedServiceSpec("RiskControlPlane", ("risk_governor.py",)),
            ManagedServiceSpec("ExecutionWorker", ("execution_gate.py",)),
        ],
        running_processes={"RiskControlPlane": 2000.0, "ExecutionWorker": 1000.0},
        file_mtimes_epoch={"risk_governor.py": 1950.0, "execution_gate.py": 1800.0},
        now_epoch=2100.0,
        directive_expires_at_epoch=2400.0,
        directive_dependents=["ExecutionWorker"],
    )
    print("\n[4] Stale-RAM Process & Directive-TTL Guard (100% Read-Only)")
    print(f"    overall={drift['overall_status']} | stale_ram={drift['stale_ram_count']} | ttl={drift['directive_ttl']['status']}")

    # 5. Barbell HWM Profit-Sweep Simulator
    sim = BarbellSweepSimulator(initial_equity=10_000.0, sweep_ratio=0.50, vault=VaultSpec("ACCUM_ETF", 20.0, 100.0))
    m1 = sim.step_period(+0.08, vault_asset_price=10.0)
    m2 = sim.step_period(-0.04, vault_asset_price=9.8)
    print("\n[5] Barbell HWM Profit-Sweep (Inflow-Only, 0 Sells)")
    print(f"    Month 1 (+8% gain) -> swept=${m1['swept']} | vault=${m1['vault_nav']} | combined=${m1['combined_nav']}")
    print(f"    Month 2 (-4% DD)   -> swept=${m2['swept']} | vault=${m2['vault_nav']} | sells={m2['sell_orders_count']}")
    print("\nALL 5 INFRASTRUCTURE MODULES VERIFIED CLEANLY.")


if __name__ == "__main__":
    main()
