.PHONY: install dev backend frontend test build

install:
	cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
	cd frontend && npm install

backend:
	cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000

frontend:
	cd frontend && npm run dev

# Runs both; Ctrl+C stops both.
dev:
	./scripts/dev.sh

test:
	cd backend && .venv/bin/python -m pytest -q
	cd backend && EMBEDDINGS=hash .venv/bin/python -m pytest -q

build:
	cd frontend && npm run build
