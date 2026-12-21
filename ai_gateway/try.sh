#!/usr/bin/env bash
# Builds the AI gateway's image of this checkout's commit with ai_gateway/build.sh, the lines ai_gateway/deploy.sh
# builds with, starts it with made-up settings, and exits non-zero unless GET /version answers the commit. The
# workflow check runs it on each pull request and each push to main, and the workflow ai-gateway-image by hand, so
# neither a deploy nor the owner's one run of ai_gateway/golive.sh is the first build and start of a change. No
# Google: the AI gateway asks Google only for a request that needs it, and /version needs none.
set -euo pipefail
cd "$(dirname "$0")/.."
say() { echo "try.sh: $*"; }
fail() { echo "try.sh: $*" >&2; exit 1; }
COMMIT=$(git rev-parse HEAD)
TAG=ai-gateway-try:$COMMIT
ai_gateway/build.sh "$COMMIT" "$TAG" || fail "docker did not build the image of ai_gateway/ at $COMMIT"
# Each setting serve.py needs, made up: no key, limit, project or bucket of the live AI gateway.
SETTINGS=(AI_GATEWAY_TOKEN=made-up-caller PAGE_KEY=made-up-page-key GITHUB_TOKEN=made-up-github GITHUB_REPO=o/r
  GOOGLE_CLOUD_PROJECT=made-up-project FILES_BUCKET=made-up-bucket DAY_LIMIT_USD=2 MONTH_LIMIT_USD=20 DAY_STEP_USD=1)
ID=$(docker run --detach --publish=127.0.0.1::8080 "${SETTINGS[@]/#/--env=}" "$TAG") ||
  fail "docker did not start the image of $COMMIT"
trap 'docker rm --force "$ID" >/dev/null 2>&1 || true' EXIT
ADDRESS=$(docker port "$ID" 8080 | head -1)
answer= answered=
for _ in $(seq 60); do
  if answer=$(curl -sS --fail --max-time 2 "http://$ADDRESS/version" 2>/dev/null); then answered=yes; break; fi
  [ "$(docker container inspect --format='{{.State.Running}}' "$ID")" = true ] || break
  sleep 0.5
done
if [ -z "$answered" ]; then
  docker logs "$ID" 2>&1 | tail -20 >&2
  fail "the image of $COMMIT, started with made-up settings, did not answer /version; its last lines are above"
fi
[ "$answer" = "$COMMIT" ] || fail "the image of $COMMIT answers /version with '$answer', not its commit"
say "the image of $COMMIT starts and answers /version with its commit."
