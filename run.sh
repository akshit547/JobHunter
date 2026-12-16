#!/usr/bin/env bash
# One command to set up and run JobPilot:  ./run.sh
# Creates .venv, installs deps (first run only), creates .env from the example, starts the server.
set -euo pipefail
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
if [ ! -d .venv ]; then
  echo "Creating virtualenv…"; $PY -m venv .venv
fi
if [ ! -f .venv/.deps-ok ] || [ requirements.txt -nt .venv/.deps-ok ]; then
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install -q -r requirements.txt
  if [ "${JOBPILOT_LITE:-0}" != "1" ]; then
    echo "Installing local embeddings (sentence-transformers, CPU). Set JOBPILOT_LITE=1 to skip."
    .venv/bin/pip install -q -r requirements-ml.txt --extra-index-url https://download.pytorch.org/whl/cpu \
      || echo "sentence-transformers install failed — falling back to built-in TF-IDF embeddings."
  fi
  touch .venv/.deps-ok
fi
[ -f .env ] || { cp .env.example .env; echo "Created .env (mock mode). Add API keys there when you have them."; }
PORT=${PORT:-$(grep -E "^PORT=" .env | cut -d= -f2 || true)}; PORT=${PORT:-8000}
if [ "${1:-}" = "test" ]; then exec .venv/bin/pytest -q; fi
echo "JobPilot running at http://localhost:${PORT}  (Ctrl+C to stop)"
exec .venv/bin/uvicorn app.main:app --host "${HOST:-127.0.0.1}" --port "$PORT"
