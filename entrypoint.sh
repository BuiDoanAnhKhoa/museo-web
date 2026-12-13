#!/bin/sh
set -e

cd /app/backend

# If an external DATABASE_URL (e.g. PostgreSQL) is configured at runtime,
# ensure schema migrations and catalog data are initialized idempotently.
case "${DATABASE_URL:-}" in
  ""|sqlite:////app/backend/museum.db)
    ;;
  *)
    alembic upgrade head
    python -m scripts.import_dataset
    ;;
esac

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-7860}"
