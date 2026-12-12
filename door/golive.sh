#!/usr/bin/env bash
# Go-live for the door (door/README.md). The owner runs it once, with no agent running, signed in with gcloud as an
# owner of the project and with gh as the owner of the repository. It asks for the limits and the keys, prints no key
# or token, and can run again: what exists is kept, and the door gets the answers given this time.
set -euo pipefail
cd "$(dirname "$0")"
DATA=${ESTIM_DATA:-$HOME/estim-os-data}
setting() {    # NAME from the environment, else from $DATA/.env
  if [ -n "${!1:-}" ]; then printf %s "${!1}"; else sed -n "s/^$1=//p" "$DATA/.env" 2>/dev/null | tail -1 | tr -d "\"'"; fi
}
PROJECT=$(setting GOOGLE_CLOUD_PROJECT)
LOCATION=$(setting GOOGLE_CLOUD_LOCATION)
REGION=${REGION:-europe-north1}
SA="door@$PROJECT.iam.gserviceaccount.com"
REPO=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
[ -n "$PROJECT" ] || { echo "no GOOGLE_CLOUD_PROJECT in the environment or $DATA/.env" >&2; exit 1; }
in_project=(--project "$PROJECT" --quiet)

read -r -p "Day limit in kronor: " DAY
read -r -p "Month limit in kronor: " MONTH
read -r -p "Step in kronor by which the page raises today's limit, once a day: " STEP
read -r -p "Kronor per US dollar: " RATE
read -r -s -p "Page key for your phone, at least 20 characters (not shown): " PAGE_KEY && echo
read -r -s -p "GitHub fine-grained token for $REPO with Actions: read and write, nothing else (not shown): " GITHUB_TOKEN \
  && echo
for n in "$DAY" "$MONTH" "$STEP" "$RATE"; do
  [[ $n =~ ^[0-9]+([.][0-9]+)?$ ]] || { echo "not a number: $n" >&2; exit 1; }
done
[ ${#PAGE_KEY} -ge 20 ] || { echo "the page key is shorter than 20 characters" >&2; exit 1; }
[ -n "$GITHUB_TOKEN" ] || { echo "no GitHub token" >&2; exit 1; }
DOOR_TOKEN=$(openssl rand -hex 32)

echo "1/6 Switching on Cloud Run, Cloud Build, Artifact Registry, Firestore and Vertex AI."
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  firestore.googleapis.com aiplatform.googleapis.com "${in_project[@]}"

echo "2/6 The counts' store: the Firestore database door."
gcloud firestore databases describe --database=door "${in_project[@]}" >/dev/null 2>&1 ||
  gcloud firestore databases create --database=door --location=eur3 --type=firestore-native "${in_project[@]}"

echo "3/6 The door's identity: it may call models and keep its counts, nothing else."
gcloud iam service-accounts describe "$SA" "${in_project[@]}" >/dev/null 2>&1 ||
  gcloud iam service-accounts create door --display-name="estim-os door" "${in_project[@]}"
gcloud iam roles describe doorModelCaller "${in_project[@]}" >/dev/null 2>&1 ||
  gcloud iam roles create doorModelCaller --title="Calls Vertex AI models" --stage=GA \
    --permissions=aiplatform.endpoints.predict "${in_project[@]}"
for role in "projects/$PROJECT/roles/doorModelCaller" roles/datastore.user; do
  gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" --role="$role" --condition=None \
    --quiet >/dev/null
done

echo "4/6 Deploying the door to Cloud Run in $REGION."
umask 077
ENVS=$(mktemp)
trap 'rm -f "$ENVS"' EXIT
quoted() { local s=${1//\\/\\\\}; printf '"%s"' "${s//\"/\\\"}"; }
{
  printf 'DOOR_TOKEN: %s\n' "$(quoted "$DOOR_TOKEN")"
  printf 'PAGE_KEY: %s\n' "$(quoted "$PAGE_KEY")"
  printf 'GITHUB_TOKEN: %s\n' "$(quoted "$GITHUB_TOKEN")"
  printf 'GITHUB_REPO: "%s"\nGOOGLE_CLOUD_PROJECT: "%s"\nVERTEX_LOCATION: "%s"\n' "$REPO" "$PROJECT" "${LOCATION:-eu}"
  printf 'DAY_LIMIT: "%s"\nMONTH_LIMIT: "%s"\nDAY_STEP: "%s"\nSEK_PER_USD: "%s"\n' "$DAY" "$MONTH" "$STEP" "$RATE"
} > "$ENVS"
gcloud run deploy door --source . --region "$REGION" --service-account "$SA" --allow-unauthenticated \
  --env-vars-file "$ENVS" --timeout 1800 --concurrency 40 --max-instances 3 --memory 2Gi "${in_project[@]}"
URL=$(gcloud run services describe door --region "$REGION" --format='value(status.url)' "${in_project[@]}")

echo "5/6 The reader's way to the door: DOOR_URL and DOOR_TOKEN in $DATA/.env."
touch "$DATA/.env"
{ grep -v -e '^DOOR_URL=' -e '^DOOR_TOKEN=' "$DATA/.env" || true
  printf 'DOOR_URL=%s\nDOOR_TOKEN=%s\n' "$URL" "$DOOR_TOKEN"; } > "$DATA/.env.new"
mv "$DATA/.env.new" "$DATA/.env"

echo "6/6 The phone: a pinned issue that the workflow door-notify comments on."
ISSUE=$(gh variable get DOOR_ISSUE --repo "$REPO" 2>/dev/null || true)
if [ -z "$ISSUE" ]; then
  ISSUE=$(gh issue create --repo "$REPO" --title "Door" \
    --body "The door's notices land here as comments: at 80 % of the day's limit, and when a limit is reached." |
    sed 's|.*/||')
  gh issue pin "$ISSUE" --repo "$REPO"
  gh variable set DOOR_ISSUE --repo "$REPO" --body "$ISSUE"
fi

echo "Done. Open $URL on your phone and sign in with the page key. Then run the checks in door/README.md."
