# known WORDS... runs the words, a grant in Google that names an account or a role made moments before, and runs them
# again while Google says what they name does not exist. deploy/golive.sh and ai_gateway/golive.sh read it for each of
# their grants. Google refused estim-dev-server's first grant so on 16 Dec 2026, the moment after it made the account,
# and says "you might need to wait for 60 seconds or more before you use the service account ... read operations are
# eventually consistent" and to "retry the request" (https://cloud.google.com/iam/docs/service-accounts-create).
# It asks again every KNOWN_EVERY s until it has waited KNOWN_WAIT s, then fails with a plain line; any other failure
# fails at once, with what gcloud said.
KNOWN_WAIT=300 KNOWN_EVERY=5
known() {
  local said waited=0
  until said=$("$@" 2>&1 >/dev/null); do
    if [[ $said != *"does not exist"* ]]; then echo "$said" >&2; return 1; fi
    if [ "$waited" -ge "$KNOWN_WAIT" ]; then
      echo "$said" >&2
      echo "${0##*/}: Google still says so after $KNOWN_WAIT s, so the run stopped; what it made stays: run it again" \
        "later" >&2
      return 1
    fi
    [ "$waited" -gt 0 ] ||
      echo "    Google does not see yet what was just made: asking again every $KNOWN_EVERY s for $KNOWN_WAIT s at most."
    sleep "$KNOWN_EVERY"
    waited=$((waited + KNOWN_EVERY))
  done
  [ -z "$said" ] || echo "$said" >&2
}
