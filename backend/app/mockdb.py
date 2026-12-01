"""In-memory mock of the systems a support agent would call: identity, billing, contracts, actions."""
from __future__ import annotations

from datetime import date, timedelta

TODAY = date.today()


def _d(days_ago: int) -> str:
    return (TODAY - timedelta(days=days_ago)).isoformat()


def _future(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


CUSTOMERS = {
    "ACC-1001": {
        "name": "Ava Chen",
        "email": "ava@example.com",
        "pin": "4821",
        "company": "Brightline Studio",
        "subscription": {"tier": "pro", "billing_cycle": "monthly", "seats": 8, "price_per_period": 96.00, "currency": "USD"},
        "contract": {"status": "active", "type": "month-to-month", "term_end": _future(24), "auto_renew": True, "early_termination_fee": 0.0},
        "last_invoice": {"id": "INV-2041", "amount": 96.00, "date": _d(6), "status": "paid"},
        "incident": None,
        "sso_enforced": False,
    },
    "ACC-1002": {
        "name": "Marcus Lee",
        "email": "marcus@globex.example",
        "pin": "1357",
        "company": "Globex Corp",
        "subscription": {"tier": "enterprise", "billing_cycle": "annual", "seats": 120, "price_per_period": 108000.00, "monthly_fee": 9000.00, "currency": "USD"},
        "contract": {"status": "active", "type": "36-month committed", "term_end": _future(210), "auto_renew": True, "early_termination_fee": 31500.00},
        "last_invoice": {"id": "INV-1888", "amount": 108000.00, "date": _d(155), "status": "paid"},
        "incident": {"month": "last month", "uptime_pct": 99.4, "outage_hours": 4.3},
        "sso_enforced": True,
    },
    "ACC-1003": {
        "name": "Priya Patel",
        "email": "priya@example.com",
        "pin": "2468",
        "company": "Patel Design",
        "subscription": {"tier": "free", "billing_cycle": "none", "seats": 3, "price_per_period": 0.0, "currency": "USD"},
        "contract": {"status": "none", "type": "free plan", "term_end": None, "auto_renew": False, "early_termination_fee": 0.0},
        "last_invoice": None,
        "incident": None,
        "sso_enforced": False,
    },
    "ACC-1004": {
        "name": "Diego Ramos",
        "email": "diego@example.com",
        "pin": "9753",
        "company": "Ramos Logistics",
        "subscription": {"tier": "pro", "billing_cycle": "annual", "seats": 15, "price_per_period": 1800.00, "currency": "USD"},
        "contract": {"status": "past_due", "type": "annual", "term_end": _future(345), "auto_renew": True, "early_termination_fee": 0.0},
        "last_invoice": {"id": "INV-2103", "amount": 1800.00, "date": _d(20), "status": "unpaid"},
        "incident": {"month": "this month", "uptime_pct": 99.3, "outage_hours": 5.0},
        "sso_enforced": False,
    },
    "ACC-1005": {
        "name": "Sam Okafor",
        "email": "sam@initech.example",
        "pin": "8642",
        "company": "Initech",
        "subscription": {"tier": "enterprise", "billing_cycle": "annual", "seats": 60, "price_per_period": 54000.00, "monthly_fee": 4500.00, "currency": "USD"},
        "contract": {"status": "expired", "type": "12-month committed", "term_end": _d(10), "auto_renew": False, "early_termination_fee": 0.0},
        "last_invoice": {"id": "INV-1702", "amount": 54000.00, "date": _d(375), "status": "paid"},
        "incident": None,
        "sso_enforced": False,
    },
}

EMAIL_INDEX = {c["email"]: acc for acc, c in CUSTOMERS.items()}

# Executed actions keyed by idempotency key (simulates the billing system's ledger).
ACTIONS: dict[str, dict] = {}
TICKETS: dict[str, dict] = {}


def demo_accounts() -> list[dict]:
    return [
        {
            "name": c["name"],
            "email": c["email"],
            "pin": c["pin"],
            "tier": c["subscription"]["tier"],
            "billing_cycle": c["subscription"]["billing_cycle"],
            "contract": c["contract"]["status"],
            "try": {
                "ACC-1001": "Refund my last invoice (eligible, within 14 days)",
                "ACC-1002": "Apply my SLA credit / try to cancel (committed term blocks it)",
                "ACC-1003": "Ask for a refund on the Free plan (nothing billed)",
                "ACC-1004": "Refund (invoice unpaid) or outage goodwill credit",
                "ACC-1005": "Reset 2FA (needs admin approval), expired contract",
            }[acc],
        }
        for acc, c in CUSTOMERS.items()
    ]


def reset_state() -> None:
    ACTIONS.clear()
    TICKETS.clear()
