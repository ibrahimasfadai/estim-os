#!/usr/bin/env bash
# Puts main's newest commit on the machine as the deploy account (README, Deploy), as the last step of deploy/golive.sh
# does as an owner: deploy/machine.sh <commit>, which takes the host, the repository, the bucket and the AI gateway's
# address from what golive.sh left on the machine. .github/workflows/deploy.yml runs it in a checkout of the commit,
# with the account's credentials file in $CREDENTIALS, and the project and the machine's zone in $PROJECT and $ZONE.
#
# Its log is public. gcloud names the project, the zone, the machine and the account, so nothing it says is shown, and
# the machine writes what it does into its own journal (sudo journalctl -t estim-deploy), not here. Each outcome is one
# line of this script's, and any but a deploy that ended, or one that had nothing to do, exits non-zero. A deploy that
# ended says a second line: how many stored results the new version built again (deploy/rebuild.py), counts alone. Its
# last line names the AI gateway the app on the server reaches, as that AI gateway named itself to deploy/machine.sh,
# asked at the address and with the token of the server's own settings; it is red unless that is the production one.
set -euo pipefail
cd "$(dirname "$0")/.."
say() { echo "ship.sh: $*"; }
fail() { echo "ship.sh: $*" >&2; exit 1; }
quiet() { "$@" >/dev/null 2>&1; }
# The line of counts deploy/rebuild.py said last on the machine, shown only when it is counts and these words: no name
# of a project, run or file the machine knows reaches this log.
COUNTS='^[0-9]+ rebuilt, [0-9]+ the same, [0-9]+ cannot be built, [0-9]+ kept for a stored change, '
COUNTS+='[0-9]+ being read, [0-9]+ failed$'
results() {
  if [[ $1 =~ $COUNTS ]]; then say "stored results: $1"; else
    say "stored results: not rebuilt, or the rebuild said no counts; the machine's journal says why:" \
      "sudo journalctl -u estim-rebuild"
  fi
}
# Production's name, and the one other an AI gateway of this project can give (ai_gateway/README.md, Two AI
# gateways). Any other answer is not shown: the log is public.
reaches() {
  case $1 in
    ai-gateway) say "the app on the server reaches the AI gateway ai-gateway, the production one." ;;
    ai-gateway-dev) fail "the app on the server reaches the AI gateway ai-gateway-dev, not the production one," \
      "ai-gateway: deploy/golive.sh sets the address and the token it reaches it with (README, Deploy)" ;;
    *) fail "the AI gateway at the server's address gives the server's token no name of an AI gateway of this" \
      "project: it refused the token, or for 4 minutes did not answer or ran code older than GET /name." \
      "deploy/golive.sh sets the address and the token (README, Deploy)" ;;
  esac
}
COMMIT=$(git rev-parse HEAD)
MAIN=$(git ls-remote origin refs/heads/main) || fail "GitHub did not say which commit main is at"
MAIN=${MAIN%%$'\t'*}
if [ "$MAIN" != "$COMMIT" ]; then
  say "main is at $MAIN now, after $COMMIT; its own run puts it on the server, so this one changes nothing."
  exit 0
fi

quiet gcloud auth login --cred-file="$CREDENTIALS" --quiet ||
  fail "gcloud did not take the deploy account's credentials"
SSH=(--zone="$ZONE" --tunnel-through-iap --ssh-key-expire-after=1h --project="$PROJECT" --quiet)
quiet gcloud compute scp deploy/machine.sh estim:estim-machine.sh "${SSH[@]}" ||
  fail "the deploy account did not reach the machine through IAP to copy deploy/machine.sh there"
said=$(gcloud compute ssh estim "${SSH[@]}" --command="sudo systemd-cat -t estim-deploy bash estim-machine.sh \
$COMMIT; code=\$?; sudo cat /run/estim-rebuilt 2>/dev/null; echo \$code \$(sudo cat /run/estim-gateway 2>/dev/null)" \
  2>/dev/null) ||
  fail "the deploy account lost its connection to the machine, or never had it; whether deploy/machine.sh ran is in" \
    "the machine's journal: sudo journalctl -t estim-deploy"
counts=${said%$'\n'*}
read -r code gateway _ <<< "${said##*$'\n'}"
case $code in
  0) say "$COMMIT runs on the server."
    results "${counts##*$'\n'}"
    reaches "$gateway" ;;
  75) fail "a reading runs on the server, so this deploy changed nothing and the server runs as it did. Run this" \
    "workflow again for main once the reading has ended: Actions, deploy, Run workflow." ;;
  *) [[ $code =~ ^[0-9]+$ ]] || code=unknown
    fail "deploy/machine.sh failed on the machine (exit $code); what it did is in the machine's journal: sudo" \
      "journalctl -t estim-deploy" ;;
esac
