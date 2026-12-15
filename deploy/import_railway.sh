#!/usr/bin/env bash
# Muta baza de date de pe Railway in Postgres-ul de pe Pi.
#
#   ./deploy/import_railway.sh 'postgresql://postgres:...@...proxy.rlwy.net:PORT/railway'
#
# URL-ul e DATABASE_PUBLIC_URL din serviciul Postgres de pe Railway (tab Variables).
# Ce e deja in baza de pe Pi se inlocuieste (--clean). Railway nu e atins: doar citim din el.
set -euo pipefail

URL="${1:?Da URL-ul public al bazei de pe Railway ca prim argument}"
cd "$(dirname "$0")/.."

DATA_DIR="$(grep -E '^DATA_DIR=' .env | cut -d= -f2-)"
PG_VERSION="$(grep -E '^PG_VERSION=' .env | cut -d= -f2- || true)"
PG_VERSION="${PG_VERSION:-17}"
[ -n "$DATA_DIR" ] || { echo "DATA_DIR lipseste din .env"; exit 1; }
mkdir -p "$DATA_DIR/backups"
DUMP="$DATA_DIR/backups/railway-import-$(date +%Y%m%d-%H%M).dump"

echo "==> pornesc baza locala, opresc aplicatia pe durata importului"
docker compose up -d db
docker compose stop app >/dev/null 2>&1 || true
until docker compose exec -T db pg_isready -U hj -d hikingjournal >/dev/null 2>&1; do sleep 2; done

echo "==> verific versiunea Postgres de pe Railway"
REMOTE="$(docker run --rm postgres:$PG_VERSION psql "$URL" -Atc 'show server_version_num')"
REMOTE_MAJOR=$(( REMOTE / 10000 ))
echo "    Railway: Postgres $REMOTE_MAJOR, Pi: Postgres $PG_VERSION"
if [ "$REMOTE_MAJOR" -gt "$PG_VERSION" ]; then
  echo "Railway are o versiune mai noua decat Pi-ul. Pune PG_VERSION=$REMOTE_MAJOR in .env,"
  echo "sterge $DATA_DIR/postgres (e goala inca) si ruleaza din nou."
  exit 1
fi

echo "==> descarc baza de pe Railway in $DUMP"
docker run --rm postgres:$PG_VERSION pg_dump -Fc --no-owner --no-acl "$URL" > "$DUMP"
echo "    $(du -h "$DUMP" | cut -f1)"

echo "==> restaurez in Postgres-ul de pe Pi"
docker compose exec -T db pg_restore -U hj -d hikingjournal \
  --no-owner --no-acl --clean --if-exists < "$DUMP" \
  || echo "    (pg_restore a raportat avertismente — verifica numerele de mai jos)"

echo "==> verificare"
docker compose exec -T db psql -U hj -d hikingjournal -At -c \
  "select 'ture: ' || count(*) from trail union all
   select 'poze: ' || count(*) from photo union all
   select 'note: ' || count(*) from thought union all
   select 'migrare: ' || version_num from alembic_version"

echo "==> pornesc tot"
docker compose up -d --build
echo "Gata. Compara numerele de mai sus cu ce vezi in aplicatia de pe Railway."
