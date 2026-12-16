#!/usr/bin/env bash
# Go-live for the AI gateway, and the one run that lets a merge deploy it (ai_gateway/README.md). Run it signed in with
# gcloud as an owner of the project and with gh as the owner of the repository, from Cloud Shell or with no agent
# running. It prints no key or token and can run again: what exists is kept and what is missing is made.
#
# First go-live, when the service ai-gateway does not exist yet: it asks for the limits in US dollars and the keys,
# makes the service with them, writes AI_GATEWAY_URL and AI_GATEWAY_TOKEN to $ESTIM_DATA/.env and makes the pinned issue.
# On a live AI gateway it asks for the limits in US dollars only while the service holds none, and every other setting
# and the caller's token stay as they are. Either way it then grants the deploy by merge
# (.github/workflows/ai-gateway-deploy.yml) and puts this commit's code on the AI gateway with ai_gateway/deploy.sh, the
# one way code gets there. Last it takes away the settings of the code before, which counted in kronor.
set -euo pipefail
cd "$(dirname "$0")"
# What it grants and deploys is this clone's commit, so the clone must be main's newest before anything is asked or
# changed: an earlier clone, as Cloud Shell keeps one, would put older code and rights over newer and say it was done.
HERE=$(git rev-parse HEAD)
MAIN=$(git ls-remote origin refs/heads/main 2>/dev/null) || MAIN=
MAIN=${MAIN%%$'\t'*}
if [ -z "$MAIN" ]; then
  echo "golive.sh: could not ask GitHub for main's newest commit, so nothing ran: run this again where GitHub" \
    "answers" >&2
  exit 1
elif [ "$HERE" != "$MAIN" ]; then
  echo "golive.sh: this clone is at $HERE, not main's newest $MAIN, so nothing ran: run git checkout main &&" \
    "git pull, then this again" >&2
  exit 1
fi
DATA=${ESTIM_DATA:-$HOME/estim-os-data}
setting() {    # NAME from the environment, else from $DATA/.env, else nothing
  if [ -n "${!1:-}" ]; then printf %s "${!1}"
  elif [ -f "$DATA/.env" ]; then sed -n "s/^$1=//p" "$DATA/.env" | tail -1 | tr -d "\"'"; fi
}
PROJECT=$(setting GOOGLE_CLOUD_PROJECT)
[ -n "$PROJECT" ] || PROJECT=$(gcloud config get-value project 2>/dev/null || true)
[ -n "$PROJECT" ] || { echo "no GOOGLE_CLOUD_PROJECT in the environment, $DATA/.env or gcloud's config" >&2; exit 1; }
REGION=${REGION:-europe-north1}
SA="ai-gateway@$PROJECT.iam.gserviceaccount.com"
DEPLOYER="ai-gateway-deploy@$PROJECT.iam.gserviceaccount.com"
BUCKET="$PROJECT-ai-gateway-files"
in_project=(--project="$PROJECT" --quiet)
REPO=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
REPO_ID=$(gh api "repos/$REPO" --jq .id)
NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
LIVE=$(gcloud run services describe ai-gateway --region="$REGION" --format='value(status.url)' "${in_project[@]}" \
  2>/dev/null || true)
limits() {    # the three limits, which the AI gateway counts in US dollars as Google prices the models
  read -r -p "Day limit in US dollars: " DAY
  read -r -p "Month limit in US dollars: " MONTH
  read -r -p "Step in US dollars by which the page raises today's limit, once a day: " STEP
  for n in "$DAY" "$MONTH" "$STEP"; do
    [[ $n =~ ^[0-9]+([.][0-9]+)?$ ]] || { echo "not a number: $n" >&2; exit 1; }
  done
}

