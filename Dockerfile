# FastAPI backend. Installs only the hash-locked dependencies (requirements-langgraph.lock, which includes the base
# requirements); without the lockfile the build stops instead of resolving unpinned versions. Non-root runtime.
FROM python:3.12-slim AS runtime
WORKDIR /app
RUN useradd --create-home --uid 10001 creditguard && mkdir -p /data && chown creditguard /data
COPY requirements-langgraph.lock* ./
RUN test -f requirements-langgraph.lock || { echo "requirements-langgraph.lock is missing: run scripts/lock.sh (or the CI lockfiles job) and commit it" >&2; exit 1; } \
 && pip install --no-cache-dir --require-hashes -r requirements-langgraph.lock
COPY creditguard ./creditguard
COPY migrations ./migrations
COPY alembic.ini ./
COPY uaas ./uaas
COPY evaluation ./evaluation
ENV APP_ENV=staging PYTHONUNBUFFERED=1 ORCHESTRATOR=langgraph CHECKPOINTER=postgres VALIDATOR_MODE=not_performed
USER creditguard
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/ready')"
# Config errors (missing key for a live provider, an unmigrated database, mock validation in production) stop
# the container at startup.
CMD ["uvicorn", "--factory", "creditguard.api.fastapi_app:create_app", "--host", "0.0.0.0", "--port", "8000"]
