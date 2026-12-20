#!/usr/bin/env bash
# Two Cloud Run instances, one disposable database. Only loopback is available to the test.
set -euo pipefail
cd "$(dirname "$0")/../.."
for file in api/schema.sql api/postgres.py tests/{client,standin_identity,test_membership}.py; do
  [ -s "$file" ] || { echo "Managed login requires $file" >&2; exit 1; }
done
image=$(docker build --platform linux/amd64 --quiet -f deploy/managed/Dockerfile .)
owner=$(openssl rand -hex 24)
runtime=$(openssl rand -hex 24)
db=$(docker run --detach --network none --tmpfs /var/lib/postgresql/data \
  -e POSTGRES_PASSWORD="$owner" -e POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256 \
  postgres:17-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325)
containers=("$db")
cleanup() {
  for id in "${containers[@]}"; do docker rm --force --volumes "$id" >/dev/null; done
}
trap cleanup EXIT
# The entrypoint starts a temporary socket-only server during initdb. Wait for TCP.
docker exec "$db" sh -ec '
  for i in $(seq 30); do
    if pg_isready -q -h 127.0.0.1 -U postgres; then exit 0; fi
    sleep 1
  done
  echo "Disposable PostgreSQL did not start" >&2
  exit 1'
docker exec -i "$db" psql -X -q -U postgres -v ON_ERROR_STOP=1 \
  -c "CREATE ROLE estim_worker NOLOGIN; CREATE ROLE estim_app NOLOGIN; CREATE ROLE estim_api LOGIN PASSWORD '$runtime' IN ROLE estim_app" \
  -f - < api/schema.sql

# Share only the network namespace. The two app containers have independent scratch storage.
local_run=(--platform linux/amd64 --network "container:$db" --read-only --tmpfs /tmp
  -e PUBLIC_ORIGIN=https://estim.example)
for port in 9191 9193; do
  id=$(docker run --detach "${local_run[@]}" -e PORT="$port" -e K_SERVICE=estim-test \
    -e DATABASE_URL="postgresql://estim_api:$runtime@127.0.0.1/postgres" \
    -e GOOGLE_CLOUD_PROJECT=standin-project -e IDENTITY_API_KEY=standin-key \
    -e IDENTITY_URL=http://127.0.0.1:9192 -e GCE_METADATA_HOST=127.0.0.1:9192 "$image")
  containers=("$id" "${containers[@]}")
done
# Only the fixture process can seed a membership. Neither app gets the owner's password.
docker run --rm "${local_run[@]}" -e PGPASSWORD="$owner" \
  -v "$PWD/tests/standin_identity.py:/estim/tests/standin_identity.py:ro" \
  -v "$PWD/tests/client.py:/estim/tests/client.py:ro" \
  -v "$PWD/deploy/managed/login.py:/estim/login.py:ro" \
  "$image" python -I login.py

# Download the locked provider into a disposable container. Only mock plans run.
docker run --rm -v "$PWD/deploy/managed/infra:/plan:ro" -w /plan \
  -e CHECKPOINT_DISABLE=1 -e TF_DATA_DIR=/tmp/providers --entrypoint /bin/sh \
  hashicorp/terraform:1.12.2@sha256:f5ac787eee9d292b6a3b97d40f04019ce08189d356233fc73d5ec7ef8529cce2 -ec '
    terraform fmt -check
    terraform init -backend=false -input=false -lockfile=readonly
    terraform validate
    terraform test
  '
