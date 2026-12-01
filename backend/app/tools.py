"""Mock tools the agent chains together. Each is async, has simulated latency,
and supports fault injection so we can demo retries and graceful fallbacks."""
from __future__ import annotations

import asyncio
import hashlib
import random
import time
import uuid
from dataclasses import dataclass, field

from . import config, mockdb
from .rag.store import get_store


class ToolError(Exception):
    """Transient upstream failure (timeouts, 5xx). Safe to retry."""


class ToolFatal(Exception):
    """Non-retryable failure (bad input, not found)."""


@dataclass
class Faults:
    tool_failure: str = "off"  # off | transient | persistent
    tool_failure_target: str = "get_contract_status"
    llm_timeout: bool = False
    llm_rate_limit: bool = False
    # attempts seen per tool in this turn, used by the transient mode
    _seen: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict | None) -> "Faults":
        d = d or {}
        return cls(
            tool_failure=d.get("tool_failure", "off") or "off",
            tool_failure_target=d.get("tool_failure_target") or "get_contract_status",
            llm_timeout=bool(d.get("llm_timeout")),
            llm_rate_limit=bool(d.get("llm_rate_limit")),
        )

    def maybe_fail(self, tool: str) -> None:
        n = self._seen.get(tool, 0) + 1
        self._seen[tool] = n
        if tool == self.tool_failure_target:
            if self.tool_failure == "persistent":
                raise ToolError(f"{tool}: upstream 503 Service Unavailable (injected)")
            if self.tool_failure == "transient" and n <= 2:
                raise ToolError(f"{tool}: upstream timeout (injected, attempt {n})")
        rate = config.settings.random_tool_failure_rate
        if rate and random.random() < rate:
            raise ToolError(f"{tool}: random injected failure")


async def _latency():
    base = config.settings.tool_latency_ms / 1000
    await asyncio.sleep(base * random.uniform(0.6, 1.4))


async def verify_identity(email: str, pin: str, faults: Faults) -> dict:
    await _latency()
    faults.maybe_fail("verify_identity")
    acc = mockdb.EMAIL_INDEX.get((email or "").strip().lower())
    if not acc or mockdb.CUSTOMERS[acc]["pin"] != str(pin).strip():
        return {"verified": False, "reason": "email and PIN do not match our records"}
    c = mockdb.CUSTOMERS[acc]
    return {"verified": True, "account_id": acc, "name": c["name"], "company": c["company"]}


async def get_subscription_tier(account_id: str, faults: Faults) -> dict:
    await _latency()
    faults.maybe_fail("get_subscription_tier")
    c = mockdb.CUSTOMERS.get(account_id)
    if not c:
        raise ToolFatal("unknown account")
    return {**c["subscription"], "last_invoice": c["last_invoice"], "sso_enforced": c["sso_enforced"], "incident": c["incident"]}


async def get_contract_status(account_id: str, faults: Faults) -> dict:
    await _latency()
    faults.maybe_fail("get_contract_status")
    c = mockdb.CUSTOMERS.get(account_id)
    if not c:
        raise ToolFatal("unknown account")
    return dict(c["contract"])


async def fetch_tier_docs(tier: str, topic: str, faults: Faults) -> dict:
    await _latency()
    faults.maybe_fail("fetch_tier_docs")
    hits, ms = get_store().search(topic, top_k=3, tier=tier)
    return {"tier": tier, "topic": topic, "docs": [h.to_dict() for h in hits], "search_ms": round(ms, 1)}


ACTION_PREFIX = {"issue_refund": "RF", "apply_credit": "CR", "cancel_plan": "CX", "reset_2fa": "SEC"}


def idempotency_key(account_id: str, action: str, ref: str) -> str:
    return hashlib.sha256(f"{account_id}|{action}|{ref}".encode()).hexdigest()[:16]


async def execute_action(action: str, account_id: str, params: dict, idem_key: str, faults: Faults) -> dict:
    """Simulated side effect. Idempotent: the same key returns the original result,
    so a retry after a timeout can never double refund."""
    await _latency()
    if idem_key in mockdb.ACTIONS:
        return {**mockdb.ACTIONS[idem_key], "replayed": True}
    faults.maybe_fail("execute_action")
    if action not in ACTION_PREFIX:
        raise ToolFatal(f"unsupported action {action}")
    ref = f"{ACTION_PREFIX[action]}-{uuid.uuid4().hex[:6].upper()}"
    result = {
        "action": action,
        "account_id": account_id,
        "reference": ref,
        "status": "completed",
        "params": params,
        "executed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "replayed": False,
    }
    mockdb.ACTIONS[idem_key] = result
    return result


def create_ticket(reason: str, category: str, session_id: str, account_id: str | None, summary: str) -> dict:
    tid = f"TCK-{uuid.uuid4().hex[:6].upper()}"
    t = {"ticket_id": tid, "reason": reason, "category": category, "session_id": session_id, "account_id": account_id, "summary": summary[:500]}
    mockdb.TICKETS[tid] = t
    return t
