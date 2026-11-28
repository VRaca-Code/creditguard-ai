# CreditGuard AI. Commands work without Docker; `make demo` and `make build` need Docker.
PY ?= python3
ESBUILD ?= ./frontend/node_modules/.bin/esbuild
export PYTHONPATH := $(CURDIR)

.PHONY: setup setup-langgraph frontend dev test test-all evaluate seed demo build lockfiles clean

setup:            ## base dependencies (Python) and the frontend
	$(PY) -m pip install -r requirements.txt
	cd frontend && npm install && npm run build

setup-langgraph:  ## LangGraph, LangChain, checkpoint savers
	$(PY) -m pip install -r requirements-langgraph.txt

frontend:         ## rebuild the frontend into creditguard/static/app
	cd frontend && ESBUILD=$(abspath $(ESBUILD)) sh build.sh

dev:              ## standalone development server: demo identity provider, independent validation not performed
	AUTH_MODE=demo VALIDATOR_MODE=not_performed CREDITGUARD_UAAS_TOKEN=$${CREDITGUARD_UAAS_TOKEN:-$$($(PY) -c 'import secrets; print(secrets.token_hex(16))')} $(PY) -m uvicorn --factory creditguard.app:create_app --reload --port 8000

dev-mock:         ## development server with the labelled mock validator (development and regression only)
	AUTH_MODE=demo VALIDATOR_MODE=mock CREDITGUARD_UAAS_TOKEN=$${CREDITGUARD_UAAS_TOKEN:-$$($(PY) -c 'import secrets; print(secrets.token_hex(16))')} $(PY) -m uvicorn --factory creditguard.app:create_app --reload --port 8000

acceptance:       ## standalone acceptance suite A-H (LangGraph parts report BLOCKED where it is not installed)
	$(PY) -m pytest -q -rs tests/acceptance

test:             ## everything that runs without external services (skips are listed, never counted as passes)
	$(PY) -m pytest -q -rs tests --ignore=tests/live

test-all: test    ## plus the opt-in live suites (need keys and UAAS; they report BLOCKED otherwise)
	$(PY) -m pytest -q -rs tests/live

evaluate:         ## labelled evaluation against the mock (add ARGS=--real with UAAS access)
	$(PY) scripts/run_evaluation.py $(ARGS)

seed:             ## run the eight synthetic scenarios through a running server (BASE=http://localhost:8000)
	$(PY) scripts/seed_demo.py --base $${BASE:-http://localhost:8000}

demo:             ## the demonstration stack (backend, PostgreSQL for checkpoints) in Docker
	docker compose -f docker-compose.demo.yml up --build

build:            ## the production image
	docker build -t creditguard-ai .

lockfiles:        ## hashed lockfiles (needs network access)
	$(PY) -m pip install uv && uv pip compile --generate-hashes requirements.txt -o requirements.lock && \
	  uv pip compile --generate-hashes requirements.txt requirements-langgraph.txt -o requirements-langgraph.lock
	cd frontend && npm install --package-lock-only

clean:
	rm -rf .pytest_cache creditguard-demo-signing-key.pem
