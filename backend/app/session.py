"""Server-side session memory shared by chat and voice.

The browser only holds a session_id. Everything else (history, verified identity,
pending intents, traces) lives here, so switching between chat and voice is just
another turn on the same session. In-memory by default; set SESSION_STORE_PATH to
persist to a JSON file (survives restarts on a single instance).
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field

from . import config


@dataclass
class Identity:
    verified: bool = False
    account_id: str | None = None
    name: str | None = None
    email: str | None = None
    failed_attempts: int = 0


@dataclass
class Session:
    session_id: str
    created_at: float = field(default_factory=time.time)
    messages: list[dict] = field(default_factory=list)
    identity: Identity = field(default_factory=Identity)
    tier: str | None = None
    pending_intent: dict | None = None  # waiting for identity
    pending_confirmation: dict | None = None  # waiting for yes/no
    traces: list[dict] = field(default_factory=list)
    modes_used: list[str] = field(default_factory=list)

    def add_message(self, role: str, content: str, mode: str, turn_id: str, **extra) -> None:
        self.messages.append({"role": role, "content": content, "mode": mode, "turn_id": turn_id, "ts": time.time(), **extra})
        if mode not in self.modes_used:
            self.modes_used.append(mode)

    def history_for_llm(self, limit: int = 10) -> list[dict]:
        """Alternating user/assistant messages for the Messages API (mode-agnostic)."""
        out: list[dict] = []
        for m in self.messages[-limit:]:
            if m["role"] not in ("user", "assistant") or not m["content"].strip():
                continue
            if out and out[-1]["role"] == m["role"]:
                out[-1]["content"] += "\n" + m["content"]
            else:
                out.append({"role": m["role"], "content": m["content"]})
        while out and out[0]["role"] != "user":
            out.pop(0)
        return out

    def public_state(self) -> dict:
        return {
            "session_id": self.session_id,
            "verified": self.identity.verified,
            "customer_name": self.identity.name,
            "account_id": self.identity.account_id,
            "tier": self.tier,
            "pending_intent": (self.pending_intent or {}).get("intent"),
            "awaiting_confirmation": (self.pending_confirmation or {}).get("intent"),
            "modes_used": self.modes_used,
            "message_count": len(self.messages),
        }

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Session":
        d = dict(d)
        d["identity"] = Identity(**d.get("identity", {}))
        return cls(**d)


class SessionStore:
    def __init__(self, path: str = ""):
        self.path = path
        self._lock = threading.Lock()
        self._sessions: dict[str, Session] = {}
        if path and os.path.exists(path):
            try:
                with open(path) as f:
                    for sid, d in json.load(f).items():
                        self._sessions[sid] = Session.from_dict(d)
            except Exception:
                self._sessions = {}

    def create(self) -> Session:
        s = Session(session_id=uuid.uuid4().hex)
        self._sessions[s.session_id] = s
        self.save()
        return s

    def get(self, sid: str) -> Session | None:
        return self._sessions.get(sid)

    def get_or_create(self, sid: str | None) -> Session:
        if sid and sid in self._sessions:
            return self._sessions[sid]
        s = Session(session_id=sid or uuid.uuid4().hex)
        self._sessions[s.session_id] = s
        return s

    def save(self) -> None:
        if not self.path:
            return
        with self._lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump({k: v.to_dict() for k, v in self._sessions.items()}, f)
            os.replace(tmp, self.path)


_store: SessionStore | None = None


def get_sessions() -> SessionStore:
    global _store
    if _store is None:
        _store = SessionStore(config.settings.session_store_path)
    return _store


def reset_sessions() -> None:
    global _store
    _store = None
