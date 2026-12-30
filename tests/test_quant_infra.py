"""Verification test suite for open-source institutional quant infrastructure."""

from __future__ import annotations

import numpy as np
import pytest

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


def test_capped_erc_respects_hard_caps_and_dd_tiers() -> None:
    gov = CappedERCGovernor(gross_leverage_cap=1.00)
    sleeves = [
        SleeveRiskInput("COMMODITIES", annualized_vol=0.14, hard_weight_cap=0.50),
        SleeveRiskInput("CRYPTO", annualized_vol=0.35, hard_weight_cap=0.35),
        SleeveRiskInput("EQUITY_MR", annualized_vol=0.12, hard_weight_cap=0.20),
        SleeveRiskInput("FX_CARRY", annualized_vol=0.06, hard_weight_cap=0.15),
    ]
    res = gov.allocate(sleeves, current_drawdown_pct=0.0, reconciliation_ok=True)
    assert res["risk_state"] == "NORMAL"
    assert res["gross_weight"] <= 1.00
    assert res["weights"]["FX_CARRY"] <= 0.15
    assert res["weights"]["EQUITY_MR"] <= 0.20
    assert res["weights"]["COMMODITIES"] <= 0.50
    assert res["weights"]["CRYPTO"] <= 0.35

    halted = gov.allocate(sleeves, current_drawdown_pct=21.0, reconciliation_ok=True)
    assert halted["risk_state"] == "HALT"
    assert halted["gross_weight"] == 0.0

    recon_fail = gov.allocate(sleeves, current_drawdown_pct=0.0, reconciliation_ok=False)
    assert recon_fail["risk_state"] == "HALT"
    assert recon_fail["reason"] == "FAIL_CLOSED_RECONCILIATION_MISMATCH"


def test_mintrl_and_wrc_hansen_spa_statistics() -> None:
    rng = np.random.default_rng(7)
    strong = rng.normal(0.0012, 0.006, size=300)
    res = compute_mintrl(strong, confidence_level=0.95)
    assert res["sharpe_lo"] > 1.0
    assert res["mintrl_periods"] < 1000

    mat = np.column_stack([strong, rng.normal(0.0, 0.006, size=300)])
    spa = compute_wrc_hansen_spa(mat, n_bootstrap=200, seed=7)
    assert 0.0 <= spa["hansen_spa_p_value"] <= 1.0
    assert spa["hansen_spa_p_value"] < 0.10


def test_execution_gate_fail_closed_hmac_v3_and_anti_sl_widening() -> None:
    key = b"unit-test-hmac-signing-key-32bytes!"
    gate_locked = ExecutionSafetyGate(key, ExecutionContainmentConfig(execution_enabled=False))
    grant = gate_locked.sign_grant(
        CanonicalGrantV3(
            grant_id="GRANT-001",
            account_trade_mode=0,
            symbol="XAUUSD",
            side="SELL",
            volume=0.01,
            stop_loss=3650.0,
            take_profit=3550.0,
        )
    )
    ok, reason = gate_locked.authorize_grant(grant)
    assert not ok and reason == "REJECTED_EXECUTION_DISABLED"

    gate_demo = ExecutionSafetyGate(key, ExecutionContainmentConfig(execution_enabled=True))
    ok1, r1 = gate_demo.authorize_grant(grant)
    assert ok1 and r1 == "AUTHORIZED_DEMO_SINGLE_USE"
    ok_replay, r_replay = gate_demo.authorize_grant(grant)
    assert not ok_replay and r_replay == "REJECTED_REPLAY_GRANT_ALREADY_CONSUMED"

    live_grant = gate_demo.sign_grant(grant.model_copy(update={"grant_id": "GRANT-LIVE", "account_trade_mode": 2}))
    ok_live, r_live = gate_demo.authorize_grant(live_grant)
    assert not ok_live and r_live == "REJECTED_LIVE_ACCOUNT_PROHIBITED"

    with pytest.raises(ValueError):
        ExecutionContainmentConfig(allow_live_accounts=True)

    ok_widen, rw = gate_demo.validate_sl_modification(
        OrderModificationRequest(position_ticket=1001, side="SELL", current_sl=3640.0, new_sl=3660.0)
    )
    assert not ok_widen and rw == "REJECTED_ANTI_SL_WIDENING_SELL"
    ok_tighten, rt = gate_demo.validate_sl_modification(
        OrderModificationRequest(position_ticket=1001, side="SELL", current_sl=3640.0, new_sl=3620.0)
    )
    assert ok_tighten and rt == "ALLOWED_SL_TIGHTEN_OR_HOLD"


def test_stale_ram_guard_catches_stale_daemon_and_expired_ttl() -> None:
    specs = [
        ManagedServiceSpec("RiskControlPlane", ("risk_governor.py",)),
        ManagedServiceSpec("ExecutionWorker", ("execution_gate.py",)),
    ]
    report = evaluate_runtime_drift(
        specs,
        running_processes={"RiskControlPlane": 1000.0, "ExecutionWorker": 500.0},
        file_mtimes_epoch={"risk_governor.py": 950.0, "execution_gate.py": 900.0},
        now_epoch=1200.0,
        directive_expires_at_epoch=1100.0,
        directive_dependents=["ExecutionWorker"],
    )
    assert report["overall_status"] == "DEGRADED"
    assert report["stale_ram_count"] == 1
    assert report["directive_ttl"]["status"] == "EXPIRED"
    assert report["read_only_monitoring_only"] is True
    assert report["process_kill_enabled"] is False


def test_barbell_hwm_sweep_never_withdraws_in_drawdown_and_zero_sells() -> None:
    sim = BarbellSweepSimulator(initial_equity=10_000.0, sweep_ratio=0.50, vault=VaultSpec("ETF_100", 20.0, 100.0))
    r1 = sim.step_period(+0.10, vault_asset_price=10.0)
    assert r1["swept"] == 500.0
    assert r1["sell_orders_count"] == 0
    r2 = sim.step_period(-0.05, vault_asset_price=9.5)
    assert r2["swept"] == 0.0
    assert r2["sell_orders_count"] == 0
