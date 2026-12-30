# Security & Execution Containment Policy

This repository contains **open-source quantitative trading infrastructure only**.
No proprietary trading strategies, broker credentials, or live execution adapters are included.

## Fail-Closed Design Invariants

1. **Immutable Execution Lock:** `execution_enabled` defaults to `False` and is validated immutably (`frozen=True`).
2. **Cryptographic Grant Binding (HMAC-SHA256 v3):** Every order-intent grant requires a canonical HMAC-SHA256 signature bound to symbol, side, volume, stop-loss, account mode, and single-use `grant_id`.
3. **Anti-SL-Widening Invariant:** Any stop-loss modification that widens downside risk relative to the original stop is rejected fail-closed.
4. **Live Account Prohibition:** Broker accounts with live/real trading flags (`trade_mode != 0`) are unconditionally rejected in research/paper-shadow mode.
5. **Read-Only Telemetry & Process Isolation:** Monitoring components use read-only SQLite URI mode (`?mode=ro` + `PRAGMA query_only=ON`) and never invoke process termination or order submission APIs.

## Disclaimer

This software is provided strictly for educational, research, and infrastructure engineering purposes. It does not constitute financial advice or a guarantee of trading performance.
