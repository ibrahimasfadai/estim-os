#!/usr/bin/env bash
# Two app instances and the private services share one disposable database and isolated loopback.
set -euo pipefail
cd "$(dirname "$0")/../.."
for file in api/{schema.sql,postgres.py,wake.py} deploy/managed/{services,wake}.sql tests/{client,standin_identity,test_membership}.py; do
  [ -s "$file" ] || { echo "Managed checks require $file" >&2; exit 1; }
done
# A green simulator rehearsal does not authorize replacing the SQLite pilot.
if refusal=$(PATH=/nonexistent /bin/bash deploy/machine.sh estim.example "$(printf '%040d' 0)" repo bucket url key 2>&1) ||
    [[ $refusal != *"requires DATABASE_URL"* ]]; then
  echo "The legacy installer must stop before touching the pilot." >&2
  exit 1
fi
# Some Buildx versions print the config digest for --quiet, but the daemon indexes
# the manifest. Load each target under a unique local tag and inspect that tag.
prefix=estim-check-$(openssl rand -hex 12)
image=$prefix:app
parts=$prefix:parts
gateway=$prefix:gateway
consumer=$prefix:consumer
containers=()
socket=
scratch=$(mktemp -d)
cleanup() {
  rm -rf "$scratch"
  if (( ${#containers[@]} )); then docker rm --force --volumes "${containers[@]}" >/dev/null || true; fi
  if [[ -n $socket ]]; then docker volume rm "$socket" >/dev/null || true; fi
  docker image rm --no-prune "$image" "$parts" "$gateway" "$consumer" >/dev/null 2>&1 || true
}
trap cleanup EXIT
build() {
  local tag=$1 expected=$2
  shift 2
  docker build --platform linux/amd64 --load -t "$tag" --quiet "$@" . >/dev/null
  if [[ $(docker image inspect --format '{{.Os}}/{{.Architecture}} {{.Config.User}} {{json .Config.Cmd}}' "$tag") \
      != "linux/amd64 nobody $expected" ]]; then
    echo "Unexpected platform, user or default command for $tag" >&2
    exit 1
  fi
}
build "$image" '["/bin/sh","start.sh"]' -f deploy/managed/Dockerfile
for role in parts gateway consumer; do
  build "$prefix:$role" "[\"$role\"]" -f deploy/managed/Reader.Dockerfile --target "$role"
done

owner=$(openssl rand -hex 24)
runtime=$(openssl rand -hex 24)
socket=$(docker volume create)
db=$(docker run --detach --network none --tmpfs /var/lib/postgresql/data -v "$socket:/var/run/postgresql" \
  -e POSTGRES_PASSWORD="$owner" -e POSTGRES_INITDB_ARGS="--auth-local=scram-sha-256 --auth-host=scram-sha-256" \
  postgres:17-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325)
containers=("$db")
# The entrypoint starts a temporary socket-only server during initdb. Wait for TCP.
docker exec "$db" sh -ec '
  for i in $(seq 30); do
    if pg_isready -q -h 127.0.0.1 -U postgres; then exit 0; fi
    sleep 1
  done
  echo "Disposable PostgreSQL did not start" >&2
  exit 1'
parts_password=$(openssl rand -hex 24)
gateway_password=$(openssl rand -hex 24)
consumer_password=$(openssl rand -hex 24)
wake_password=$(openssl rand -hex 24)
{
  cat <<SQL
CREATE ROLE estim_worker NOLOGIN;
CREATE ROLE estim_app NOLOGIN;
CREATE ROLE estim_parts NOLOGIN;
CREATE ROLE estim_gateway NOLOGIN;
CREATE ROLE estim_consumer NOLOGIN;
CREATE ROLE estim_wake NOLOGIN;
CREATE ROLE estim_api LOGIN PASSWORD '$runtime' IN ROLE estim_app;
CREATE ROLE broker LOGIN PASSWORD '$parts_password' IN ROLE estim_parts;
CREATE ROLE gateway LOGIN PASSWORD '$gateway_password' IN ROLE estim_gateway;
CREATE ROLE reader LOGIN PASSWORD '$consumer_password' IN ROLE estim_consumer;
CREATE ROLE observer LOGIN PASSWORD '$wake_password' IN ROLE estim_wake;
SQL
  cat api/schema.sql deploy/managed/services.sql deploy/managed/wake.sql
} | docker exec -i -e PGPASSWORD="$owner" "$db" psql -X -q -U postgres -v ON_ERROR_STOP=1

# Share the socket and isolated network namespace. Each service has its own scratch.
isolated=(--platform linux/amd64 --pull=never --network "container:$db" --read-only -e GOOGLE_CLOUD_PROJECT=standin-project)
local_run=("${isolated[@]}" -v "$socket:/cloudsql:ro" -e PUBLIC_ORIGIN=https://estim.example)
dsn="host=/cloudsql dbname=postgres"
# The wake service sees only an empty queue. Check its actual entrypoint before admitting any job.
wake_socket=/cloudsql/standin-project:europe-north1:estim-dev
id=$(docker run --detach "${isolated[@]}" --tmpfs /tmp --entrypoint python -e PORT=9197 \
  --mount "type=volume,source=$socket,target=$wake_socket,readonly" -e K_SERVICE=estim-wake-dev \
  -e ENVIRONMENT=development -e DATABASE_URL="host=$wake_socket dbname=postgres user=observer password=$wake_password" \
  "$parts" -I /estim/api/wake.py)
containers=("$id" "${containers[@]}")
docker exec -i "$id" python -I - <<'PY'
import time
from http.client import HTTPConnection

for _ in range(30):
    client = HTTPConnection("127.0.0.1", 9197, timeout=10)
    try:
        client.request("POST", "/wake", body=b"")
        with client.getresponse() as response:
            assert response.status == 204 and not response.read()
            print("Empty queue accepted by the development wake service.")
            break
    except ConnectionRefusedError:
        time.sleep(1)
    finally:
        client.close()
else:
    raise SystemExit("Wake service did not start")
PY
for port in 9191 9193; do
  id=$(docker run --detach "${local_run[@]}" --tmpfs /tmp -e PORT="$port" -e K_SERVICE=estim-test \
    -e DATABASE_URL="$dsn user=estim_api password=$runtime" -e IDENTITY_API_KEY=standin-key \
    -e IDENTITY_URL=http://127.0.0.1:9192 -e GCE_METADATA_HOST=127.0.0.1:9192 "$image")
  containers=("$id" "${containers[@]}")
done
private_run=("${local_run[@]}" -e ESTIM_SERVICES=loopback -e LOCAL_CLOUD=http://127.0.0.1:9196)
id=$(docker run --detach "${private_run[@]}" --tmpfs /tmp -e PORT=9194 -e PARTS_TOKEN=storage \
  -e DATABASE_URL="$dsn user=broker password=$parts_password" -e LOCAL_STORAGE=http://127.0.0.1:9196 "$parts")
containers=("$id" "${containers[@]}")
id=$(docker run --detach "${private_run[@]}" --tmpfs /tmp -e PORT=9195 -e AI_GATEWAY_TOKEN=models \
  -e DATABASE_URL="$dsn user=gateway password=$gateway_password" -e ESTIM_PROVIDER=standin \
  -e K_SERVICE=ai-gateway-dev -e FIRESTORE_DATABASE=ai-gateway-dev -e FILES_BUCKET=standin-project-staging \
  -e VERTEX_LOCATION=eu -e PAGE_KEY=unused -e GITHUB_TOKEN=unused -e GITHUB_REPO=fixture/fixture "$gateway")
containers=("$id" "${containers[@]}")
docker run --rm -i "${private_run[@]}" --tmpfs /tmp --entrypoint python "$consumer" -I - < deploy/managed/reader_check.py
mkdir "$scratch/secrets"
printf storage > "$scratch/secrets/PARTS_TOKEN"
printf models > "$scratch/secrets/AI_GATEWAY_TOKEN"
printf '%s' "$dsn user=reader password=$consumer_password" > "$scratch/secrets/DATABASE_URL"
# The parent is private. The mounted directory is read-only for the image's nobody user.
chmod 755 "$scratch/secrets"
chmod 444 "$scratch/secrets/"*
# Force real out-of-space errors on both materialization and expansion before a small job.
reader=$(docker run --detach "${private_run[@]}" --user 65534:65534 --cap-drop=ALL --security-opt=no-new-privileges \
  --pids-limit=64 --ulimit core=0 --memory=512m --memory-swap=512m --tmpfs /tmp:rw,noexec,nosuid,nodev,size=2m,mode=1777 \
  -v "$scratch/secrets:/estim/secrets:ro" -e PARTS_URL=http://127.0.0.1:9194 \
  -e AI_GATEWAY_URL=http://127.0.0.1:9195 "$consumer")
containers=("$reader" "${containers[@]}")

# Only the fixture gets the database owner password, synthetic storage and simulated provider.
docker run --rm "${local_run[@]}" --tmpfs /tmp -e PGPASSWORD="$owner" \
  -v "$PWD/tests/standin_identity.py:/estim/tests/standin_identity.py:ro" \
  -v "$PWD/tests/client.py:/estim/tests/client.py:ro" \
  -v "$PWD/ai_gateway/fake.py:/estim/ai_gateway/fake.py:ro" \
  -v "$PWD/deploy/managed/job_check.py:/estim/deploy/managed/job_check.py:ro" \
  -v "$PWD/deploy/managed/login.py:/estim/login.py:ro" \
  "$image" python -I login.py
[[ $(docker inspect --format '{{.State.Running}}' "$reader") == true ]]

# Download the locked provider into a disposable container. Only mock plans run.
docker run --rm -v "$PWD/deploy/managed:/managed:ro" -w /managed/infra \
  -e CHECKPOINT_DISABLE=1 -e TF_DATA_DIR=/tmp/providers --entrypoint /bin/sh \
  hashicorp/terraform:1.12.2@sha256:f5ac787eee9d292b6a3b97d40f04019ce08189d356233fc73d5ec7ef8529cce2 -ec '
    terraform fmt -check
    terraform init -backend=false -input=false -lockfile=readonly
    terraform validate
    terraform test
  '
