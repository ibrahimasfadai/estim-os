#!/usr/bin/env bash
# Puts the development AI gateway's address and caller's token in $ESTIM_DATA/.env, default ~/estim-os-data/.env, where
# pipeline/read.py finds them (README, Commands). A developer's machine asks that AI gateway, ai-gateway-dev; only the
# app on the server asks the production one.
#
# Neither value is shown anywhere. The script makes a key pair for this run alone, in a folder only this user reads,
# deleted at the end, and starts .github/workflows/dev-gateway.yml on main with the public key. That run seals the
# Actions variable AI_GATEWAY_URL and secret AI_GATEWAY_TOKEN with it, and the private key opens what the run keeps.
# The two are written only when the AI gateway at that address answers that token's GET /name with ai-gateway-dev.
# Each AI gateway refuses the other's token, so neither the production one's address nor its token is ever written;
# else .env stays as it was. It needs gh signed in with the right to start a workflow of the repository, and openssl.
set -euo pipefail
cd "$(dirname "$0")/.."
DATA=${ESTIM_DATA:-$HOME/estim-os-data}
WANT=ai-gateway-dev
fail() { echo "dev-gateway.sh: $*" >&2; exit 1; }
umask 077
HERE=$(mktemp -d)
trap 'rm -rf "$HERE"' EXIT

{ openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$HERE/key.pem" &&
  openssl pkey -in "$HERE/key.pem" -pubout -out "$HERE/public.pem"; } 2>/dev/null || fail "openssl made no key pair"
started=$(gh workflow run dev-gateway.yml --ref main -f key="$(base64 < "$HERE/public.pem" | tr -d '\n')" 2>&1) ||
  fail "GitHub did not start .github/workflows/dev-gateway.yml: $started"
run=$(sed -n 's|.*/actions/runs/\([0-9][0-9]*\).*|\1|p' <<< "$started" | tail -1)
[ -n "$run" ] || fail "GitHub started .github/workflows/dev-gateway.yml, but gh did not say which run: update gh"
gh run watch "$run" --exit-status >/dev/null 2>&1 || fail "the run $run of dev-gateway.yml failed: gh run view $run"
gh run download "$run" --name sealed --dir "$HERE" >/dev/null 2>&1 || fail "the run $run kept no sealed file"
openssl pkeyutl -decrypt -inkey "$HERE/key.pem" -pkeyopt rsa_padding_mode:oaep -in "$HERE/sealed" -out "$HERE/env" \
  2>/dev/null || fail "the sealed file of the run $run does not open with this run's key"
URL=$(sed -n 's/^AI_GATEWAY_URL=//p' "$HERE/env")
sed -n 's/^AI_GATEWAY_TOKEN=/Authorization: Bearer /p' "$HERE/env" > "$HERE/header"
name=$(curl -sS --fail --max-time 30 -H @"$HERE/header" "$URL/name" 2>/dev/null) || name=
if [ "$name" != "$WANT" ]; then
  [[ $name =~ ^ai-gateway(-dev)?$ ]] || name="no name"
  fail "the AI gateway at GitHub's AI_GATEWAY_URL answers GitHub's AI_GATEWAY_TOKEN with $name, not $WANT, so" \
    "$DATA/.env stays as it was: ai_gateway/golive-dev.sh sets the two (ai_gateway/README.md, Two AI gateways)"
fi
mkdir -p "$DATA"
touch "$DATA/.env"
{ grep -v -E '^[[:space:]]*AI_GATEWAY_(URL|TOKEN)=' "$DATA/.env" || true
  grep -E '^AI_GATEWAY_(URL|TOKEN)=' "$HERE/env"; } > "$DATA/.env.new"
mv "$DATA/.env.new" "$DATA/.env"
echo "dev-gateway.sh: $DATA/.env asks the development AI gateway, $WANT, with its token, which was shown nowhere."
