#!/bin/sh
set -e

echo "Applying database migrations..."
alembic upgrade head
echo "Database migrations completed."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
