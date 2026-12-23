.PHONY: install benchmark test backend frontend up demo-up demo-down

PYTHON := .venv/bin/python
PYTEST := .venv/bin/pytest
UVICORN := .venv/bin/uvicorn

install:
	python3 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r backend/requirements.txt
	npm --prefix frontend install

benchmark:
	$(PYTHON) -m experiments.prepare_rcaeval --generate-benchmark --count 120
	$(PYTHON) -m experiments.train_and_evaluate

test:
	$(PYTEST) -v
	npm --prefix frontend run build

backend:
	$(UVICORN) backend.app.main:app --host 0.0.0.0 --port 8000 --reload

frontend:
	npm --prefix frontend run dev -- --host 0.0.0.0 --port 5173

up:
	docker compose up --build

demo-up:
	docker compose -f demo_app/docker-compose.yml up -d --build

demo-down:
	docker compose -f demo_app/docker-compose.yml down
