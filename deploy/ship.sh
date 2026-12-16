#!/usr/bin/env bash
# Puts main's newest commit on a server as the deploy account (README, Deploy): deploy/machine.sh <commit> on the
# machine its one word names, estim-dev for the development server or estim for the live one, which takes the host,
# the repository, the bucket and the AI gateway's address from what deploy/golive.sh left on it.
# .github/workflows/deploy.yml runs deploy/ship.sh estim-dev in a checkout of each merge, with the account's credentials
# file in $CREDENTIALS, and the project and the machines' zone in $PROJECT and $ZONE.
#
# Its log is public. gcloud names the project, the zone, the machine and the account, so nothing it says is shown, and
# the machine writes what it does into its own journal (sudo journalctl -t estim-deploy), not here. Each outcome is one
# line of this script's, and any but a deploy that ended, or one that had nothing to do, exits non-zero. A deploy that
# ended says a second line: how many stored results the new version built again (deploy/rebuild.py), counts alone. Its
# last line names the server and the AI gateway the app on it reaches, as that AI gateway named itself to
# deploy/machine.sh, asked at the address and with the token of the server's own settings; it is red unless that is the
# server's own, and only then does it write commit=<commit> to $GITHUB_OUTPUT, where deploy.yml reads that it ran.
set -euo pipefail
cd "$(dirname "$0")/.."
say() { echo "ship.sh: $*"; }
fail() { echo "ship.sh: $*" >&2; exit 1; }
quiet() { "$@" >/dev/null 2>&1; }
# Each server, and the AI gateway it calls (ai_gateway/README.md, Two AI gateways)
case ${1:-} in
  estim-dev) SERVER="the development server" WANT=ai-gateway-dev KIND=development ;;
  estim) SERVER="the live server" WANT=ai-gateway KIND=production ;;
  *) fail "usage: deploy/ship.sh estim-dev|estim" ;;
esac
NAME=$1    # the machine's, as deploy/golive.sh names it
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
# The server's own AI gateway, and the other one of this project. Any other answer is not shown: the log is public.
reaches() {
  case $1 in
    "$WANT") say "the app on $SERVER reaches the AI gateway $1, the $KIND one." ;;
    ai-gateway | ai-gateway-dev) fail "the app on $SERVER reaches the AI gateway $1, not its own, $WANT:" \
      "deploy/golive.sh sets the address and the token it reaches it with (README, Deploy)" ;;
    *) fail "the AI gateway at the address of $SERVER gives its token no name of an AI gateway of this project: it" \
      "refused the token, or for 4 minutes did not answer or ran code older than GET /name. deploy/golive.sh sets" \
      "the address and the token (README, Deploy)" ;;
  esac
}
COMMIT=$(git rev-parse HEAD)
MAIN=$(git ls-remote origin refs/heads/main) || fail "GitHub did not say which commit main is at"
MAIN=${MAIN%%$'\t'*}
if [ "$MAIN" != "$COMMIT" ]; then
  say "main is at $MAIN now, after $COMMIT; its own run puts it on $SERVER, so this one changes nothing."
  exit 0
fi

quiet gcloud auth login --cred-file="$CREDENTIALS" --quiet ||
  fail "gcloud did not take the deploy account's credentials"
SSH=(--zone="$ZONE" --tunnel-through-iap --ssh-key-expire-after=1h --project="$PROJECT" --quiet)
quiet gcloud compute scp deploy/machine.sh "$NAME:estim-machine.sh" "${SSH[@]}" ||
  fail "the deploy account did not reach $SERVER through IAP to copy deploy/machine.sh there"
said=$(gcloud compute ssh "$NAME" "${SSH[@]}" --command="sudo systemd-cat -t estim-deploy bash estim-machine.sh \
$COMMIT; code=\$?; sudo cat /run/estim-rebuilt 2>/dev/null; echo \$code \$(sudo cat /run/estim-gateway 2>/dev/null)" \
  2>/dev/null) ||
  fail "the deploy account lost its connection to $SERVER, or never had it; whether deploy/machine.sh ran is in" \
    "the machine's journal: sudo journalctl -t estim-deploy"
counts=${said%$'\n'*}
read -r code gateway _ <<< "${said##*$'\n'}"
case $code in
  0) say "$COMMIT runs on $SERVER."
    results "${counts##*$'\n'}"
    reaches "$gateway"
    [ -z "${GITHUB_OUTPUT:-}" ] || echo "commit=$COMMIT" >> "$GITHUB_OUTPUT" ;;
  75) fail "a reading runs on $SERVER, so this deploy changed nothing and it runs as it did. Run this workflow again" \
    "for main once the reading has ended: Actions, deploy, Run workflow." ;;
  *) [[ $code =~ ^[0-9]+$ ]] || code=unknown
    fail "deploy/machine.sh failed on $SERVER (exit $code); what it did is in the machine's journal: sudo" \
      "journalctl -t estim-deploy" ;;
esac
