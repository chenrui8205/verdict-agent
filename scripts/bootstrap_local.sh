#!/usr/bin/env bash
# Verdict local bootstrap — Postgres 16 + pgvector + Redis, run NATIVELY (Homebrew
# or OrbStack), no Docker Desktop. Milestone 0 (the eval harness) needs NEITHER of
# these — it lands real data into parquet and runs the eval. This script provisions
# the stores used by M1+ (ingestion DB, LangGraph PostgresSaver, Redis pub/sub +
# Celery broker). It degrades gracefully and never hard-fails the M0 path.
set -uo pipefail

say() { printf '\033[1m[bootstrap]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[bootstrap]\033[0m %s\n' "$*"; }

# 1) Python deps (uv manages a local 3.11 + venv)
if command -v uv >/dev/null 2>&1; then
  say "syncing Python deps via uv…"
  uv sync || warn "uv sync failed — fix before running the eval"
else
  warn "uv not found. Install: curl -LsSf https://astral.sh/uv/install.sh | sh"
fi

# 2) Postgres 16 + pgvector + Redis (only needed for M1+)
PG_OK=0; REDIS_OK=0
if command -v brew >/dev/null 2>&1; then
  say "Homebrew detected — provisioning Postgres + pgvector + Redis"
  brew list postgresql@16 >/dev/null 2>&1 || brew install postgresql@16
  brew list pgvector      >/dev/null 2>&1 || brew install pgvector
  brew list redis         >/dev/null 2>&1 || brew install redis
  brew services start postgresql@16 >/dev/null 2>&1 && PG_OK=1
  brew services start redis          >/dev/null 2>&1 && REDIS_OK=1
elif command -v orbctl >/dev/null 2>&1 || command -v orb >/dev/null 2>&1; then
  say "OrbStack detected — start Postgres/Redis machines per docs/INFRA.md"
else
  warn "No Homebrew or OrbStack found."
  warn "  brew:     /bin/bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\""
  warn "  orbstack: https://orbstack.dev"
  warn "M0 (the eval harness) does NOT need Postgres/Redis — you can proceed:"
  warn "  uv run python -m verdict.eval.build_kalshi"
  warn "  uv run python -m verdict.eval.build_uma"
  warn "  uv run python -m verdict.eval.run"
fi

# 3) DB + pgvector extension
if [ "$PG_OK" = 1 ] && command -v createdb >/dev/null 2>&1; then
  createdb verdict 2>/dev/null && say "created database 'verdict'" || true
  psql -d verdict -c "create extension if not exists vector;" >/dev/null 2>&1 \
    && say "pgvector extension enabled" || warn "could not enable pgvector"
  say "DATABASE_URL=postgresql://localhost/verdict"
fi
[ "$REDIS_OK" = 1 ] && say "REDIS_URL=redis://localhost:6379/0"

say "done. For the M0 deliverable, run the two builders then: uv run python -m verdict.eval.run"