DAY= ASK= KRONOR=
if [ -z "$LIVE" ]; then
  LOCATION=$(setting GOOGLE_CLOUD_LOCATION)
  limits
  read -r -s -p "Page key for your phone, at least 20 characters (not shown): " PAGE_KEY && echo
  read -r -s -p "GitHub fine-grained token for $REPO with Actions: read and write, nothing else (not shown): " \
    GITHUB_TOKEN && echo
  [ ${#PAGE_KEY} -ge 20 ] || { echo "the page key is shorter than 20 characters" >&2; exit 1; }
  [ -n "$GITHUB_TOKEN" ] || { echo "no GitHub token" >&2; exit 1; }
  AI_GATEWAY_TOKEN=$(openssl rand -hex 32)
else
  echo "The AI gateway is live at $LIVE: it gets this code, and its keys and tokens stay."
  # The settings' names alone: their values hold the keys and the tokens.
  NAMES=";$(gcloud run services describe ai-gateway --region="$REGION" \
    --format='value(spec.template.spec.containers[0].env[].name)' "${in_project[@]}");"
  for name in DAY_LIMIT_USD MONTH_LIMIT_USD DAY_STEP_USD; do
    [[ $NAMES == *";$name;"* ]] || ASK=1
  done
  if [ -n "$ASK" ]; then
    echo "It holds no limits in US dollars yet, and this code counts in nothing else."
    limits
  fi
  for name in DAY_LIMIT MONTH_LIMIT DAY_STEP SEK_PER_USD; do
    [[ $NAMES != *";$name;"* ]] || KRONOR+=${KRONOR:+,}$name
  done
fi

echo "1/7 Switching on Cloud Run, Artifact Registry, Firestore, Cloud Storage and Vertex AI."
gcloud services enable run.googleapis.com artifactregistry.googleapis.com firestore.googleapis.com \
  storage.googleapis.com aiplatform.googleapis.com "${in_project[@]}"

echo "2/7 The counts' store: the Firestore database ai-gateway."
gcloud firestore databases describe --database=ai-gateway "${in_project[@]}" >/dev/null 2>&1 ||
  gcloud firestore databases create --database=ai-gateway --location=eur3 --type=firestore-native "${in_project[@]}"

echo "3/7 The AI gateway's identity: it may call models, keep its counts and keep the files, nothing else."
gcloud iam service-accounts describe "$SA" "${in_project[@]}" >/dev/null 2>&1 ||
  gcloud iam service-accounts create ai-gateway --display-name="estim-os AI gateway" "${in_project[@]}"
gcloud iam roles describe aiGatewayModelCaller "${in_project[@]}" >/dev/null 2>&1 ||
  gcloud iam roles create aiGatewayModelCaller --title="Calls Vertex AI models" --stage=GA \
    --permissions=aiplatform.endpoints.predict "${in_project[@]}"
for role in "projects/$PROJECT/roles/aiGatewayModelCaller" roles/datastore.user; do
  gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" --role="$role" --condition=None \
    --quiet >/dev/null
done
# The deploy from source before deploy.sh had Cloud Build deploy as the project's Compute Engine default identity, with
# this role on the whole project. Nothing builds that way now, so the role is taken back where it was given.
BUILDER="serviceAccount:$NUMBER-compute@developer.gserviceaccount.com"
GIVEN=$(gcloud projects get-iam-policy "$PROJECT" --flatten='bindings[].members' \
  --filter="bindings.role=roles/run.builder AND bindings.members=$BUILDER" --format='value(bindings.role)')
if [ -n "$GIVEN" ]; then
  echo "    The Compute Engine default identity no longer deploys to Cloud Run: roles/run.builder is taken back."
  gcloud projects remove-iam-policy-binding "$PROJECT" --member="$BUILDER" --role=roles/run.builder --condition=None \
    --quiet >/dev/null
fi

echo "4/7 The files' store: the bucket $BUCKET in the EU, private, each file deleted 7 days after it was put there."
gcloud storage buckets describe "gs://$BUCKET" "${in_project[@]}" >/dev/null 2>&1 ||
  gcloud storage buckets create "gs://$BUCKET" --location=EU --uniform-bucket-level-access --public-access-prevention \
    "${in_project[@]}"
umask 077
RULE=$(mktemp)
ENVS=$(mktemp)
KEEP=$(mktemp)
trap 'rm -f "$RULE" "$ENVS" "$KEEP"' EXIT
echo '{"rule": [{"action": {"type": "Delete"}, "condition": {"age": 7}}]}' > "$RULE"
gcloud storage buckets update "gs://$BUCKET" --lifecycle-file="$RULE" --uniform-bucket-level-access \
  --public-access-prevention --clear-soft-delete "${in_project[@]}"
# Vertex AI reads a file a request names in fileData.fileUri as its service agent, which this makes if it is missing.
gcloud beta services identity create --service=aiplatform.googleapis.com "${in_project[@]}" >/dev/null
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member="serviceAccount:$SA" \
  --role=roles/storage.objectUser "${in_project[@]}" >/dev/null
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" \
  --member="serviceAccount:service-$NUMBER@gcp-sa-aiplatform.iam.gserviceaccount.com" \
  --role=roles/storage.objectViewer "${in_project[@]}" >/dev/null

echo "5/7 The service ai-gateway in $REGION with its settings."
# The organisation refuses a service open to allUsers, so callers reach it with Cloud Run's invoker check switched off;
# the AI gateway checks their token itself.
if [ -z "$LIVE" ]; then
  quoted() { local s=${1//\\/\\\\}; printf '"%s"' "${s//\"/\\\"}"; }
  {
    printf 'AI_GATEWAY_TOKEN: %s\n' "$(quoted "$AI_GATEWAY_TOKEN")"
    printf 'PAGE_KEY: %s\n' "$(quoted "$PAGE_KEY")"
    printf 'GITHUB_TOKEN: %s\n' "$(quoted "$GITHUB_TOKEN")"
    printf 'GITHUB_REPO: "%s"\nGOOGLE_CLOUD_PROJECT: "%s"\nVERTEX_LOCATION: "%s"\nFILES_BUCKET: "%s"\n' "$REPO" \
      "$PROJECT" "${LOCATION:-eu}" "$BUCKET"
    printf 'DAY_LIMIT_USD: "%s"\nMONTH_LIMIT_USD: "%s"\nDAY_STEP_USD: "%s"\n' "$DAY" "$MONTH" "$STEP"
  } > "$ENVS"
  # Google's sample container holds the service until step 7 puts this commit's code there.
  gcloud run deploy ai-gateway --image=us-docker.pkg.dev/cloudrun/container/hello --region="$REGION" \
    --service-account="$SA" --no-invoker-iam-check --env-vars-file="$ENVS" --timeout=1800 --concurrency=40 \
    --max-instances=3 --memory=2Gi "${in_project[@]}"
  URL=$(gcloud run services describe ai-gateway --region="$REGION" --format='value(status.url)' "${in_project[@]}")
  echo "    The reader's way to the AI gateway: AI_GATEWAY_URL and AI_GATEWAY_TOKEN in $DATA/.env."
  touch "$DATA/.env"
  { grep -v -e '^AI_GATEWAY_URL=' -e '^AI_GATEWAY_TOKEN=' "$DATA/.env" || true
    printf 'AI_GATEWAY_URL=%s\nAI_GATEWAY_TOKEN=%s\n' "$URL" "$AI_GATEWAY_TOKEN"; } > "$DATA/.env.new"
  mv "$DATA/.env.new" "$DATA/.env"
  echo "    The phone: a pinned issue that the workflow ai-gateway-notify comments on."
  ISSUE=$(gh variable get AI_GATEWAY_ISSUE --repo "$REPO" 2>/dev/null || true)
  if [ -z "$ISSUE" ]; then
    ISSUE=$(gh issue create --repo "$REPO" --title "AI gateway" \
      --body "The AI gateway's notices land here as comments: at 80 % of the day's limit, and when a limit is reached." |
      sed 's|.*/||')
    gh issue pin "$ISSUE" --repo "$REPO"
    gh variable set AI_GATEWAY_ISSUE --repo "$REPO" --body "$ISSUE"
  fi
else
  # The code that runs until step 7 reads the settings in kronor, so they go only once this commit's code runs.
  gcloud run services update ai-gateway --region="$REGION" --no-invoker-iam-check \
    --update-env-vars="FILES_BUCKET=$BUCKET${DAY:+,DAY_LIMIT_USD=$DAY,MONTH_LIMIT_USD=$MONTH,DAY_STEP_USD=$STEP}" \
    "${in_project[@]}"
fi

echo "6/7 The deploy by merge: the repository ai-gateway for the AI gateway's images, which keeps the newest 5, and the"
echo "    account $DEPLOYER, which may deploy the service ai-gateway and nothing else, for a run on main of $REPO."
gcloud artifacts repositories describe ai-gateway --location="$REGION" "${in_project[@]}" >/dev/null 2>&1 ||
  gcloud artifacts repositories create ai-gateway --repository-format=docker --location="$REGION" "${in_project[@]}"
# Each deploy pushes an image. Artifact Registry keeps what a keep rule names even where a delete rule names it too, and
# applies the rules about a day after they are set (README, Deploy).
echo '[{"name": "delete-older", "action": {"type": "Delete"}, "condition": {"tagState": "any"}},
  {"name": "keep-newest", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 5}}]' > "$KEEP"
gcloud artifacts repositories set-cleanup-policies ai-gateway --location="$REGION" --policy="$KEEP" --no-dry-run \
  "${in_project[@]}" >/dev/null
gcloud iam service-accounts describe "$DEPLOYER" "${in_project[@]}" >/dev/null 2>&1 ||
  gcloud iam service-accounts create ai-gateway-deploy --display-name="estim-os AI gateway deploy from GitHub" \
    "${in_project[@]}"
# What a deploy of an image needs, each on its one resource (README, Deploy): the service, the repository of its images,
# and acting as the identity the service runs as.
gcloud run services add-iam-policy-binding ai-gateway --region="$REGION" --member="serviceAccount:$DEPLOYER" \
  --role=roles/run.developer "${in_project[@]}" >/dev/null
gcloud artifacts repositories add-iam-policy-binding ai-gateway --location="$REGION" \
  --member="serviceAccount:$DEPLOYER" --role=roles/artifactregistry.writer "${in_project[@]}" >/dev/null
gcloud iam service-accounts add-iam-policy-binding "$SA" --member="serviceAccount:$DEPLOYER" \
  --role=roles/iam.serviceAccountUser "${in_project[@]}" >/dev/null
# GitHub's log-in to Google is the server's deploy's: the provider estim-os-main, which deploy/golive.sh makes in the
# pool github with its condition, gives a token only to a push or a start by hand on main of the repository.
if gcloud iam workload-identity-pools providers describe estim-os-main --location=global \
  --workload-identity-pool=github "${in_project[@]}" >/dev/null 2>&1; then
  POOL=projects/$NUMBER/locations/global/workloadIdentityPools/github
  gcloud iam service-accounts add-iam-policy-binding "$DEPLOYER" \
    --member="principalSet://iam.googleapis.com/$POOL/attribute.repository_id/$REPO_ID" \
    --role=roles/iam.workloadIdentityUser "${in_project[@]}" >/dev/null
  gh variable set AI_GATEWAY_DEPLOY --repo "$REPO" --body on
else
  echo "    GitHub's log-in to Google is not there yet: deploy/golive.sh makes it. Run this again after that, and the"
  echo "    deploy by merge starts."
fi

echo "7/7 This commit's code on the AI gateway: ai_gateway/deploy.sh."
REGION=$REGION PROJECT=$PROJECT ./deploy.sh ai-gateway
if [ -n "$KRONOR" ]; then
  echo "    The code that ran before counted in kronor. Its settings go: $KRONOR."
  gcloud run services update ai-gateway --region="$REGION" --remove-env-vars="$KRONOR" "${in_project[@]}"
fi

if [ -z "$LIVE" ]; then
  echo "Done. Open $URL on your phone and sign in with the page key. Then run the checks in ai_gateway/README.md."
else
  echo "Done. Run the checks in ai_gateway/README.md under Deploy."
fi
