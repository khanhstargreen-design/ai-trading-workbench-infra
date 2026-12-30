# Institutional AI Trading Workbench — Open-Source Infrastructure Core

[![CI](https://github.com/khanhstargreen-design/ai-trading-workbench-infra/actions/workflows/ci.yml/badge.svg)](https://github.com/khanhstargreen-design/ai-trading-workbench-infra/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Safety: Fail-Closed](https://img.shields.io/badge/Execution-Fail--Closed%20%7C%20Paper--Shadow-red.svg)](SECURITY.md)

An **offline-first, fail-closed quantitative trading infrastructure & portfolio risk control plane** built with institutional engineering discipline: cryptographic order authorization, capped Equal Risk Contribution (ERC) allocation, statistical forward-validation gates, and zero-token operational monitoring.

> **Public Infrastructure Showcase Notice:** This repository publishes the **core risk, validation, execution-safety, and operations infrastructure** cleanly separated from private alpha models. No proprietary trading strategies, broker credentials, or live execution adapters are included.

---

## System Architecture

```mermaid
flowchart TB
    subgraph DATA["1. Read-Only Market & Telemetry Layer"]
        D1["Isolated Broker Gateway<br/>(SQLite WAL ?mode=ro)"]
        D2["2-Tier Market Structure Store<br/>(Hot NVMe + Cold Zstd Parquet)"]
        D3["Options IV / Macro Regime Feeds<br/>(Causal Closed-Bar Only)"]
    end

    subgraph RISK["2. Portfolio Risk & Validation Control Plane"]
        R1["Capped ERC Governor<br/>(Hard Caps + Gross <= 1.0x + 4-Tier DD)"]
        R2["Forward Validation & Drift Gate<br/>(MinTRL + Lo-Sharpe + WRC / Hansen SPA)"]
        R3["Barbell HWM Profit-Sweep<br/>(Inflow-Only Accumulation Simulator)"]
    end

    subgraph SAFETY["3. Fail-Closed Execution Containment"]
        S1["Immutable Execution Lock<br/>(execution_enabled = False)"]
        S2["HMAC-SHA256 v3 Grant Gate<br/>(Single-Use Replay Protection)"]
        S3["Anti-SL-Widening & Live-Account Lockout"]
    end

    subgraph OPS["4. 24/7 Zero-Token Operations & UI"]
        O1["Stale-RAM Process & TTL Guard"]
        O2["Zero-Token Scheduled Health Watchdog"]
        O3["React + TypeScript Control Dashboard"]
    end

    DATA --> RISK
    RISK --> SAFETY
    RISK --> O3
    SAFETY --> O1
    O1 --> O2
```

---

## Dashboard Preview (Paper-Shadow & Risk Control Plane)

![Institutional AI Trading Workbench Dashboard](docs/images/dashboard_preview.png)

---

## Core Infrastructure Modules Included

| Module | File | Institutional Problem Solved |
| :--- | :--- | :--- |
| **Capped ERC Risk Governor** | [`src/quant_infra/risk_governor.py`](src/quant_infra/risk_governor.py) | Prevents unconstrained inverse-volatility blowups using iterative water-filling under per-sleeve hard caps, gross leverage `<= 1.0x`, fail-closed reconciliation halt, and 4-tier Drawdown throttling (`5% / 10% / 15% / 20%`). |
| **Forward Validation & Drift Gate** | [`src/quant_infra/forward_validation.py`](src/quant_infra/forward_validation.py) | Quantifies required live track-record length via **MinTRL** (*Bailey & López de Prado 2012*), autocorrelation-adjusted **Lo (2002) Sharpe**, and multiple-testing **White's Reality Check (2000) / Hansen SPA (2005)** stationary bootstrap p-values. |
| **Fail-Closed Execution Gate** | [`src/quant_infra/execution_gate.py`](src/quant_infra/execution_gate.py) | Enforces immutable `execution_enabled = False`, hard live-account prohibition (`trade_mode != 0`), **HMAC-SHA256 v3** canonical grant signing with single-use replay protection, and **Anti-SL-Widening** validation. |
| **Stale-RAM & TTL Ops Guard** | [`src/quant_infra/stale_ram_guard.py`](src/quant_infra/stale_ram_guard.py) | Detects silent production drift when on-disk Python files are newer than long-running daemon processes in RAM, plus fail-closed regime-directive TTL monitoring with downstream impact mapping. |
| **Barbell HWM Profit-Sweep** | [`src/quant_infra/barbell_sweep.py`](src/quant_infra/barbell_sweep.py) | Counterfactual High-Water-Mark profit-extraction simulator into Inflow-Only accumulation vaults (`0` sells, board-lot rounding, never withdraws principal during drawdown). |

---

## Quickstart & Verification

```bash
git clone https://github.com/khanhstargreen-design/ai-trading-workbench-infra.git
cd ai-trading-workbench-infra
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=src pytest -v
PYTHONPATH=src python examples/demo_quickstart.py
```

### Example: Capped ERC + Fail-Closed Containment

```python
from quant_infra import CappedERCGovernor, SleeveRiskInput

gov = CappedERCGovernor(gross_leverage_cap=1.00)
allocation = gov.allocate(
    [
        SleeveRiskInput("COMMODITIES", annualized_vol=0.14, hard_weight_cap=0.50),
        SleeveRiskInput("CRYPTO", annualized_vol=0.35, hard_weight_cap=0.35),
        SleeveRiskInput("EQUITY_INDEX", annualized_vol=0.12, hard_weight_cap=0.20),
        SleeveRiskInput("FX_CARRY", annualized_vol=0.06, hard_weight_cap=0.15),
    ],
    current_drawdown_pct=6.2,
    reconciliation_ok=True,
)
print(allocation)
# {'risk_state': 'CAUTION_THROTTLE', 'risk_multiplier': 0.75, 'gross_weight': 0.75, ...}
```

---

## Engineering & Security Principles

- **Fail-Closed by Default:** Missing data, stale timestamps, ledger-vs-broker mismatches, or unverified grants default to `HALT / NO_TRADE` (`0.00x`).
- **Strict Epistemic Discipline:** Static unit tests, provenance hashes, and live runtime telemetry are verified independently.
- **Zero-Token Operational Reliability:** Critical 24/7 fleet health checks run deterministically in pure Python without LLM runtime dependencies.

See [`SECURITY.md`](SECURITY.md) for the complete execution containment model.
