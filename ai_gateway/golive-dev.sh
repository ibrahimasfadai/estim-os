#!/usr/bin/env bash
# Makes the development AI gateway, the service ai-gateway-dev, beside the production one, ai-gateway
# (ai_gateway/README.md, Two AI gateways). Run it once, signed in with gcloud as an owner of the project, in Cloud
# Shell: it needs no docker. It prints no key or token and can run again: what exists is kept and what is missing is
# made.
#
# The development AI gateway runs the image the production one runs, as the same identity, with every setting of the
# production one, its limits among them, but three: its own caller's token and page key, made here and never shown, and
# its own counts, the Firestore database ai-gateway-dev. So each refuses the other's token, and what one counts never
# fills the other's limit. Last it lets the deploy by merge (.github/workflows/ai-gateway-deploy.yml) deploy it.
set -euo pipefail
PROJECT=${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}
[ -n "$PROJECT" ] || { echo "golive-dev.sh: no project in GOOGLE_CLOUD_PROJECT or gcloud's config" >&2; exit 1; }
REGION=${REGION:-europe-north1}
FROM=ai-gateway
NAME=ai-gateway-dev
DEPLOYER="ai-gateway-deploy@$PROJECT.iam.gserviceaccount.com"
IN=(--region="$REGION" --project="$PROJECT" --quiet)
# The production AI gateway's settings with the three of the development one, as a file for --env-vars-file; it
# prints the image the production one runs and its identity.
COPY='import json, secrets, sys
spec, envs, name = sys.argv[1:]
run = json.load(open(spec))["spec"]["template"]["spec"]
box = run["containers"][0]
env = {e["name"]: e["value"] for e in box["env"]}
env |= {"AI_GATEWAY_TOKEN": secrets.token_hex(32), "PAGE_KEY": secrets.token_hex(32), "FIRESTORE_DATABASE": name}
open(envs, "w").write("".join(f"{k}: {json.dumps(v)}\n" for k, v in env.items()))
print(box["image"], run["serviceAccountName"])'

echo "1/3 Its counts: the Firestore database $NAME."
gcloud firestore databases describe --database="$NAME" --project="$PROJECT" --quiet >/dev/null 2>&1 ||
  gcloud firestore databases create --database="$NAME" --location=eur3 --type=firestore-native --project="$PROJECT" \
    --quiet

if gcloud run services describe "$NAME" --format='value(status.url)' "${IN[@]}" >/dev/null 2>&1; then
  echo "2/3 The service $NAME is there: its settings and its token stay."
else
  echo "2/3 The service $NAME: the image, identity and settings of $FROM, with its own token, page key and counts."
  umask 077
  SPEC=$(mktemp)
  ENVS=$(mktemp)
  trap 'rm -f "$SPEC" "$ENVS"' EXIT
  gcloud run services describe "$FROM" --format=json "${IN[@]}" > "$SPEC"
  FROM_RUNS=$(python3 -I -c "$COPY" "$SPEC" "$ENVS" "$NAME")
  read -r IMAGE SA <<< "$FROM_RUNS"
  # As ai_gateway/golive.sh makes ai-gateway: the AI gateway checks the caller's token itself.
  gcloud run deploy "$NAME" --image="$IMAGE" --service-account="$SA" --no-invoker-iam-check --env-vars-file="$ENVS" \
    --timeout=1800 --concurrency=40 --max-instances=3 --memory=2Gi "${IN[@]}"
fi

echo "3/3 The deploy by merge: $DEPLOYER may deploy $NAME."
gcloud run services add-iam-policy-binding "$NAME" --member="serviceAccount:$DEPLOYER" --role=roles/run.developer \
  "${IN[@]}" >/dev/null
echo "Done. $NAME answers at $(gcloud run services describe "$NAME" --format='value(status.url)' "${IN[@]}")," \
  "and its caller's token is its setting AI_GATEWAY_TOKEN."
