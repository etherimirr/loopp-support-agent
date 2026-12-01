import json

from fastapi.testclient import TestClient

from app.main import app


def parse_sse(raw: str):
    out = []
    for block in raw.strip().split("\n\n"):
        ev, data = None, None
        for line in block.splitlines():
            if line.startswith("event: "):
                ev = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        if ev:
            out.append((ev, data))
    return out


def test_health_and_session():
    with TestClient(app) as c:
        h = c.get("/api/health").json()
        assert h["ok"] and h["llm_provider"] == "mock" and h["chunks"] > 30
        s = c.post("/api/sessions").json()
        assert s["session_id"] and not s["verified"]


def test_sse_event_sequence():
    with TestClient(app) as c:
        sid = c.post("/api/sessions").json()["session_id"]
        with c.stream("POST", "/api/chat", json={"session_id": sid, "message": "How long do card refunds take?", "mode": "chat"}) as r:
            assert r.status_code == 200
            assert r.headers["content-type"].startswith("text/event-stream")
            events = parse_sse(r.read().decode())
        kinds = [e for e, _ in events]
        assert kinds[0] == "meta" and kinds[-1] == "done"
        for k in ["step", "token", "citation", "metrics", "trace", "state"]:
            assert k in kinds, k
        assert kinds.index("token") < kinds.index("metrics") < kinds.index("done")
        state = c.get(f"/api/sessions/{sid}").json()
        assert len(state["messages"]) == 2 and state["traces"]


def test_rate_limit_returns_429(monkeypatch):
    from app import main

    monkeypatch.setattr(main, "limiter", main.TokenBucketLimiter(2, 0.0001))
    with TestClient(app) as c:
        sid = c.post("/api/sessions").json()["session_id"]
        codes = []
        for _ in range(3):
            r = c.post("/api/chat", json={"session_id": sid, "message": "hi"})
            codes.append(r.status_code)
        assert codes == [200, 200, 429]
        assert "Retry-After" in r.headers
