#!/usr/bin/env bash
# Postgres 17 with pgvector in Apple's `container` tool (the engine behind Davit).
# Same image Auto Ontology's own compose file uses. Only the database is needed.
#
#   POSTGRES_PASSWORD=choose-one bash scripts/module0/postgres_container.sh up
#   bash scripts/module0/postgres_container.sh status | down | logs | psql | destroy
#
# Written from Apple's container documentation, not run on a Mac by the author.
# If a flag is rejected, `container run --help` shows the current spelling.
set -euo pipefail

NAME="${SAP_LIFT_PG_NAME:-sap-lift-postgres}"
VOLUME="${SAP_LIFT_PG_VOLUME:-sap_lift_pg}"
IMAGE="${SAP_LIFT_PG_IMAGE:-pgvector/pgvector:pg17}"
PORT="${POSTGRES_PORT:-5432}"
USER_NAME="${POSTGRES_USER:-postgres}"
DB="${POSTGRES_DATABASE:-auto_ontology}"
MEMORY="${SAP_LIFT_PG_MEMORY:-1G}"   # each container is its own small VM; this is its RAM
CPUS="${SAP_LIFT_PG_CPUS:-2}"

command -v container >/dev/null || { echo "Apple's container tool is not on PATH. Open Davit once and let it install the platform, or: brew install container" >&2; exit 1; }

case "${1:-}" in
  up)
    : "${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD}"
    container system start >/dev/null 2>&1 || true
    container volume create "$VOLUME" >/dev/null 2>&1 || true
    # PGDATA goes one level below the mount: an ext4 volume has a lost+found folder
    # in its root, and initdb refuses a data directory that is not empty.
    container run -d --name "$NAME" \
      -e POSTGRES_USER="$USER_NAME" -e POSTGRES_PASSWORD="$POSTGRES_PASSWORD" -e POSTGRES_DB="$DB" \
      -e PGDATA=/var/lib/postgresql/data/pgdata \
      -p "127.0.0.1:${PORT}:5432" \
      -v "$VOLUME:/var/lib/postgresql/data" \
      -m "$MEMORY" -c "$CPUS" \
      "$IMAGE"
    for _ in $(seq 1 30); do
      if container exec "$NAME" pg_isready -U "$USER_NAME" -d "$DB" >/dev/null 2>&1; then
        echo "Postgres is ready on localhost:${PORT} (database ${DB}, user ${USER_NAME})"; exit 0
      fi
      sleep 2
    done
    echo "Postgres did not become ready in 60 s. See: bash $0 logs" >&2; exit 1 ;;
  status)  container ls --all | grep -E "NAME|$NAME" || true
           container exec "$NAME" pg_isready -U "$USER_NAME" -d "$DB" ;;
  logs)    container logs "$NAME" ;;
  psql)    container exec -it "$NAME" psql -U "$USER_NAME" -d "$DB" ;;
  down)    container stop "$NAME" ;;
  destroy) container stop "$NAME" 2>/dev/null || true
           container delete "$NAME" 2>/dev/null || true
           container volume delete "$VOLUME" ;;
  *) echo "usage: $0 up|status|logs|psql|down|destroy" >&2; exit 2 ;;
esac
