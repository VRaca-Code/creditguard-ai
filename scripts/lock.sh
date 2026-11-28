#!/bin/sh
# Generate the committed dependency lockfiles (hash-pinned). Needs access to PyPI and the npm registry.
#   sh scripts/lock.sh && git add requirements.lock requirements-langgraph.lock web/package-lock.json frontend/package-lock.json
set -e
cd "$(dirname "$0")/.."
python -m pip install --quiet uv
uv pip compile --generate-hashes --python-version 3.12 requirements.txt -o requirements.lock
uv pip compile --generate-hashes --python-version 3.12 requirements.txt requirements-langgraph.txt -o requirements-langgraph.lock
(cd web && npm install --package-lock-only --no-audit --no-fund)
(cd frontend && npm install --package-lock-only --no-audit --no-fund)
echo "lockfiles written: requirements.lock requirements-langgraph.lock web/package-lock.json frontend/package-lock.json"
