#!/usr/bin/env bash
# Puts estim-os on two machines of its own in Google Cloud behind https (README, Deploy): the live server, which the
# firm uses, and the development server, set up as the live one is, which calls the development AI gateway. It moves
# the development server to this checkout's commit, and the live server only when that runs no version yet. It also
# makes what lets a deploy started in GitHub put main's commit on the live server (.github/workflows/deploy.yml): the deploy
# account, and its log-in from GitHub for main of this clone's repository only; what lets GitHub run this script once
# the owner approves (.github/workflows/golive.yml): the account estim-golive, and its log-in from GitHub for that
# workflow's job alone; and the outside check, which mails the owner when https://<host> stops answering. Run it once
# in Cloud Shell, signed in as an owner of the AI gateways' project, from a clone at main's newest commit, which it
# checks first, and from then on by golive.yml:
#
#   [ALERT_EMAIL=<email>] deploy/golive.sh <host>
#                                     makes what is missing and changes nothing that is right, puts this commit on the
#                                     machines with deploy/machine.sh as above, and prints the addresses to point <host>
#                                     and dev.<host> at and the Actions secrets the deploy from GitHub reads; the check
#                                     mails ALERT_EMAIL, by default the account gcloud is signed in as
#   deploy/golive.sh --print <host>   prints the commands it runs on a project that has none of it, and runs nothing
#
# It asks nothing and prints no secret. Run again while a reading runs on the development server, it changes nothing
# there and fails.
set -euo pipefail
cd "$(dirname "$0")/.."
die() { echo "golive.sh: $*" >&2; exit 1; }
PRINT=
if [ "${1:-}" = --print ]; then PRINT=1; shift; fi
[ $# -eq 1 ] || die "usage: deploy/golive.sh [--print] <host>"
HOST=$1
[[ $HOST =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]] || die "not a host name: $HOST"
REGION=europe-north1
ZONES=("$REGION-a" "$REGION-b" "$REGION-c")    # the live machine goes in the first that has a machine to give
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
. deploy/known.sh    # known, which each grant below goes through: an account it names may be moments old
[ -z "$PRINT" ] || known() { run "$@"; }    # with --print it prints the grant
# GitHub's API for the repository, with the token of the run of GitHub Actions it is in, on stdin, where there is one:
# GitHub answers an address 60 calls an hour without one, and a runner shares its address.
repository() {
  if [ -n "${GH_TOKEN:-}" ]; then
    printf 'Authorization: Bearer %s\n' "$GH_TOKEN" | curl -fsSL -H @- "https://api.github.com/repos/$GITHUB$1"
  else
    curl -fsSL "https://api.github.com/repos/$GITHUB$1"
  fi
}
gateway_url() {    # the address of the AI gateway $1, or nothing
  gcloud run services describe "$1" --region="$REGION" --format='value(status.url)' --project="$PROJECT" 2>/dev/null ||
    true
}

if [ -n "$PRINT" ]; then
  PROJECT=${GOOGLE_CLOUD_PROJECT:-PROJECT} REPO=REPOSITORY GATEWAY=AI_GATEWAY_URL DEV_GATEWAY=AI_GATEWAY_DEV_URL
  NUMBER=PROJECT_NUMBER GITHUB=OWNER/REPOSITORY REPO_ID=REPOSITORY_ID EMAIL=ALERT_EMAIL
  NAME=$GITHUB SUBJECT=SUB_CLAIM_PREFIX
else
  git diff --quiet HEAD || die "the checkout has changes; the machine gets the commit, so commit or drop them first"
  REPO=$(git remote get-url origin)
  [[ $REPO =~ ^https://github\.com/ ]] || die "origin is not an https address on GitHub: $REPO"
  # The machine gets this commit, so the clone must be main's newest: an earlier clone, as Cloud Shell keeps one, would
  # put older code over newer and say it was done.
  MAIN=$(git ls-remote origin refs/heads/main 2>/dev/null) || MAIN=
  MAIN=${MAIN%%$'\t'*}
  [ -n "$MAIN" ] || die "could not ask GitHub for main's newest commit, so nothing ran: run this again where GitHub" \
    "answers"
  [ "$MAIN" = "$COMMIT" ] || die "this clone is at $COMMIT, not main's newest $MAIN, so nothing ran: run git checkout" \
    "main && git pull, then this again"
  GITHUB=${REPO#https://github.com/}
  GITHUB=${GITHUB%.git}
  # The id stays when the repository is renamed or moves to another owner; its name does not. The name as GitHub spells
  # it is the one in its runs' tokens.
  REPO_ID=$(repository "" |
    python3 -c 'import json, sys; r = json.load(sys.stdin); print(r["id"], r["full_name"])') ||
    die "GitHub gives no id of $GITHUB"
  NAME=${REPO_ID#* } REPO_ID=${REPO_ID%% *}
  [[ $REPO_ID =~ ^[0-9]+$ ]] || die "GitHub gives no id of $GITHUB: $REPO_ID"
  [[ $NAME =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || die "GitHub gives no name of $GITHUB: $NAME"
  # How a run of the repository names itself to Google, the subject of its token: GitHub's default form, which this
  # repository's runs have in its newer spelling with the owner's and the repository's ids.
  SUBJECT=$(repository /actions/oidc/customization/sub |
    python3 -c 'import json, sys; s = json.load(sys.stdin); print(s["sub_claim_prefix"] if s["use_default"] else "")') ||
    die "GitHub does not say how the runs of $GITHUB name themselves"
  [[ $SUBJECT =~ ^repo:[^:]+$ ]] || die "the runs of $GITHUB name themselves otherwise than by GitHub's default: $SUBJECT"
  PROJECT=${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null)}
  [ -n "$PROJECT" ] || die "no GOOGLE_CLOUD_PROJECT and no project in gcloud's config"
  GATEWAY=$(gateway_url ai-gateway)
  [ -n "$GATEWAY" ] || die "no AI gateway in $PROJECT: ai_gateway/golive.sh comes first"
  DEV_GATEWAY=$(gateway_url ai-gateway-dev)
  [ -n "$DEV_GATEWAY" ] || die "no development AI gateway in $PROJECT: ai_gateway/golive-dev.sh comes first"
  NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
  EMAIL=${ALERT_EMAIL:-$(gcloud config get-value account 2>/dev/null)}
  [ -n "$EMAIL" ] || die "no ALERT_EMAIL and no account in gcloud's config: the outside check has no one to mail"
fi
P=(--project="$PROJECT" --quiet)
DEPLOY=estim-deploy@$PROJECT.iam.gserviceaccount.com
POOL=projects/$NUMBER/locations/global/workloadIdentityPools/github
PROVIDER=$POOL/providers/estim-os-main
GOLIVE=estim-golive@$PROJECT.iam.gserviceaccount.com
RUNS=projects/$NUMBER/locations/global/workloadIdentityPools/golive
KEY=identity-api-key
# What estim-golive may do, each role for the steps below that need it. Granting roles on the project is among it, so
# it may give itself any other role: it is an owner of the project in all but the name. Not Owner itself, which Google
# grants only in its console to a project that is in no organization.
RUNNER_ROLES=(
  roles/serviceusage.serviceUsageAdmin     # 1, and the log-in's requests in 3
  roles/resourcemanager.projectIamAdmin    # 2, 5, 7 and 8: the grants on the project
  roles/iam.serviceAccountAdmin            # 2, 5, 7 and 8: the accounts, and who may act as them
  roles/iam.workloadIdentityPoolAdmin      # 2 and 5: the log-ins from GitHub
  roles/storage.admin                      # 7 and 8: the backups' buckets
  roles/run.viewer                         # 7 and 8: the AI gateways' tokens, read from their services
  roles/secretmanager.admin                # 3, 7 and 8
  roles/serviceusage.apiKeysAdmin          # 3
  roles/firebaseauth.admin                 # 3: the log-in's settings
  roles/compute.admin                      # 4, 7 and 8
  roles/iam.serviceAccountUser             # 7 and 8: each machine runs as its identity
  roles/iam.roleAdmin                      # 5: the deploy account's role
  roles/iap.admin                          # 7 and 8: the deploy account's tunnels
  roles/monitoring.editor                  # 6
  roles/compute.osAdminLogin               # 7 and 8: root on the machines, as the deploy account has it
  roles/iap.tunnelResourceAccessor         # 7 and 8: SSH through IAP
  roles/logging.logWriter                  # what this script says, which golive.yml keeps in Cloud Logging
)

echo "1/8 Switching on Compute Engine, Secret Manager, IAP, Cloud Storage, Google's log-in service, API keys, Cloud"
echo "    Monitoring, and for the runs from GitHub IAM, its tokens for accounts, the exchange of GitHub's token, and"
echo "    OS Login."
quiet gcloud services enable compute.googleapis.com secretmanager.googleapis.com iap.googleapis.com \
  storage.googleapis.com identitytoolkit.googleapis.com apikeys.googleapis.com monitoring.googleapis.com \
  iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com oslogin.googleapis.com "${P[@]}"

echo "2/8 This script from GitHub: the account $GOLIVE, which a run of GitHub Actions gets only for"
echo "    .github/workflows/golive.yml on main of $NAME (id $REPO_ID), started by hand, in its environment golive,"
echo "    where it waits for the owner's approval. It may do all this script does, and comes first, so that a run"
echo "    from GitHub gives it a role a later step needs once this script names the role."
# Its log-in has a pool of its own: Google names a run by the pool its token came through, not by the provider, so
# the subject below is reached through no other provider, and estim-os-main's runs reach nothing in this pool.
RUN_CONDITION="assertion.repository_id == '$REPO_ID' && assertion.ref == 'refs/heads/main' &&"
RUN_CONDITION+=" assertion.event_name == 'workflow_dispatch' && assertion.environment == 'golive' &&"
RUN_CONDITION+=" assertion.workflow_ref == '$NAME/.github/workflows/golive.yml@refs/heads/main'"
has gcloud iam service-accounts describe "$GOLIVE" "${P[@]}" ||
  quiet gcloud iam service-accounts create estim-golive --display-name="estim-os golive.sh from GitHub" "${P[@]}"
for role in "${RUNNER_ROLES[@]}"; do
  known gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$GOLIVE" --role="$role" \
    --condition=None "${P[@]}"
done
has gcloud iam workload-identity-pools describe golive --location=global "${P[@]}" ||
  quiet gcloud iam workload-identity-pools create golive --location=global --display-name="golive.yml on GitHub" \
    "${P[@]}"
RUN_OIDC=(golive --location=global --workload-identity-pool=golive
  --issuer-uri=https://token.actions.githubusercontent.com --attribute-mapping=google.subject=assertion.sub
  --attribute-condition="$RUN_CONDITION")
if has gcloud iam workload-identity-pools providers describe golive --location=global --workload-identity-pool=golive \
  "${P[@]}"; then
  quiet gcloud iam workload-identity-pools providers update-oidc "${RUN_OIDC[@]}" "${P[@]}"    # sets back what was changed
else
  quiet gcloud iam workload-identity-pools providers create-oidc "${RUN_OIDC[@]}" "${P[@]}"
fi
# One subject: a job of this repository in the environment golive, whose rules on GitHub ask the owner.
known gcloud iam service-accounts add-iam-policy-binding "$GOLIVE" \
  --member="principal://iam.googleapis.com/$RUNS/subject/$SUBJECT:environment:golive" \
  --role=roles/iam.workloadIdentityUser "${P[@]}"

echo "3/8 Log-in: an API key that reaches Google's log-in service only, kept in Secret Manager as $KEY, which each"
echo "    server's identity may read (steps 7 and 8)."
has gcloud services api-keys describe estim-login "${P[@]}" ||
  hushed gcloud services api-keys create --key-id=estim-login --display-name="estim-os log-in" \
    --api-target=service=identitytoolkit.googleapis.com "${P[@]}"
has gcloud secrets describe "$KEY" "${P[@]}" ||
  quiet gcloud services api-keys get-key-string estim-login --format='value(keyString)' "${P[@]}" \
    '|' gcloud secrets create "$KEY" --replication-policy=user-managed --locations="$REGION" --data-file=- "${P[@]}"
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
google() {    # $1 $2 [$3]: the request $1 to Google's API at $2 as the one who runs this; prints Google's answer
  local words=(curl -sS --fail-with-body -X "$1" -H @- "$2")
  [ "$1" = GET ] || words+=(--data-binary "${3-}")
  if [ -n "$PRINT" ]; then run "${words[@]}"; return; fi
  # the token goes on stdin from printf, a builtin, so no process shows it in its arguments
  printf 'Authorization: Bearer %s\nX-Goog-User-Project: %s\nContent-Type: application/json\n' "$ACCESS" "$PROJECT" |
    "${words[@]}"
}
IDENTITY=https://identitytoolkit.googleapis.com
echo "    Google's log-in: Identity Platform on, email and password the one way in, no sign-up or deletion by the"
echo "    user, and a password of 8 characters at least, also at sign-in."
if [ -n "$PRINT" ]; then
  echo "# each curl below takes Authorization: Bearer \$(gcloud auth print-access-token), X-Goog-User-Project:"
  echo "# $PROJECT and Content-Type: application/json on stdin, and prints none of them"
  google POST "$IDENTITY/v2/projects/$PROJECT/identityPlatform:initializeAuth"
  google PATCH "$IDENTITY/admin/v2/projects/$PROJECT/config?updateMask=$MASK" "$LOGIN"
else
  ACCESS=$(gcloud auth print-access-token)
  if ! CONFIG=$(google GET "$IDENTITY/admin/v2/projects/$PROJECT/config" 2>&1); then
    said=$(google POST "$IDENTITY/v2/projects/$PROJECT/identityPlatform:initializeAuth" 2>&1) ||
      die "Google has no log-in for $PROJECT ($CONFIG) and did not switch Identity Platform on: $said"
    CONFIG=$(google GET "$IDENTITY/admin/v2/projects/$PROJECT/config" 2>&1) ||
      die "Google gives no log-in config: $CONFIG"
  fi
  if python3 -c "$HOLDS" "$LOGIN" <<< "$CONFIG"; then
    echo "    They are so already: nothing changed."
  else
    said=$(google PATCH "$IDENTITY/admin/v2/projects/$PROJECT/config?updateMask=$MASK" "$LOGIN" 2>&1) ||
      die "Google did not take the log-in's settings: $said"
  fi
fi
unset ACCESS CONFIG said    # the config and Google's answer to the change hold the project's browser key: not printed

echo "4/8 The network estim: https from anywhere, SSH only through IAP, nothing else; and a snapshot each day of each"
echo "    data disk, kept 14 days."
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
has gcloud compute resource-policies describe estim-data-daily --region="$REGION" "${P[@]}" ||
  quiet gcloud compute resource-policies create snapshot-schedule estim-data-daily --region="$REGION" \
    --daily-schedule --start-time=02:00 --max-retention-days=14 --storage-location="$REGION" \
    --on-source-disk-delete=keep-auto-snapshots "${P[@]}"

echo "5/8 The deploy from GitHub: the account $DEPLOY,"
echo "    which a run of GitHub Actions gets only on main of $GITHUB (id $REPO_ID), for a push or a"
echo "    start by hand, and which may run deploy/machine.sh as root on each machine through IAP and nothing else."
# Google's own condition on the provider: no run of another repository, branch, pull request or event gets a token.
CONDITION="assertion.repository_id == '$REPO_ID' && assertion.ref == 'refs/heads/main' &&"
CONDITION+=" (assertion.event_name == 'push' || assertion.event_name == 'workflow_dispatch')"
has gcloud iam workload-identity-pools describe github --location=global "${P[@]}" ||
  quiet gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions" "${P[@]}"
OIDC=(estim-os-main --location=global --workload-identity-pool=github
  --issuer-uri=https://token.actions.githubusercontent.com
  --attribute-mapping=google.subject=assertion.sub,attribute.repository_id=assertion.repository_id
  --attribute-condition="$CONDITION")
if has gcloud iam workload-identity-pools providers describe estim-os-main --location=global \
  --workload-identity-pool=github "${P[@]}"; then
  quiet gcloud iam workload-identity-pools providers update-oidc "${OIDC[@]}" "${P[@]}"    # sets back what was changed
else
  quiet gcloud iam workload-identity-pools providers create-oidc "${OIDC[@]}" "${P[@]}"
fi
has gcloud iam service-accounts describe "$DEPLOY" "${P[@]}" ||
  quiet gcloud iam service-accounts create estim-deploy --display-name="estim-os deploy from GitHub" "${P[@]}"
known gcloud iam service-accounts add-iam-policy-binding "$DEPLOY" \
  --member="principalSet://iam.googleapis.com/$POOL/attribute.repository_id/$REPO_ID" \
  --role=roles/iam.workloadIdentityUser "${P[@]}"
# gcloud compute ssh reads the project's settings, which Google grants only on the project: that one permission.
has gcloud iam roles describe estimDeploy "${P[@]}" ||
  quiet gcloud iam roles create estimDeploy --title="estim-os deploy: the project's settings for gcloud compute ssh" \
    --permissions=compute.projects.get --stage=GA "${P[@]}"
known gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$DEPLOY" \
  --role="projects/$PROJECT/roles/estimDeploy" --condition=None "${P[@]}"

echo "6/8 The outside check estim: each minute, from each of Google's regions, https://$HOST/api/projects on a"
echo "    valid certificate, which the server answers with 401 and Caddy, when the server does not answer, with 502."
echo "    When two regions or more see it fail for 4 minutes, Google mails $EMAIL, and again when it answers."
UPTIME=(--path=/api/projects --validate-ssl=true --period=1 --timeout=10)
CHECK= POLICY= CHANNEL=
channel() {    # the name of the email channel to $EMAIL
  gcloud beta monitoring channels list --format='value(name,type,labels.email_address)' "${P[@]}" |
    awk -F'\t' -v to="$EMAIL" '$2 == "email" && $3 == to {print $1; exit}'
}
if [ -z "$PRINT" ]; then
  CHECK=$(gcloud monitoring uptime list-configs --format='value(name,displayName,monitoredResource.labels.host)' \
    "${P[@]}" | awk -F'\t' -v host="$HOST" '$2 == "estim" && $3 == host {print $1; exit}')
  POLICY=$(gcloud beta monitoring policies list --format='value(name,displayName)' "${P[@]}" |
    awk -F'\t' '$2 == "estim" {print $1; exit}')
  CHANNEL=$(channel)
fi
if [ -n "$CHECK" ]; then    # sets back what was changed in the console
  quiet gcloud monitoring uptime update "${CHECK##*/}" "${UPTIME[@]}" --set-status-codes=401 "${P[@]}"
else
  quiet gcloud monitoring uptime create estim --resource-type=uptime-url \
    --resource-labels="host=$HOST,project_id=$PROJECT" --protocol=https "${UPTIME[@]}" --status-codes=401 "${P[@]}"
fi
if [ -z "$CHANNEL" ]; then
  quiet gcloud beta monitoring channels create --display-name=estim --type=email \
    --channel-labels="email_address=$EMAIL" "${P[@]}"
  if [ -n "$PRINT" ]; then CHANNEL=projects/$PROJECT/notificationChannels/CHANNEL; else CHANNEL=$(channel); fi
  [ -n "$CHANNEL" ] || die "Google lists no email channel to $EMAIL after making it"
fi
# The uptime policy of Google's JSON policies, on this host: the newest answer of each region in the last 20 minutes,
# and the count of regions whose answer failed. A policy made through the API mails when it opens and when it closes.
# 4 minutes, as each region asks again within one: a deploy stops the server for 14 s on a runner (#81, finding 4),
# and a stop under 3 minutes keeps two failed regions for less than 4, so it mails no one.
ALERT=$(python3 -c 'import json, sys
host, channel = sys.argv[1:]
check = f"https://{host}/api/projects"
fails = " AND ".join(["metric.type=\"monitoring.googleapis.com/uptime_check/check_passed\"",
                      "resource.type=\"uptime_url\"", f"resource.label.host=\"{host}\""])
print(json.dumps({
    "displayName": "estim", "combiner": "OR", "notificationChannels": [channel],
    "documentation": {"mimeType": "text/markdown", "content": f"{check} does not answer 401 from two regions or "
                      "more, so the firm cannot reach the app. On the machine: sudo journalctl -u estim -u caddy"},
    "conditions": [{"displayName": f"{check} fails from two regions or more", "conditionThreshold": {
        "filter": fails, "comparison": "COMPARISON_GT", "thresholdValue": 1, "duration": "240s",
        "trigger": {"count": 1}, "aggregations": [{
            "alignmentPeriod": "1200s", "perSeriesAligner": "ALIGN_NEXT_OLDER",
            "crossSeriesReducer": "REDUCE_COUNT_FALSE", "groupByFields": ["resource.label.*"]}]}}]}))' "$HOST" "$CHANNEL")
if [ -n "$POLICY" ]; then    # sets back what was changed in the console
  quiet gcloud beta monitoring policies update "$POLICY" --policy="$ALERT" "${P[@]}"
else
  quiet gcloud beta monitoring policies create --policy="$ALERT" "${P[@]}"
fi

TOKEN_OF='import json, sys; env = json.load(sys.stdin)["spec"]["template"]["spec"]["containers"][0]["env"]; '\
'print(next(e["value"] for e in env if e["name"] == "AI_GATEWAY_TOKEN"), end="")'
# IAP's tunnel to one machine; gcloud has no command for it, so its policy is read and written through IAP's API.
GRANT='import json, sys
policy, role, member = json.load(sys.stdin), sys.argv[1], sys.argv[2]
bindings = policy.setdefault("bindings", [])
if not any(b["role"] == role and member in b["members"] and "condition" not in b for b in bindings):
    bindings.append({"role": role, "members": [member]})
    print(json.dumps({"policy": policy}))'
POINT=()    # each host, and the address to point it at

# Makes the machine $1 in the zone $2 at the address $3 as the identity $4; fails when the zone has none to give, and
# ends on any other failure. Each machine names its data disk estim-data, as deploy/machine.sh finds it by that name.
machine() {
  local err made=
  { err=$(quiet gcloud compute instances create "$1" --zone="$2" --machine-type="$MACHINE" \
    --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud --boot-disk-size=20GB \
    --boot-disk-type=pd-balanced --disk=name="$1-data",device-name=estim-data,mode=rw,auto-delete=no \
    --subnet=estim --address="$3" --service-account="$4" --scopes=cloud-platform \
    --shielded-secure-boot --shielded-vtpm --shielded-integrity-monitoring --metadata=enable-oslogin=TRUE \
    "${P[@]}" 2>&1 >&3) && made=1; } 3>&1
  [ -z "$err" ] || echo "$err" >&2
  [ -n "$made" ] && return
  [[ $err == *ZONE_RESOURCE_POOL_EXHAUSTED* ]] || exit 1
  return 1
}

# A server's steps in Google, the same for each but for its names. $1 names its machine and its fixed outside address,
# its own identity $1-server, data disk $1-data and backups' bucket $PROJECT-$1-backups. It answers at https://$2 and
# calls the AI gateway $3 with the token in the secret $3-token, which its identity reads and no other server's does.
# Its machine goes in the first of the zones after these that has one to give; ZONE is that zone after.
server() {
  local name=$1 host=$2 gateway=$3 sa=$1-server@$PROJECT.iam.gserviceaccount.com bucket=$PROJECT-$1-backups
  local secret=$3-token disk=$1-data address=ADDRESS z used tunnel tunnels change said
  shift 3
  echo "    Its identity $sa: it may read the secrets $secret and $KEY, the accounts and the log-in's"
  echo "    settings, and add a backup, nothing else."
  has gcloud iam service-accounts describe "$sa" "${P[@]}" ||
    quiet gcloud iam service-accounts create "$name-server" --display-name="estim-os server $name" "${P[@]}"
  known gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$sa" \
    --role=roles/firebaseauth.viewer --condition=None "${P[@]}"
  known gcloud secrets add-iam-policy-binding "$KEY" --member="serviceAccount:$sa" \
    --role=roles/secretmanager.secretAccessor "${P[@]}"

  echo "    Its backups' store: the bucket $bucket in the EU, private, each backup deleted 30 days after it came."
  has gcloud storage buckets describe "gs://$bucket" "${P[@]}" ||
    quiet gcloud storage buckets create "gs://$bucket" --location=EU --uniform-bucket-level-access \
      --public-access-prevention "${P[@]}"
  quiet gcloud storage buckets update "gs://$bucket" --lifecycle-file=deploy/backup-lifecycle.json \
    --uniform-bucket-level-access --public-access-prevention --clear-soft-delete "${P[@]}"
  known gcloud storage buckets add-iam-policy-binding "gs://$bucket" --member="serviceAccount:$sa" \
    --role=roles/storage.objectCreator "${P[@]}"

  echo "    The token of the AI gateway $gateway in Secret Manager as $secret, in $REGION."
  has gcloud secrets describe "$secret" "${P[@]}" ||
    quiet gcloud run services describe "$gateway" --region="$REGION" --format=json "${P[@]}" \
      '|' python3 -c "$TOKEN_OF" \
      '|' gcloud secrets create "$secret" --replication-policy=user-managed --locations="$REGION" --data-file=- \
      "${P[@]}"
  known gcloud secrets add-iam-policy-binding "$secret" --member="serviceAccount:$sa" \
    --role=roles/secretmanager.secretAccessor "${P[@]}"

  echo "    The fixed outside address $name, and the machine $name: $MACHINE, Ubuntu 24.04 LTS, the address, its"
  echo "    identity, and its data disk $disk in its zone, with the daily snapshot."
  has gcloud compute addresses describe "$name" --region="$REGION" "${P[@]}" ||
    quiet gcloud compute addresses create "$name" --region="$REGION" "${P[@]}"
  [ -n "$PRINT" ] ||
    address=$(gcloud compute addresses describe "$name" --region="$REGION" --format='value(address)' "${P[@]}")
  POINT+=("$host" "$address")
  ZONE=
  for z in "$@"; do has gcloud compute instances describe "$name" --zone="$z" "${P[@]}" && ZONE=$z; done
  if [ -z "$ZONE" ]; then
    # The zones whose disk $disk bears the mark estim=data, which only a made machine leaves: it holds the data. Not
    # lastAttachTimestamp, which a create refused for a full zone also stamps on the disk it names.
    used=
    [ -n "$PRINT" ] || used=$(gcloud compute disks list --format='value(name,zone.basename(),labels.estim)' \
      "${P[@]}" | awk -v disk="$disk" '$1 == disk && $3 == "data" {printf "%s%s", s, $2; s = " "}')
    [[ $used != *' '* ]] || die "the disk $disk holds the data in $used, and no machine is there: keep one of them"
    for z in ${used:-$*}; do
      has gcloud compute disks describe "$disk" --zone="$z" "${P[@]}" ||
        quiet gcloud compute disks create "$disk" --zone="$z" --size=50GB --type=pd-balanced \
          --resource-policies=estim-data-daily "${P[@]}"
      if machine "$name" "$z" "$address" "$sa"; then ZONE=$z; break; fi
      [ -n "$used" ] || echo "$z has no $MACHINE to give now; its blank disk $disk stays there, unused."
    done
    [ -n "$ZONE" ] || die "no zone it may go to (${used:-$*}) has a $MACHINE to give now; run it again later"
  fi
  quiet gcloud compute disks add-labels "$disk" --zone="$ZONE" --labels=estim=data "${P[@]}"

  echo "    The deploy account may log in to the machine $name as root through IAP."
  # OS Login lets no one onto a machine that runs as an identity who may not act as that identity.
  known gcloud iam service-accounts add-iam-policy-binding "$sa" --member="serviceAccount:$DEPLOY" \
    --role=roles/iam.serviceAccountUser "${P[@]}"
  known gcloud compute instances add-iam-policy-binding "$name" --zone="$ZONE" --member="serviceAccount:$DEPLOY" \
    --role=roles/compute.osAdminLogin "${P[@]}"
  tunnel=https://iap.googleapis.com/v1/projects/$NUMBER/iap_tunnel/zones/$ZONE/instances/$name
  if [ -n "$PRINT" ]; then
    google POST "$tunnel:setIamPolicy" \
      "$(python3 -c "$GRANT" roles/iap.tunnelResourceAccessor "serviceAccount:$DEPLOY" <<< '{}')"
  else
    ACCESS=$(gcloud auth print-access-token)
    tunnels=$(google POST "$tunnel:getIamPolicy" '{"options": {"requestedPolicyVersion": 3}}' 2>&1) ||
      die "IAP gives no policy of the tunnel to the machine $name: $tunnels"
    change=$(python3 -c "$GRANT" roles/iap.tunnelResourceAccessor "serviceAccount:$DEPLOY" <<< "$tunnels")
    if [ -n "$change" ]; then
      said=$(google POST "$tunnel:setIamPolicy" "$change" 2>&1) || die "IAP did not take the deploy account: $said"
    fi
    unset ACCESS
  fi
}

reach() {    # waits up to 5 minutes for the machine $1 to take SSH, as a new one does once it has booted
  [ -n "$PRINT" ] && return
  for _ in $(seq 30); do gcloud compute ssh "$1" "${SSH[@]}" --command=true >/dev/null 2>&1 && return; sleep 10; done
}
# Whether the machine $1 runs no version yet: it has no unit estim, which is how deploy/machine.sh tells a new machine.
# With --print nothing exists.
fresh() {
  local said=
  [ -n "$PRINT" ] && return
  reach "$1"
  said=$(gcloud compute ssh "$1" "${SSH[@]}" \
    --command='systemctl cat estim.service >/dev/null 2>&1 && echo runs || echo new' 2>/dev/null) || true
  case $said in
    new) return 0 ;;
    runs) return 1 ;;
    *) die "the machine $1 did not say whether it runs a version, so nothing was put on it: run this again" ;;
  esac
}
put() {    # this commit on the machine $1 at https://$2, which calls the AI gateway $3 at $4: deploy/machine.sh
  reach "$1"
  run gcloud compute scp deploy/machine.sh "$1:estim-machine.sh" "${SSH[@]}"
  run gcloud compute ssh "$1" "${SSH[@]}" \
    --command="sudo bash estim-machine.sh$(printf ' %q' "$2" "$COMMIT" "$REPO" "$PROJECT-$1-backups" "$4" "$3-token")"
}

echo "7/8 The live server, which the firm uses, at https://$HOST; and this commit, $COMMIT, on it only when it runs no"
echo "    version yet: deploy/machine.sh. A version it runs stays."
server estim "$HOST" ai-gateway "${ZONES[@]}"
# A runner of GitHub makes a key pair of its own each run, which would stay on estim-golive for good: there it ends
# after an hour, as the deploy's does. The owner's key in Cloud Shell stays between runs and keeps no end, as gcloud
# would give the one key already there that end on each run.
SSH=(--zone="$ZONE" --tunnel-through-iap ${GITHUB_ACTIONS:+--ssh-key-expire-after=1h} "${P[@]}")
if fresh estim; then
  put estim "$HOST" ai-gateway "$GATEWAY"
else
  echo "    The live server runs a version already: it stays, with its host and repository (README, Deploy)."
fi

echo "8/8 The development server, set up as the live one is in its zone, at https://dev.$HOST, which calls the"
echo "    development AI gateway; and this commit, $COMMIT, on it: deploy/machine.sh."
server estim-dev "dev.$HOST" ai-gateway-dev "$ZONE"
put estim-dev "dev.$HOST" ai-gateway-dev "$DEV_GATEWAY"

echo "Done. The machines are in $ZONE. Point each host at its address with an A record:"
printf '  %s A %s\n' "${POINT[@]}"
echo "Once a name resolves, Caddy takes a certificate for it by itself and its https address answers; until then the"
echo "outside check mails $EMAIL that https://$HOST does not. Then add the people in Google's console: README, Deploy."
echo "The deploy from GitHub reads these Actions secrets of $GITHUB; none is a key. Set them as an admin of it:"
printf '  gh secret set %s --repo %s --body %q\n' DEPLOY_PROVIDER "$GITHUB" "$PROVIDER" DEPLOY_ACCOUNT "$GITHUB" \
  "$DEPLOY" DEPLOY_PROJECT "$GITHUB" "$PROJECT" DEPLOY_ZONE "$GITHUB" "$ZONE"
echo "This script's run from GitHub reads DEPLOY_PROJECT too, the host, which the nightly check reads as well, and in its"
echo "environment golive, which an admin makes first (README, Deploy), its account and whom the outside check mails:"
printf '  gh secret set %s --repo %s --body %q\n' PROBE_HOST "$GITHUB" "$HOST"
printf '  gh secret set %s --env golive --repo %s --body %q\n' GOLIVE_PROVIDER "$GITHUB" "$RUNS/providers/golive" \
  GOLIVE_ACCOUNT "$GITHUB" "$GOLIVE" ALERT_EMAIL "$GITHUB" "$EMAIL"
