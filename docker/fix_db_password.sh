#!/bin/bash
# Diagnostic and recovery script for the postgres password mismatch
# that occurred when v0.6 fixed the env_file loading.
#
# Usage:
#   bash docker/fix_db_password.sh diagnose      # see what's wrong
#   bash docker/fix_db_password.sh sync-to-env   # set DB password to match .env (preserves data)
#   bash docker/fix_db_password.sh use-default   # set .env to use default 'alloyforge' password
#   bash docker/fix_db_password.sh reset         # wipe DB volume and start fresh (LOSES DATA)

set -e

cd "$(dirname "$0")/.."  # go to project root

case "${1:-diagnose}" in

  diagnose)
    echo "=== Postgres password diagnostic ==="
    echo
    echo "1. What's in your .env file:"
    if [ -f .env ]; then
      grep -E "^(DB_USER|DB_PASSWORD|DB_NAME)" .env || echo "  (no DB_* lines found)"
    else
      echo "  ERROR: .env file not found in $(pwd)"
    fi
    echo
    echo "2. What postgres container sees:"
    if docker ps --format '{{.Names}}' | grep -q alloyforge_postgres; then
      docker exec alloyforge_postgres env | grep POSTGRES_ || echo "  (no POSTGRES_ vars)"
    else
      echo "  postgres container is not running"
    fi
    echo
    echo "3. What backend container sees:"
    if docker ps --format '{{.Names}}' | grep -q alloyforge_backend; then
      docker exec alloyforge_backend env | grep -E "^(DB_|POSTGRES_)" || echo "  (no DB_* vars)"
    elif docker ps -a --format '{{.Names}}' | grep -q alloyforge_backend; then
      echo "  backend container exists but is stopped (likely restart loop)"
      echo "  Last 5 backend log lines:"
      docker compose -f docker/docker-compose.yml logs backend --tail 5 2>/dev/null | sed 's/^/    /'
    else
      echo "  backend container does not exist"
    fi
    echo
    echo "4. Postgres volume:"
    if docker volume ls | grep -q alloyforge_alloyforge_pgdata; then
      echo "  Volume exists: alloyforge_alloyforge_pgdata"
      echo "  (this is where the existing password hash is stored)"
    else
      echo "  No volume yet — fresh install"
    fi
    echo
    echo "=== Recommended next step ==="
    echo "If you have important data (RAG chunks, custom alloys, imports):"
    echo "  bash docker/fix_db_password.sh sync-to-env"
    echo
    echo "If you don't mind starting fresh:"
    echo "  bash docker/fix_db_password.sh reset"
    ;;

  sync-to-env)
    echo "=== Sync DB password to match .env (preserves data) ==="
    echo
    if [ ! -f .env ]; then
      echo "ERROR: .env file not found"
      exit 1
    fi
    NEW_PASS=$(grep -E "^DB_PASSWORD=" .env | head -1 | cut -d= -f2- | tr -d '"' | tr -d "'")
    if [ -z "$NEW_PASS" ]; then
      echo "ERROR: DB_PASSWORD not set in .env"
      exit 1
    fi
    echo "Will set DB password for user 'alloyforge' to the value from .env."
    echo "Password preview: ${NEW_PASS:0:3}***${NEW_PASS: -3}"
    echo
    read -p "Continue? (y/N) " ans
    if [ "$ans" != "y" ] && [ "$ans" != "Y" ]; then
      echo "Cancelled"
      exit 0
    fi

    cd docker
    echo "Stopping backend (it's in restart loop)..."
    docker compose stop backend ui 2>/dev/null || true
    cd ..

    echo "Setting password via psql..."
    # Try as alloyforge first (if old password works), then as postgres superuser
    OLD_PASS="alloyforge"  # the default that was probably used at init
    if docker exec -e PGPASSWORD="$OLD_PASS" alloyforge_postgres psql -U alloyforge -d alloyforge \
         -c "ALTER USER alloyforge WITH PASSWORD '$NEW_PASS';" 2>/dev/null; then
      echo "  Done (used default password 'alloyforge')"
    elif docker exec alloyforge_postgres psql -U postgres -d alloyforge \
         -c "ALTER USER alloyforge WITH PASSWORD '$NEW_PASS';" 2>/dev/null; then
      echo "  Done (used postgres superuser)"
    else
      echo "  FAILED. Possible reasons:"
      echo "    - Default password is something other than 'alloyforge'"
      echo "    - Postgres container not running (check 'docker ps')"
      echo "  Manual fix: docker exec -it alloyforge_postgres psql -U postgres"
      echo "  Then in psql: ALTER USER alloyforge WITH PASSWORD '<your password>';"
      exit 1
    fi

    echo
    echo "Starting backend and UI..."
    cd docker
    docker compose up -d backend ui

    echo
    echo "Waiting 30s for migration to complete..."
    sleep 30

    echo "Backend status:"
    docker compose logs backend --tail 10
    ;;

  use-default)
    echo "=== Set .env to use default password 'alloyforge' ==="
    echo
    echo "This modifies your .env to set DB_PASSWORD=alloyforge,"
    echo "matching what postgres was initialized with."
    echo
    read -p "Continue? (y/N) " ans
    if [ "$ans" != "y" ] && [ "$ans" != "Y" ]; then
      echo "Cancelled"
      exit 0
    fi

    if [ -f .env ]; then
      cp .env .env.bak.$(date +%s)
      sed -i 's/^DB_PASSWORD=.*/DB_PASSWORD=alloyforge/' .env
      echo "  .env updated (backup saved as .env.bak.*)"
    else
      echo "ERROR: .env not found"
      exit 1
    fi

    cd docker
    echo "Restarting all services..."
    docker compose down
    docker compose up -d
    sleep 20
    docker compose logs backend --tail 10
    ;;

  reset)
    echo "=== RESET DATABASE (WIPES ALL DATA) ==="
    echo
    echo "This will delete:"
    echo "  - All reference + custom + imported alloys"
    echo "  - All RAG chunks (you'll need to re-ingest books)"
    echo "  - All element price updates"
    echo
    read -p "Type 'reset' to confirm: " ans
    if [ "$ans" != "reset" ]; then
      echo "Cancelled"
      exit 0
    fi

    cd docker
    echo "Stopping all services..."
    docker compose down
    echo "Removing postgres volume..."
    docker volume rm alloyforge_alloyforge_pgdata 2>/dev/null || \
      echo "  (volume already gone)"
    echo "Starting fresh..."
    docker compose up -d --build
    sleep 30
    echo "Re-seeding reference alloys..."
    docker compose exec backend python -m scripts.seed_db
    echo
    echo "DONE. Now you'll need to re-ingest your books and materials:"
    echo "  docker exec alloyforge_backend python -m scripts.ingest_rag"
    echo "  docker exec alloyforge_backend python -m scripts.ingest_materials --file /app/data/markdown/materials2.txt"
    echo "  ... etc"
    ;;

  *)
    echo "Unknown command: $1"
    echo "Usage: $0 {diagnose|sync-to-env|use-default|reset}"
    exit 1
    ;;
esac
