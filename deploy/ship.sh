#!/usr/bin/env bash
# Puts a commit on one of the two servers as the deploy account (README, Deploy): the commit's own deploy/machine.sh
# <commit> on that server's machine, which takes the host, the repository, the bucket and the AI gateway's address from
# what deploy/golive.sh left on it. Its first word names the server, and any other word is red and reaches no machine:
#
#   deploy/ship.sh estim-dev
#       main's newest commit, the one checked out, on the development server, the machine estim-dev, which
#       .github/workflows/deploy.yml runs on each merge; a run for a commit main has moved past changes nothing
#   deploy/ship.sh estim <commit>
#       the commit, by its 40 characters, on the live server, the machine estim, which .github/workflows/release.yml
#       runs in a checkout of main; the commit may be older than main's newest. It first asks GitHub for the commit's
#       record that it ran on the development server, and without it is red and asks Google nothing.
#
# Each workflow gives it the account's credentials file in $CREDENTIALS, and the project and the machines' zone in
# $PROJECT and $ZONE; release.yml gives it the run's token in $GH_TOKEN.
#
# Its log is public. gcloud names the project, the zone, the machine and the account, so nothing it says is shown, and
# the machine writes what it does into its own journal (sudo journalctl -t estim-deploy), not here. Each outcome is one
# line of this script's, and any but a deploy that ended, or one that had nothing to do, exits non-zero. A deploy that
# ended says a second line: how many stored results the new version built again (deploy/rebuild.py), counts alone. Its
# last line names the commit, the server and the AI gateway the app on it reaches, as that AI gateway named itself to
# deploy/machine.sh, asked at the address and with the token of the server's own settings; it is red unless that is
# the server's own, and only then does it write commit=<commit> to $GITHUB_OUTPUT, where deploy.yml reads that it ran.
set -euo pipefail
cd "$(dirname "$0")/.."
say() { echo "ship.sh: $*"; }
fail() { echo "ship.sh: $*" >&2; exit 1; }
quiet() { "$@" >/dev/null 2>&1; }
# The server's own AI gateway, and the other one of this project (ai_gateway/README.md, Two AI gateways). Any other
# answer is not shown: the log is public.
reaches() {
  case $1 in
    "$OWN") say "the app of $COMMIT on $SERVER reaches the AI gateway $1, $KIND." ;;
    ai-gateway | ai-gateway-dev) fail "the app on $SERVER reaches the AI gateway $1, not its own, $OWN:" \
      "deploy/golive.sh sets the address and the token it reaches it with (README, Deploy)" ;;
    *) fail "the AI gateway at the address of $SERVER gives its token no name of an AI gateway of this project: it" \
      "refused the token, or for 4 minutes did not answer or ran code older than GET /name. deploy/golive.sh sets" \
      "the address and the token (README, Deploy)" ;;
  esac
}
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

USAGE="usage: deploy/ship.sh estim-dev, the development server, or deploy/ship.sh estim <commit>, the live server,"
USAGE+=" with the commit's 40 characters"
case ${1:-} in
  estim-dev)
    SERVER="the development server" OWN=ai-gateway-dev KIND="the development one" AGAIN="for main" FLOW=deploy
    COMMIT=$(git rev-parse HEAD)
    MAIN=$(git ls-remote origin refs/heads/main) || fail "GitHub did not say which commit main is at"
    MAIN=${MAIN%%$'\t'*}
    if [ "$MAIN" != "$COMMIT" ]; then
      say "main is at $MAIN now, after $COMMIT; its own run puts it on $SERVER, so this one changes nothing."
      exit 0
    fi ;;
  estim)
    [[ ${2:-} =~ ^[0-9a-f]{40}$ ]] || fail "$USAGE"
    SERVER="the live server" OWN=ai-gateway KIND="the production one" AGAIN="for $2" FLOW=release COMMIT=$2
    # The record is the status development that deploy.yml's step sets with its run's token once the commit ran on the
    # development server, so GitHub names github-actions[bot] its writer. Anyone who may write here can set a status of
    # that name with their own token, and GitHub then names them.
    statuses=$(gh api "repos/$GITHUB_REPOSITORY/commits/$COMMIT/statuses?per_page=100" 2>/dev/null) ||
      fail "GitHub did not give the statuses of $COMMIT, so this release changed nothing."
    jq -e 'any(.[]; .context == "development" and .state == "success" and .creator.login == "github-actions[bot]")' \
      <<< "$statuses" >/dev/null ||
      fail "$COMMIT has not run on the development server: GitHub holds no status development that deploy.yml set" \
        "on it, so this release changed nothing. A merge to main puts its commit there."
    quiet git fetch --depth=1 origin "$COMMIT" ||
      fail "GitHub did not give $COMMIT, so this release changed nothing." ;;
  *) fail "$USAGE" ;;
esac
NAME=$1
COPY=$(mktemp)
trap 'rm -f "$COPY"' EXIT
git show "$COMMIT:deploy/machine.sh" > "$COPY"    # the one that ran on the development server with it

quiet gcloud auth login --cred-file="$CREDENTIALS" --quiet ||
  fail "gcloud did not take the deploy account's credentials"
SSH=(--zone="$ZONE" --tunnel-through-iap --ssh-key-expire-after=1h --project="$PROJECT" --quiet)
quiet gcloud compute scp "$COPY" "$NAME:estim-machine.sh" "${SSH[@]}" ||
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
    "$AGAIN once the reading has ended: Actions, $FLOW, Run workflow." ;;
  *) [[ $code =~ ^[0-9]+$ ]] || code=unknown
    fail "deploy/machine.sh failed on $SERVER (exit $code); what it did is in the machine's journal: sudo" \
      "journalctl -t estim-deploy" ;;
esac
