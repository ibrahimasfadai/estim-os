#!/usr/bin/env bash
# Puts the version that ran before the last deploy back on the machine as the deploy account (README, Deploy): it runs
# sudo estim-rollback there, which deploy/machine.sh left, as deploy/ship.sh runs machine.sh. Run again, it goes
# forward. .github/workflows/rollback.yml runs it with the account's credentials file in $CREDENTIALS, and the project
# and the machine's zone in $PROJECT and $ZONE.
#
# Its log is public. gcloud names the project, the zone, the machine and the account, so nothing it says is shown, and
# estim-rollback writes into the machine's journal (sudo journalctl -t estim-deploy), not here. Each outcome is one
# line of this script's that names the versions by their commits, and any but a rollback whose server answers exits
# non-zero. A rollback whose server answers says a second line: how many stored results the version that now runs
# built again (deploy/rebuild.py), counts alone.
set -euo pipefail
say() { echo "rollback.sh: $*"; }
fail() { echo "rollback.sh: $*" >&2; exit 1; }
quiet() { "$@" >/dev/null 2>&1; }
# The line of counts deploy/rebuild.py said last on the machine, shown only when it is counts and these words: no name
# of a project, run or file the machine knows reaches this log.
COUNTS='^[0-9]+ rebuilt, [0-9]+ the same, [0-9]+ cannot be built, [0-9]+ kept for a stored change, '
COUNTS+='[0-9]+ being read, [0-9]+ failed$'
results() {
  if [[ $1 =~ $COUNTS ]]; then say "stored results: $1, planted"; else
    say "stored results: not rebuilt, or the rebuild said no counts; the machine's journal says why:" \
      "sudo journalctl -u estim-rebuild"
  fi
}
commit() { [[ ${1##*/} =~ ^[0-9a-f]{40}$ ]] && echo "${1##*/}" || echo unknown; }    # of a folder in releases

quiet gcloud auth login --cred-file="$CREDENTIALS" --quiet ||
  fail "gcloud did not take the deploy account's credentials"
SSH=(--zone="$ZONE" --tunnel-through-iap --ssh-key-expire-after=1h --project="$PROJECT" --quiet)
links='$(readlink /opt/estim/current) $(readlink /opt/estim/previous)'
said=$(gcloud compute ssh estim "${SSH[@]}" \
  --command="sudo systemd-cat -t estim-deploy estim-rollback; code=\$?; sudo cat /run/estim-rebuilt 2>/dev/null; \
echo \$code $links" 2>/dev/null) ||
  fail "the deploy account lost its connection to the machine, or never had it; whether estim-rollback ran is in" \
    "the machine's journal: sudo journalctl -t estim-deploy"
read -r code now before <<< "${said##*$'\n'}"
counts=${said%$'\n'*}
now=$(commit "${now:-}") before=$(commit "${before:-}")
case $code in
  0) say "$now runs on the server, and $before is the version before."
    results "${counts##*$'\n'}" ;;
  3) fail "the server has no version before $now, so this rollback changed nothing." ;;
  4) fail "$now does not answer on the server 30 s after its start. Run this workflow again to go forward to" \
    "$before: Actions, rollback, Run workflow." ;;
  *) [[ $code =~ ^[0-9]+$ ]] || code=unknown
    fail "estim-rollback failed on the machine (exit $code); what it did is in the machine's journal: sudo" \
      "journalctl -t estim-deploy" ;;
esac
