#!/bin/sh
# Testa migrations + RLS num Postgres/Timescale descartável. Uso (na raiz do repo, numa máquina com Docker):
#   sh infra/test-pg.sh
set -e
REDE=os-test-$$
docker network create $REDE >/dev/null
trap 'docker rm -f os-test-db >/dev/null 2>&1; docker network rm $REDE >/dev/null 2>&1' EXIT
docker run -d --name os-test-db --network $REDE -e POSTGRES_PASSWORD=dono -e POSTGRES_DB=os \
  timescale/timescaledb:latest-pg16 >/dev/null
until docker exec os-test-db pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done
sleep 3
docker run --rm --network $REDE -v "$PWD/backend:/src:ro" python:3.12-slim sh -c '
  cp -r /src /app && cd /app && rm -rf .venv && export PYTHONPATH=/app
  pip install -q -r requirements.txt
  export ENCRYPTION_KEY=$(python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())")
  export MASTER_KEYS="1:$(python -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())")"
  export APP_DB_PASSWORD=app
  export DATABASE_URL=postgresql+psycopg://os_app:app@os-test-db/os
  export MIGRATE_DATABASE_URL=postgresql+psycopg://postgres:dono@os-test-db/os
  export TEST_PG_URL=$MIGRATE_DATABASE_URL TEST_PG_APP_URL=$DATABASE_URL
  alembic upgrade 0006 && python tests/pg_seed_0006.py && alembic upgrade head \
    && python -m pytest -q -p no:cacheprovider tests/test_pg_rls.py
'
