#!/usr/bin/env bash
# Puts estim-os on a machine of its own in Google Cloud behind https, and moves it to this checkout's commit (README,
# Deploy). Run it in Cloud Shell, signed in as an owner of the AI gateway's project, from a clone whose commit is on
# GitHub:
#
#   deploy/golive.sh <host>           makes what is missing and changes nothing that is right, puts this commit on the
#                                     machine with deploy/machine.sh, and prints the address to point <host> at
#   deploy/golive.sh --print <host>   prints the commands it runs on a project that has none of it, and runs nothing
#
# It asks nothing and prints no secret. Run again while a reading runs, it changes nothing on the machine and fails.
set -euo pipefail
cd "$(dirname "$0")/.."
die() { echo "golive.sh: $*" >&2; exit 1; }
PRINT=
if [ "${1:-}" = --print ]; then PRINT=1; shift; fi
[ $# -eq 1 ] || die "usage: deploy/golive.sh [--print] <host>"
HOST=$1
[[ $HOST =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]] || die "not a host name: $HOST"
REGION=europe-north1
ZONES=("$REGION-a" "$REGION-b" "$REGION-c")    # the machine and its disk go in the first that has a machine to give
# Measured 13 Dec 2026: intake peaked at 0.4 GiB on the largest test tender and 2.1 GiB on a 485 MiB tender, so two
# readings at once and the server fit in 8 GB and not in 4.
MACHINE=e2-standard-2
IAP=35.235.240.0/20    # the addresses Google's IAP connects from, so SSH comes only through gcloud compute ssh
COMMIT=$(git rev-parse HEAD)

run() {    # prints the words with --print, else runs them; a word | joins two commands into a pipeline
  local w i line=
  if [ -n "$PRINT" ]; then
    for w in "$@"; do if [ "$w" = '|' ]; then line+='| '; else line+="$(printf '%q' "$w") "; fi; done
    echo "${line% }"
    return
  fi
  for ((i = 1; i <= $#; i++)); do
    if [ "${!i}" = '|' ]; then "${@:1:i-1}" | run "${@:i+1}"; return; fi
  done
  "$@"
}
quiet() { if [ -n "$PRINT" ]; then run "$@"; else run "$@" >/dev/null; fi; }
# Like quiet, and stderr too: there gcloud writes an operation's result, which for an API key made holds its string.
# What the command said is shown only when it fails, and then no key was made.
hushed() {
  local said
  if [ -n "$PRINT" ]; then run "$@"; return; fi
  said=$("$@" 2>&1) || { echo "$said" >&2; return 1; }
}
has() { [ -z "$PRINT" ] && "$@" >/dev/null 2>&1; }    # with --print nothing exists

if [ -n "$PRINT" ]; then
  PROJECT=${GOOGLE_CLOUD_PROJECT:-PROJECT} REPO=REPOSITORY GATEWAY=AI_GATEWAY_URL
else
  git diff --quiet HEAD || die "the checkout has changes; the machine gets the commit, so commit or drop them first"
  REPO=$(git remote get-url origin)
  [[ $REPO =~ ^https://github\.com/ ]] || die "origin is not an https address on GitHub: $REPO"
  git fetch --quiet origin
  [ -n "$(git branch -r --contains "$COMMIT")" ] || die "$COMMIT is not on GitHub; push it first"
  PROJECT=${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null)}
  [ -n "$PROJECT" ] || die "no GOOGLE_CLOUD_PROJECT and no project in gcloud's config"
  GATEWAY=$(gcloud run services describe ai-gateway --region="$REGION" --format='value(status.url)' \
    --project="$PROJECT" 2>/dev/null) || true
  [ -n "$GATEWAY" ] || die "no AI gateway in $PROJECT: ai_gateway/golive.sh comes first"
fi
P=(--project="$PROJECT" --quiet)
SA=estim-server@$PROJECT.iam.gserviceaccount.com
BUCKET=$PROJECT-estim-backups
SECRET=ai-gateway-token
KEY=identity-api-key

echo "1/9 Switching on Compute Engine, Secret Manager, IAP, Cloud Storage, Google's log-in service and API keys."
quiet gcloud services enable compute.googleapis.com secretmanager.googleapis.com iap.googleapis.com \
  storage.googleapis.com identitytoolkit.googleapis.com apikeys.googleapis.com "${P[@]}"

echo "2/9 The machine's identity $SA: it may read the two secrets, the accounts and the log-in's settings, and add a"
echo "    backup, nothing else."
has gcloud iam service-accounts describe "$SA" "${P[@]}" ||
  quiet gcloud iam service-accounts create estim-server --display-name="estim-os server" "${P[@]}"

echo "3/9 The backups' store: the bucket $BUCKET in the EU, private, each backup deleted 30 days after it came."
has gcloud storage buckets describe "gs://$BUCKET" "${P[@]}" ||
  quiet gcloud storage buckets create "gs://$BUCKET" --location=EU --uniform-bucket-level-access \
    --public-access-prevention "${P[@]}"
quiet gcloud storage buckets update "gs://$BUCKET" --lifecycle-file=deploy/backup-lifecycle.json \
  --uniform-bucket-level-access --public-access-prevention --clear-soft-delete "${P[@]}"
quiet gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member="serviceAccount:$SA" \
  --role=roles/storage.objectCreator "${P[@]}"

echo "4/9 The AI gateway's token in Secret Manager as $SECRET, in $REGION, which the machine's identity may read."
TOKEN_OF='import json, sys; env = json.load(sys.stdin)["spec"]["template"]["spec"]["containers"][0]["env"]; '\
'print(next(e["value"] for e in env if e["name"] == "AI_GATEWAY_TOKEN"), end="")'
has gcloud secrets describe "$SECRET" "${P[@]}" ||
  quiet gcloud run services describe ai-gateway --region="$REGION" --format=json "${P[@]}" '|' python3 -c "$TOKEN_OF" \
    '|' gcloud secrets create "$SECRET" --replication-policy=user-managed --locations="$REGION" --data-file=- "${P[@]}"
quiet gcloud secrets add-iam-policy-binding "$SECRET" --member="serviceAccount:$SA" \
  --role=roles/secretmanager.secretAccessor "${P[@]}"

echo "5/9 Log-in: the machine's identity may read the accounts and the log-in's settings in Google's console, and an"
echo "    API key that reaches Google's log-in service only is kept in Secret Manager as $KEY, which it may read."
quiet gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" --role=roles/firebaseauth.viewer \
  --condition=None "${P[@]}"
has gcloud services api-keys describe estim-login "${P[@]}" ||
  hushed gcloud services api-keys create --key-id=estim-login --display-name="estim-os log-in" \
    --api-target=service=identitytoolkit.googleapis.com "${P[@]}"
has gcloud secrets describe "$KEY" "${P[@]}" ||
  quiet gcloud services api-keys get-key-string estim-login --format='value(keyString)' "${P[@]}" \
    '|' gcloud secrets create "$KEY" --replication-policy=user-managed --locations="$REGION" --data-file=- "${P[@]}"
quiet gcloud secrets add-iam-policy-binding "$KEY" --member="serviceAccount:$SA" \
  --role=roles/secretmanager.secretAccessor "${P[@]}"
# Identity Platform switched on where Google has no log-in for the project, then in one request, so sign-up is never
# open while the provider is on: email and password the one way in, no one making or deleting an account of their own,
# and the password policy api/identity.py requires before each log-in. Admin v2, projects.updateConfig: what the mask
# leaves out stays as it is.
LOGIN='{"client": {"permissions": {"disabledUserSignup": true, "disabledUserDeletion": true}},'\
' "signIn": {"email": {"enabled": true, "passwordRequired": true}},'\
' "passwordPolicyConfig": {"passwordPolicyEnforcementState": "ENFORCE", "forceUpgradeOnSignin": true,'\
' "passwordPolicyVersions": [{"customStrengthOptions": {"minPasswordLength": 8}}]}}'
MASK=client.permissions.disabledUserSignup,client.permissions.disabledUserDeletion,signIn.email.enabled
MASK+=,signIn.email.passwordRequired,passwordPolicyConfig
HOLDS='import json, sys
def holds(want, have):
    if isinstance(want, dict):
        return isinstance(have, dict) and all(holds(v, have.get(k)) for k, v in want.items())
    if isinstance(want, list):
        return isinstance(have, list) and len(want) == len(have) and all(map(holds, want, have))
    return want == have
sys.exit(0 if holds(json.loads(sys.argv[1]), json.load(sys.stdin)) else 1)'
identity() {    # $1 $2 [$3]: a request to Google's log-in service as the one who runs this; prints Google's answer
  local words=(curl -sS --fail-with-body -X "$1" -H @- "https://identitytoolkit.googleapis.com$2")
  [ "$1" = GET ] || words+=(--data-binary "${3-}")
  if [ -n "$PRINT" ]; then run "${words[@]}"; return; fi
  # the token goes on stdin from printf, a builtin, so no process shows it in its arguments
  printf 'Authorization: Bearer %s\nX-Goog-User-Project: %s\nContent-Type: application/json\n' "$ACCESS" "$PROJECT" |
    "${words[@]}"
}
echo "    Google's log-in: Identity Platform on, email and password the one way in, no sign-up or deletion by the"
echo "    user, and a password of 8 characters at least, also at sign-in."
if [ -n "$PRINT" ]; then
  echo "# each request below takes Authorization: Bearer \$(gcloud auth print-access-token), X-Goog-User-Project:"
  echo "# $PROJECT and Content-Type: application/json on stdin, and prints none of them"
  identity POST "/v2/projects/$PROJECT/identityPlatform:initializeAuth"
  identity PATCH "/admin/v2/projects/$PROJECT/config?updateMask=$MASK" "$LOGIN"
else
  ACCESS=$(gcloud auth print-access-token)
  if ! CONFIG=$(identity GET "/admin/v2/projects/$PROJECT/config" 2>&1); then
    said=$(identity POST "/v2/projects/$PROJECT/identityPlatform:initializeAuth" 2>&1) ||
      die "Google has no log-in for $PROJECT ($CONFIG) and did not switch Identity Platform on: $said"
    CONFIG=$(identity GET "/admin/v2/projects/$PROJECT/config" 2>&1) || die "Google gives no log-in config: $CONFIG"
  fi
  if python3 -c "$HOLDS" "$LOGIN" <<< "$CONFIG"; then
    echo "    They are so already: nothing changed."
  else
    said=$(identity PATCH "/admin/v2/projects/$PROJECT/config?updateMask=$MASK" "$LOGIN" 2>&1) ||
      die "Google did not take the log-in's settings: $said"
  fi
fi
unset ACCESS CONFIG said    # the config and Google's answer to the change hold the project's browser key: not printed

echo "6/9 The network estim: https from anywhere, SSH only through IAP, nothing else."
has gcloud compute networks describe estim "${P[@]}" ||
  quiet gcloud compute networks create estim --subnet-mode=custom "${P[@]}"
has gcloud compute networks subnets describe estim --region="$REGION" "${P[@]}" ||
  quiet gcloud compute networks subnets create estim --network=estim --region="$REGION" --range=10.20.0.0/24 "${P[@]}"
has gcloud compute firewall-rules describe estim-https "${P[@]}" ||
  quiet gcloud compute firewall-rules create estim-https --network=estim --direction=INGRESS --action=ALLOW \
    --rules=tcp:80,tcp:443 --source-ranges=0.0.0.0/0 "${P[@]}"
has gcloud compute firewall-rules describe estim-ssh-iap "${P[@]}" ||
  quiet gcloud compute firewall-rules create estim-ssh-iap --network=estim --direction=INGRESS --action=ALLOW \
    --rules=tcp:22 --source-ranges="$IAP" "${P[@]}"

echo "7/9 The fixed outside address estim, and a snapshot each day of the data disk, kept 14 days."
has gcloud compute addresses describe estim --region="$REGION" "${P[@]}" ||
  quiet gcloud compute addresses create estim --region="$REGION" "${P[@]}"
has gcloud compute resource-policies describe estim-data-daily --region="$REGION" "${P[@]}" ||
  quiet gcloud compute resource-policies create snapshot-schedule estim-data-daily --region="$REGION" \
    --daily-schedule --start-time=02:00 --max-retention-days=14 --storage-location="$REGION" \
    --on-source-disk-delete=keep-auto-snapshots "${P[@]}"
if [ -n "$PRINT" ]; then
  ADDRESS=ADDRESS
else
  ADDRESS=$(gcloud compute addresses describe estim --region="$REGION" --format='value(address)' "${P[@]}")
fi

machine() {    # makes the machine in the zone $1; fails when the zone has none to give, and ends on any other failure
  local err made=
  { err=$(quiet gcloud compute instances create estim --zone="$1" --machine-type="$MACHINE" \
    --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud --boot-disk-size=20GB \
    --boot-disk-type=pd-balanced --disk=name=estim-data,device-name=estim-data,mode=rw,auto-delete=no \
    --subnet=estim --address="$ADDRESS" --service-account="$SA" --scopes=cloud-platform \
    --shielded-secure-boot --shielded-vtpm --shielded-integrity-monitoring --metadata=enable-oslogin=TRUE \
    "${P[@]}" 2>&1 >&3) && made=1; } 3>&1
  [ -z "$err" ] || echo "$err" >&2
  [ -n "$made" ] && return
  [[ $err == *ZONE_RESOURCE_POOL_EXHAUSTED* ]] || exit 1
  return 1
}

echo "8/9 The machine estim: $MACHINE, Ubuntu 24.04 LTS, the address, its own identity, the data disk in its zone."
ZONE=
for z in "${ZONES[@]}"; do has gcloud compute instances describe estim --zone="$z" "${P[@]}" && ZONE=$z; done
if [ -z "$ZONE" ]; then
  # The zones whose disk estim-data bears the mark estim=data, which only a made machine leaves: it holds the data.
  # Not lastAttachTimestamp, which a create refused for a full zone also stamps on the disk it names.
  USED=
  [ -n "$PRINT" ] || USED=$(gcloud compute disks list --format='value(name,zone.basename(),labels.estim)' \
    "${P[@]}" | awk '$1 == "estim-data" && $3 == "data" {printf "%s%s", s, $2; s = " "}')
  [[ $USED != *' '* ]] || die "the disk estim-data holds the data in $USED, and no machine is there: keep one of them"
  for z in ${USED:-${ZONES[*]}}; do
    has gcloud compute disks describe estim-data --zone="$z" "${P[@]}" ||
      quiet gcloud compute disks create estim-data --zone="$z" --size=50GB --type=pd-balanced \
        --resource-policies=estim-data-daily "${P[@]}"
    if machine "$z"; then ZONE=$z; break; fi
    [ -n "$USED" ] || echo "$z has no $MACHINE to give now; its blank disk estim-data stays there, unused."
  done
  [ -n "$ZONE" ] || die "no zone it may go to (${USED:-${ZONES[*]}}) has a $MACHINE to give now; run it again later"
fi
quiet gcloud compute disks add-labels estim-data --zone="$ZONE" --labels=estim=data "${P[@]}"
SSH=(--zone="$ZONE" --tunnel-through-iap "${P[@]}")

echo "9/9 This commit, $COMMIT, on the machine: deploy/machine.sh."
if [ -z "$PRINT" ]; then
  for _ in $(seq 30); do gcloud compute ssh estim "${SSH[@]}" --command=true >/dev/null 2>&1 && break; sleep 10; done
fi
run gcloud compute scp deploy/machine.sh estim:estim-machine.sh "${SSH[@]}"
run gcloud compute ssh estim "${SSH[@]}" \
  --command="sudo bash estim-machine.sh$(printf ' %q' "$HOST" "$COMMIT" "$REPO" "$BUCKET" "$GATEWAY")"

echo "Done. The machine is in $ZONE. Point $HOST at $ADDRESS with an A record. Once the name resolves, Caddy takes a"
echo "certificate for it by itself and https://$HOST answers. Then add the people in Google's console: README, Deploy."
