"""Fail-Closed Execution Containment & HMAC-SHA256 v3 Canonical Grant Gate.

Enforces:
- Immutable execution_enabled = False by default
- Live account prohibition (trade_mode != 0 blocked fail-closed)
- HMAC-SHA256 canonical grant binding (schema_version == 3)
- Single-use grant_id replay protection
- Anti-SL-widening invariant on position modifications
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Set
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ExecutionContainmentConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    execution_enabled: bool = False
    allow_live_accounts: bool = False
    api_secret: str = Field(default="", exclude=True, repr=False)

    @field_validator("allow_live_accounts")
    @classmethod
    def _forbid_live_accounts(cls, v: bool) -> bool:
        if v:
            raise ValueError("Live account execution is permanently prohibited in research mode.")
        return False


class CanonicalGrantV3(BaseModel):
    model_config = ConfigDict(frozen=True)

    schema_version: int = 3
    grant_id: str
    account_trade_mode: int  # 0 = DEMO, 2 = REAL (prohibited)
    symbol: str
    side: str  # "BUY" or "SELL"
    volume: float
    stop_loss: float
    take_profit: float
    hmac_hex: str = ""

    def canonical_payload(self) -> str:
        return "|".join(
            [
                f"v={self.schema_version}",
                f"id={self.grant_id}",
                f"mode={self.account_trade_mode}",
                f"sym={self.symbol}",
                f"side={self.side}",
                f"vol={self.volume:.4f}",
                f"sl={self.stop_loss:.5f}",
                f"tp={self.take_profit:.5f}",
            ]
        )


class OrderModificationRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    position_ticket: int
    side: str  # "BUY" or "SELL"
    current_sl: float
    new_sl: float


class ExecutionSafetyGate:
    """Fail-closed authorization gate with replay protection and anti-SL-widening."""

    def __init__(self, signing_key: bytes, config: ExecutionContainmentConfig | None = None) -> None:
        if len(signing_key) < 16:
            raise ValueError("signing_key must be at least 16 bytes")
        self._key = signing_key
        self.config = config or ExecutionContainmentConfig()
        self._consumed_grants: Set[str] = set()

    def sign_grant(self, grant: CanonicalGrantV3) -> CanonicalGrantV3:
        sig = hmac.new(self._key, grant.canonical_payload().encode("utf-8"), hashlib.sha256).hexdigest()
        return grant.model_copy(update={"hmac_hex": sig})

    def authorize_grant(self, grant: CanonicalGrantV3) -> tuple[bool, str]:
        if not self.config.execution_enabled:
            return False, "REJECTED_EXECUTION_DISABLED"
        if grant.schema_version != 3:
            return False, "REJECTED_LEGACY_GRANT_SCHEMA"
        if grant.account_trade_mode != 0:
            return False, "REJECTED_LIVE_ACCOUNT_PROHIBITED"
        if grant.grant_id in self._consumed_grants:
            return False, "REJECTED_REPLAY_GRANT_ALREADY_CONSUMED"
        expected = hmac.new(self._key, grant.canonical_payload().encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, grant.hmac_hex):
            return False, "REJECTED_INVALID_HMAC_SIGNATURE"
        self._consumed_grants.add(grant.grant_id)
        return True, "AUTHORIZED_DEMO_SINGLE_USE"

    @staticmethod
    def validate_sl_modification(req: OrderModificationRequest) -> tuple[bool, str]:
        if req.position_ticket <= 0:
            return False, "REJECTED_INVALID_POSITION_TICKET"
        side = req.side.upper()
        if side == "BUY" and req.new_sl < req.current_sl:
            return False, "REJECTED_ANTI_SL_WIDENING_BUY"
        if side == "SELL" and req.new_sl > req.current_sl:
            return False, "REJECTED_ANTI_SL_WIDENING_SELL"
        return True, "ALLOWED_SL_TIGHTEN_OR_HOLD"
