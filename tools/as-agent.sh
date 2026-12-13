#!/usr/bin/env bash
# tools/as-agent.sh <command> [args...] runs the command as the GitHub App estim-os-agent: gh and git over https with
# a fresh installation token, and commits by the app's bot. See "Act as the agent" in README.md.
set +o xtrace -o nounset -o pipefail    # a trace would print the token

APP_ID=6198563
INSTALLATION=192469874
BOT="estim-os-agent[bot]"
BOT_EMAIL="368634022+estim-os-agent[bot]@users.noreply.github.com"
key=${ESTIM_AGENT_KEY:-$HOME/.config/estim-os-agent/private-key.pem}
api=${ESTIM_AGENT_API:-https://api.github.com}    # the tests stand in for GitHub on 127.0.0.1

stop() {
    echo "as-agent: $*" >&2
    exit 1
}

[ $# -gt 0 ] || stop "usage: tools/as-agent.sh <command> [args...]"
[ "$api" = https://api.github.com ] || [[ $api =~ ^http://127\.0\.0\.1:[0-9]+$ ]] ||
    stop "ESTIM_AGENT_API is $api; the sign-in goes only to https://api.github.com or a stand-in on 127.0.0.1"
[ -f "$key" ] && [ -r "$key" ] || stop "no key at $key: put the app's private key there, or set ESTIM_AGENT_KEY"
mode=$(stat -L -c %a "$key" 2>/dev/null || stat -L -f %Lp "$key" 2>/dev/null)
[[ $mode =~ ^[0-7]+$ ]] || stop "could not read the mode of $key, so it may be readable by others"
(((8#$mode & 8#177) == 0)) || stop "$key can be read by others (mode $mode): chmod 600 it"

b64url() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }
now=$(date +%s)
claims=$(printf '{"alg":"RS256","typ":"JWT"}' | b64url).$(
    printf '{"iat":%d,"exp":%d,"iss":"%s"}' $((now - 60)) $((now + 540)) "$APP_ID" | b64url)
signature=$(printf '%s' "$claims" | openssl dgst -sha256 -sign "$key" 2>/dev/null | b64url) && [ -n "$signature" ] ||
    stop "$key is not a private key"

reply=$(printf 'Authorization: Bearer %s\nAccept: application/vnd.github+json\nX-GitHub-Api-Version: 2022-11-28\n' \
    "$claims.$signature" | curl -q --silent --request POST --header @- --write-out '\n%{http_code}' \
    "$api/app/installations/$INSTALLATION/access_tokens") || stop "could not reach $api (curl exit $?)"
status=${reply##*$'\n'}
reply=${reply%$'\n'*}
token=$(printf '%s' "$reply" | jq -r '.token // empty' 2>/dev/null)
[ "$status" = 201 ] && [ -n "$token" ] ||
    stop "GitHub refused the sign-in (HTTP $status): $(printf '%s' "$reply" | jq -r '.message // empty' 2>/dev/null)"

export GH_TOKEN=$token
export GIT_AUTHOR_NAME=$BOT GIT_AUTHOR_EMAIL=$BOT_EMAIL GIT_COMMITTER_NAME=$BOT GIT_COMMITTER_EMAIL=$BOT_EMAIL
export GIT_ALLOW_PROTOCOL=https GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=
n=${GIT_CONFIG_COUNT:-0}
export "GIT_CONFIG_KEY_$n=credential.helper" "GIT_CONFIG_VALUE_$n="    # forgets every helper the machine has
export "GIT_CONFIG_KEY_$((n + 1))=credential.https://github.com.helper"
export "GIT_CONFIG_VALUE_$((n + 1))="'!f() { test "$1" = get || return 0; echo username=x-access-token; echo "password=$GH_TOKEN"; }; f'
export GIT_CONFIG_COUNT=$((n + 2))
exec "$@"
