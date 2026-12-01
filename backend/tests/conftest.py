import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Offline, fast, deterministic test settings. EMBEDDINGS can be overridden to "hash"
# to run the whole suite without the fastembed model download.
os.environ.setdefault("EMBEDDINGS", "auto")
os.environ.update({
    "LLM_PROVIDER": "mock",
    "MOCK_TOKEN_DELAY_S": "0",
    "TOOL_LATENCY_MS": "2",
    "TOOL_BACKOFF_BASE_S": "0.01",
    "LLM_BACKOFF_BASE_S": "0.01",
    "LLM_SIM_TIMEOUT_S": "0.05",
    "SESSION_STORE_PATH": "",
    "RATE_LIMIT_CAPACITY": "50",
})

from app import config, mockdb  # noqa: E402
from app.llm import reset_llm  # noqa: E402
from app.rag import store  # noqa: E402
from app.session import get_sessions, reset_sessions  # noqa: E402

config.reload_settings()


@pytest.fixture(autouse=True)
def _fresh_state():
    reset_sessions()
    reset_llm()
    mockdb.reset_state()
    yield


@pytest.fixture(scope="session")
def policy_store():
    return store.get_store()


@pytest.fixture
def session_id(policy_store):
    return get_sessions().create().session_id


class Recorder:
    def __init__(self):
        self.events = []

    def __call__(self, event, data):
        self.events.append((event, data))

    def of(self, kind):
        return [d for e, d in self.events if e == kind]

    @property
    def text(self):
        return "".join(d["text"] for d in self.of("token"))

    def steps(self, status=None):
        return [(d["name"], d["status"]) for d in self.of("step") if status is None or d["status"] == status]


@pytest.fixture
def rec():
    return Recorder()
