#!/usr/bin/env bash
# Runs deploy/golive.sh from GitHub as the account estim-golive (README, Deploy), as .github/workflows/golive.yml does
# once the owner has approved its run: in a checkout of main's newest commit, with the account's credentials file in
# $CREDENTIALS, the run's token for GitHub's API in $GH_TOKEN, the project in $DEPLOY_PROJECT, the host in $PROBE_HOST
# and whom the outside check mails in $ALERT_EMAIL.
#
# Its log is public. golive.sh names the project, the zone, the address, the accounts and the email, so nothing it says
# is shown here: all of it goes to the project's own Cloud Logging, the log golive, which those who may see the project
# read. Each outcome is one line of this script's, and any but a run of golive.sh to its end exits non-zero.
set -euo pipefail
cd "$(dirname "$0")/.."
say() { echo "golive-run.sh: $*"; }
fail() { echo "golive-run.sh: $*" >&2; exit 1; }
quiet() { "$@" >/dev/null 2>&1; }
# Without ALERT_EMAIL golive.sh would mail the account it runs as, which no one reads.
for name in DEPLOY_PROJECT PROBE_HOST ALERT_EMAIL; do
  [ -n "${!name:-}" ] || fail "the Actions secret $name is empty or not set, so nothing ran"
done
COMMIT=$(git rev-parse HEAD)
MAIN=$(git ls-remote origin refs/heads/main) || fail "GitHub did not say which commit main is at, so nothing ran"
MAIN=${MAIN%%$'\t'*}
# A run approved late is of an older commit, and golive.sh puts its commit on the development server.
[ "$MAIN" = "$COMMIT" ] ||
  fail "main is at $MAIN now, after $COMMIT, so nothing ran. Start this workflow again: Actions, golive, Run workflow."
quiet gcloud auth login --cred-file="${CREDENTIALS:-}" --quiet ||
  fail "gcloud did not take the account's credentials, so nothing ran"
# The login asks Google nothing; the first call that needs the account would, and a refusal there reads as
# golive.sh's own failure and keeps Cloud Logging from it. So the account's token is asked for once, and kept nowhere.
quiet gcloud auth print-access-token ||
  fail "Google gave this run no token for estim-golive, so nothing ran. Look at the condition of the provider golive and" \
    "its grant to the job's subject (README, Deploy), and at the environment's secrets GOLIVE_PROVIDER and GOLIVE_ACCOUNT."

said=$(mktemp)
trap 'rm -f "$said"' EXIT
code=0
GOOGLE_CLOUD_PROJECT=$DEPLOY_PROJECT deploy/golive.sh "$PROBE_HOST" >"$said" 2>&1 </dev/null || code=$?
step=$(sed -nE 's#^([0-9]+)/([0-9]+) .*#in step \1 of \2#p' "$said" | tail -n 1)
severity=NOTICE
[ "$code" = 0 ] || severity=ERROR
kept=1
quiet gcloud logging write golive "Run ${GITHUB_RUN_ID:-} of $COMMIT, exit $code:
$(cat "$said")" --severity="$severity" --project="$DEPLOY_PROJECT" --quiet || kept=
case $code in
  0) line="golive.sh ran to its end: Google holds what it makes, and $COMMIT runs on the development server, and on"
    line+=" the live server if it ran no version before." ;;
  75) line="a reading runs on the development server, so golive.sh's last step changed nothing there and it runs as"
    line+=" it did; its steps in Google are done. Run this workflow again once the reading has ended." ;;
  *) line="golive.sh stopped ${step:-before its first step} (exit $code). The steps before it are done and stay, and a"
    line+=" run again changes nothing that is right." ;;
esac
if [ -n "$kept" ]; then
  line+=" What it said is in Cloud Logging of the project, the log golive."
else
  line+=" Cloud Logging did not take what it said, so that is lost; run it again to see it."
fi
if [ "$code" = 0 ] && [ -n "$kept" ]; then say "$line"; else fail "$line"; fi
