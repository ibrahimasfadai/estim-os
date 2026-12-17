#!/usr/bin/env bash
# ai_gateway/deploy.sh GATEWAY... puts this checkout's commit of ai_gateway/ on each AI gateway named, in that order,
# and changes no setting (ai_gateway/README.md, Deploy). It builds one image of the commit's ai_gateway/ here with
# ai_gateway/build.sh, pushes it to the repository ai-gateway in Artifact Registry, and for each AI gateway deploys it
# to the service of that name and asks it which commit answers. .github/workflows/ai-gateway-deploy.yml runs it for
# the development one on a merge to main, and for the production one when started by hand, as the account ai-gateway-deploy, with its credentials file in $CREDENTIALS; ai_gateway/golive.sh runs
# it as the owner who runs that. The project is $PROJECT.
#
# The deploy names the image and nothing else, so every setting, the limits and the tokens among them, stays as the
# service has it. Its log is public: gcloud and docker name the project, the repository and the AI gateway's address,
# so nothing they say is shown. Each outcome is one line of this script's, and any but the new commit answering on
# every AI gateway named exits non-zero at the first that does not.
set -euo pipefail
cd "$(dirname "$0")/.."
say() { echo "deploy.sh: $*"; }
fail() { echo "deploy.sh: $*" >&2; exit 1; }
quiet() { "$@" >/dev/null 2>&1; }
[ $# -gt 0 ] || fail "no AI gateway named, so nothing ran"
[ -n "${PROJECT:-}" ] || fail "no project in \$PROJECT, so nothing ran"
REGION=${REGION:-europe-north1}
COMMIT=$(git rev-parse HEAD)
IMAGE=$REGION-docker.pkg.dev/$PROJECT/ai-gateway/ai-gateway:$COMMIT
IN=(--region="$REGION" --project="$PROJECT" --quiet)
# docker keeps its log-in to the repository here, for this run alone.
DOCKER_CONFIG=$(mktemp -d)
export DOCKER_CONFIG
trap 'rm -rf "$DOCKER_CONFIG"' EXIT

if [ -n "${CREDENTIALS:-}" ]; then
  quiet gcloud auth login --cred-file="$CREDENTIALS" --quiet ||
    fail "gcloud did not take the deploy account's credentials, so nothing ran"
fi
gcloud auth print-access-token 2>/dev/null |
  quiet docker login --username=oauth2accesstoken --password-stdin "https://$REGION-docker.pkg.dev" ||
  fail "Google gave no token, or Artifact Registry did not take it, so nothing ran"
# The build lines each pull request and main try first (ai_gateway/try.sh).
quiet ai_gateway/build.sh "$COMMIT" "$IMAGE" ||
  fail "docker did not build the image of ai_gateway/ at $COMMIT, so nothing ran"
quiet docker push "$IMAGE" || fail "docker did not push the image to the repository ai-gateway, so nothing ran"
for NAME in "$@"; do
  # A service's address is made of its name, the project's number and the region, so a deploy does not change it.
  URL=$(gcloud run services describe "$NAME" --format='value(status.url)' "${IN[@]}" 2>/dev/null) ||
    fail "Cloud Run shows this account no AI gateway $NAME, so it got nothing: ai_gateway/README.md, Two AI gateways"
  quiet gcloud run deploy "$NAME" --image="$IMAGE" "${IN[@]}" ||
    fail "Cloud Run did not take the image, so $NAME runs as it did: Cloud Run, $NAME, Revisions says why"
  answer=$(curl -sS --fail --max-time 30 "$URL/version" 2>/dev/null) ||
    fail "Cloud Run took the image, but $NAME did not answer /version"
  if [ "$answer" != "$COMMIT" ]; then
    [[ $answer =~ ^[0-9a-f]{40}$ ]] || answer="no commit"
    fail "Cloud Run took the image, but $NAME answers with $answer, not $COMMIT: Cloud Run, $NAME, Revisions shows" \
      "where its traffic goes"
  fi
  say "$COMMIT answers on $NAME."
done
