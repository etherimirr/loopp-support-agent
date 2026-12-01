"""Deterministic eligibility rules. The LLM never decides whether money moves:
these rules do, using tool facts, and each decision points at the policy chunk
that justifies it (doc_id, section keyword)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass
class Decision:
    intent: str
    eligible: bool
    action: str | None = None
    params: dict = field(default_factory=dict)
    idem_ref: str = ""
    needs_confirmation: bool = False
    escalate: str | None = None  # category for a human ticket, if any
    summary: str = ""  # customer-facing explanation (facts only, citations added by caller)
    cites: list[tuple[str, str]] = field(default_factory=list)  # (doc_id, section keyword)
    confirm_prompt: str = ""

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


def _days_since(iso: str | None) -> int | None:
    return (date.today() - date.fromisoformat(iso)).days if iso else None


def _money(x: float) -> str:
    return f"${x:,.2f}"


def decide(intent: str, sub: dict, contract: dict) -> Decision:
    tier = sub["tier"]
    cycle = sub.get("billing_cycle")
    inv = sub.get("last_invoice")

    if intent == "refund_request":
        if tier == "free":
            return Decision(intent, False, summary="Your workspace is on the Free plan, which is never billed, so there is no charge to refund.",
                            cites=[("refund-policy", "Free tier")])
        if tier == "enterprise":
            return Decision(intent, False, escalate="account_manager",
                            summary="Enterprise billing is governed by your signed agreement, so refunds cannot be issued through support. I have asked your account manager to review it. If uptime was missed, you may be eligible for SLA service credits instead.",
                            cites=[("refund-policy", "Enterprise plans")])
        if not inv:
            return Decision(intent, False, summary="I could not find an invoice on this account to refund.", cites=[("refund-policy", "Pro monthly")])
        if inv["status"] != "paid":
            return Decision(intent, False,
                            summary=f"Your latest invoice {inv['id']} ({_money(inv['amount'])}) has not been paid yet, so there is nothing to refund. Updating the payment method triggers an immediate retry.",
                            cites=[("billing-and-plans", "Failed payments")])
        age = _days_since(inv["date"])
        window = 14 if cycle == "monthly" else 30
        section = "Pro monthly" if cycle == "monthly" else "Pro annual"
        if age is not None and age <= window:
            return Decision(intent, True, action="issue_refund",
                            params={"invoice_id": inv["id"], "amount": inv["amount"], "currency": "USD"},
                            idem_ref=inv["id"],
                            summary=f"Invoice {inv['id']} for {_money(inv['amount'])} is {age} days old, inside the {window} day refund window for Pro {cycle} plans.",
                            cites=[("refund-policy", section), ("refund-policy", "How refunds are processed")])
        return Decision(intent, False,
                        summary=f"Invoice {inv['id']} is {age} days old, which is outside the {window} day refund window for Pro {cycle} plans. You can cancel to stop the next renewal.",
                        cites=[("refund-policy", section)])

    if intent == "apply_credit":
        inc = sub.get("incident")
        if tier == "free":
            return Decision(intent, False, summary="The Free plan has no uptime commitment, so service credits do not apply.", cites=[("sla-uptime-credits", "Uptime commitments")])
        if not inc:
            return Decision(intent, False, summary="I do not see a qualifying incident on your account for the current or last month, so there is no credit to apply. If you saw an outage, I can open a ticket so the team checks it against the status page.",
                            cites=[("sla-uptime-credits", "How to claim")])
        if tier == "enterprise":
            up = inc["uptime_pct"]
            pct = 0 if up >= 99.95 else 10 if up >= 99.0 else 25 if up >= 95.0 else 50
            if pct == 0:
                return Decision(intent, False, summary=f"Uptime was {up} percent, which meets the 99.95 percent SLA.", cites=[("sla-uptime-credits", "Enterprise service credits")])
            amount = round(sub.get("monthly_fee", 0) * pct / 100, 2)
            return Decision(intent, True, action="apply_credit",
                            params={"amount": amount, "percent": pct, "reason": f"SLA miss {inc['month']} ({up}% uptime)"},
                            idem_ref=f"sla-{inc['month']}",
                            summary=f"Monthly uptime {inc['month']} was {up} percent, below the 99.95 percent SLA, which earns a {pct} percent service credit ({_money(amount)}) on your next invoice.",
                            cites=[("sla-uptime-credits", "Enterprise service credits")])
        if inc["outage_hours"] > 4:
            week = sub["price_per_period"] / (52 if cycle == "annual" else 4.33)
            amount = round(week, 2)
            return Decision(intent, True, action="apply_credit",
                            params={"amount": amount, "reason": f"goodwill credit for {inc['outage_hours']}h outage {inc['month']}"},
                            idem_ref=f"goodwill-{inc['month']}",
                            summary=f"The incident {inc['month']} lasted {inc['outage_hours']} hours, longer than 4 hours, so a one-time goodwill credit equal to 1 week of your subscription ({_money(amount)}) applies.",
                            cites=[("sla-uptime-credits", "Pro goodwill credits")])
        return Decision(intent, False, summary="The incident on your account was shorter than 4 hours, so it does not qualify for a goodwill credit.", cites=[("sla-uptime-credits", "Pro goodwill credits")])

    if intent == "cancel_plan":
        if tier == "free":
            return Decision(intent, False, summary="You are on the Free plan, so there is no paid subscription to cancel.", cites=[("billing-and-plans", "Upgrades and downgrades")])
        if tier == "enterprise" and contract["status"] == "active":
            return Decision(intent, False, escalate="account_manager",
                            summary=f"Your Enterprise plan is in a committed term until {contract['term_end']}, and it cannot be cancelled early through support. Your account manager can prepare an early termination quote; I have opened a ticket for them.",
                            cites=[("cancellation-contracts", "Enterprise contract terms")])
        end = contract.get("term_end") or "the end of the current period"
        note = " The outstanding balance stays payable." if contract["status"] == "past_due" else ""
        return Decision(intent, True, action="cancel_plan", needs_confirmation=True,
                        params={"effective": end, "tier": tier},
                        idem_ref=f"cancel-{end}",
                        summary=f"Cancelling stops the next renewal. You keep {tier.title()} features until {end}, then the workspace reverts to the Free tier limits, and no data is deleted.{note}",
                        cites=[("cancellation-contracts", "Cancelling a Pro plan")] if tier == "pro" else [("cancellation-contracts", "Expired contracts")],
                        confirm_prompt=f"Please confirm: should I cancel your {tier.title()} plan effective {end}? Reply yes or no.")

    if intent == "reset_2fa":
        if tier == "enterprise" and sub.get("sso_enforced"):
            return Decision(intent, False,
                            summary="Your workspace uses SAML SSO, so 2FA is managed by your company's identity provider and support cannot reset it. Please contact your IT administrator.",
                            cites=[("account-security-2fa", "Lost 2FA device")])
        if tier == "enterprise":
            return Decision(intent, False, escalate="admin_approval",
                            summary="For Enterprise workspaces without SSO, a 2FA reset needs approval from your workspace admin. I have opened a ticket to request that approval.",
                            cites=[("account-security-2fa", "Lost 2FA device")])
        return Decision(intent, True, action="reset_2fa", params={"sign_out_all_sessions": True}, idem_ref=f"2fa-{date.today().isoformat()}",
                        summary="Your identity is verified, so support can reset 2FA. The reset removes the old device, signs out all sessions, and you will enroll a new device at next login.",
                        cites=[("account-security-2fa", "Lost 2FA device")])

    if intent == "account_status":
        inv_txt = f" Your latest invoice is {inv['id']} for {_money(inv['amount'])} ({inv['status']})." if inv else ""
        return Decision(intent, False,
                        summary=f"You are on the {tier.title()} plan ({cycle} billing, {sub.get('seats')} seats). Contract status: {contract['status']} ({contract['type']}).{inv_txt}",
                        cites=[("billing-and-plans", "Plan comparison")])

    return Decision(intent, False, summary="I am not able to do that automatically.", escalate="unsupported")
