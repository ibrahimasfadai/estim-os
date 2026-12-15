#!/usr/bin/env bash
# The rehearsal of a deploy on the check's runner (.github/workflows/rehearse.yml), as root under sudo, after
# deploy/machine.sh --rehearse. It starts the stand-ins of the AI gateway and Google's log-in on the ports machine.sh
# wrote in $DATA/.env. Through https://localhost it proves what README's Deploy says of the server, then deploys again,
# while a reading starts and while one runs, which must change nothing, a commit whose server exits at start, which
# must fail, and once more; the last three as a merge to main does, with deploy/ship.sh. Each proof prints a line; the
# first that fails ends it.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
CODE=/opt/estim DATA=/srv/estim URL=https://localhost
CA=/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt
TENDER="$CODE/app/e2e-live/tender/Brf Lönnen/Beskrivning.pdf"
STANDIN=http://127.0.0.1:8796 GOOGLE=http://127.0.0.1:8795
EMAIL=rehearsal@example.com PASSWORD=rehearsal-password
JAR=$(mktemp -d)
trap 'pkill -f tests/standin || true; rm -rf "$JAR" "${SHIP:-}"' EXIT

ok() { echo "ok: $*"; }
fail() { echo "FAILED: $*" >&2; exit 1; }
web() { curl -4 -sS --cacert "$CA" "$@"; }
post() { local path=$1; shift; web -H "Origin: $URL" "$@" "$URL$path"; }
json() { python3 -c "import json, sys; d = json.load(sys.stdin); print($1)"; }
as_estim() { runuser -u estim -- "$@"; }
log_in() {  # into the cookie jar $JAR/session; prints the status
  post /api/login -c "$JAR/session" -D "$JAR/head" -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' \
    -d "{\"email\": \"$EMAIL\", \"password\": \"$PASSWORD\"}"
}
upload() {  # the invented tender's description as the new project $1; prints its run id
  post "/api/projects/$1?name=Rehearsal" -b "$JAR/session" -F "f=@$TENDER;filename=Beskrivning.pdf" | json 'd["run_id"]'
}
state() {  # how the run $2 of the project $1 is: running, or the outcome its last end gave
  web -b "$JAR/session" "$URL/api/projects/$1/runs/$2" |
    json '"running" if d["running"] else [e.get("outcome") for e in d["events"] if e["event"] == "end"][-1]'
}
ended() {  # waits until no process reads the run $2 of the project $1, 5 minutes at most; prints how it ended
  for _ in $(seq 300); do
    s=$(state "$1" "$2")
    [ "$s" = running ] || { echo "$s"; return; }
    sleep 1
  done
  echo running
}
backups() { find "$DATA/backups" -name 'estim-*.db' | wc -l; }
ready() {  # waits until the app answers through Caddy, a minute at most
  for _ in $(seq 60); do [ -f "$CA" ] && web -f -o /dev/null "$URL/" 2>/dev/null && return; sleep 1; done
  fail "$URL/ does not answer"
}
# deploy/ship.sh as .github/workflows/deploy.yml runs it, as the runner's own user, from a clone whose main is this
# commit. Its gcloud reaches this machine as that user, who may sudo, as the real one reaches the server as the deploy
# account; ship.sh gives machine.sh only the commit, and machine.sh finds the rest where the rehearsal left it.
RUNNER=${SUDO_USER:?run it with sudo}
SHIP=$(runuser -u "$RUNNER" -- mktemp -d)
cat > "$SHIP/gcloud" <<'GCLOUD'
#!/bin/bash
words=()
for a in "$@"; do case $a in --command=*) command=${a#--command=} ;; --*) ;; *) words+=("$a") ;; esac; done
case "${words[0]} ${words[1]}" in
  "auth login") ;;
  "compute scp") cp "${words[2]}" "$HOME/${words[3]#estim:}" ;;
  "compute ssh") cd && bash -c "$command" ;;
  *) exit 1 ;;
esac
GCLOUD
chmod 755 "$SHIP/gcloud"
runuser -u "$RUNNER" -- git init --quiet --bare --initial-branch=main "$SHIP/origin.git"
runuser -u "$RUNNER" -- git -C "$SHIP/origin.git" config receive.shallowUpdate true    # the checkout is shallow
runuser -u "$RUNNER" -- git -C "$HERE/.." push --quiet "$SHIP/origin.git" HEAD:refs/heads/main
runuser -u "$RUNNER" -- git clone --quiet "$SHIP/origin.git" "$SHIP/estim-os"
ship() {
  runuser -u "$RUNNER" -- env HOME="$(getent passwd "$RUNNER" | cut -d: -f6)" PATH="$SHIP:$PATH" \
    CREDENTIALS="$SHIP/none.json" PROJECT=rehearsal ZONE=rehearsal "$SHIP/estim-os/deploy/ship.sh"
}
main_at() {  # main of that origin, and the clone ship.sh runs from, at the commit $1, as its merge leaves them
  runuser -u "$RUNNER" -- git -C "$HERE/.." push --quiet --force "$SHIP/origin.git" "$1:refs/heads/main"
  runuser -u "$RUNNER" -- git -C "$SHIP/estim-os" fetch --quiet origin
  runuser -u "$RUNNER" -- git -C "$SHIP/estim-os" checkout --quiet --force --detach "$1"
}

(cd / && runuser -u nobody -- "$CODE/.venv/bin/python" -I "$CODE/tests/standin.py" "${STANDIN##*:}" &)
(cd / && runuser -u nobody -- "$CODE/.venv/bin/python" -I "$CODE/tests/standin_identity.py" "${GOOGLE##*:}" &)
for at in "$STANDIN/" "$GOOGLE/standin"; do
  for _ in $(seq 30); do curl -sS -o /dev/null "$at" 2>/dev/null && break; sleep 1; done
done
ready

head=$(web -D - -o /dev/null "$URL/")
grep -qi '^strict-transport-security: max-age=31536000' <<< "$head" || fail "$URL/ says no Strict-Transport-Security"
ok "the app answers at $URL with Strict-Transport-Security, on Caddy's own certificate"
[ "$(curl -4 -sS -o /dev/null -w '%{http_code} %{redirect_url}' http://localhost/)" = "308 $URL/" ] ||
  fail "http://localhost/ does not send the browser to $URL/"
ok "http://localhost/ sends the browser to $URL/"
! curl -4 -sS --max-time 3 -o /dev/null http://127.0.0.1:2019/config/ 2>/dev/null || fail "Caddy's admin endpoint answers"
ok "Caddy has no admin endpoint"

curl -fsS -o /dev/null -d "{\"add\": {\"email\": \"$EMAIL\", \"password\": \"$PASSWORD\"}}" "$GOOGLE/standin"
[ "$(log_in)" = 200 ] || fail "the log-in was refused"
grep -qi '^set-cookie: __Host-estim_session=' "$JAR/head" || fail "the log-in set no __Host- cookie"
[ "$(web -b "$JAR/session" "$URL/api/me" | json 'd["email"]')" = "$EMAIL" ] || fail "/api/me does not know the session"
[ "$(web -b "$JAR/session" "$URL/api/projects" | json 'len(d)')" -ge 5 ] || fail "the invented runs are not listed"
ok "a person added in Google's console logs in with the __Host- cookie, and the invented runs are listed"

run=$(upload rehearsal-1)
[ "$(ended rehearsal-1 "$run")" = done ] || fail "the reading of an upload did not end done: $(state rehearsal-1 "$run")"
ok "an upload is read to its end by the service user, on the code it cannot write, asking the stand-in AI gateway"

[ "$(ss -Hltn 'sport = :8787' | awk '{print $4}' | sort -u)" = 127.0.0.1:8787 ] || fail "8787 listens beyond 127.0.0.1"
! curl -sS --max-time 3 -o /dev/null "http://$(hostname -I | awk '{print $1}'):8787/" 2>/dev/null ||
  fail "8787 answers on the machine's own address"
ok "port 8787 listens on 127.0.0.1 only"
writable=$(as_estim find "$CODE" -writable -print -quit)
[ -z "$writable" ] || fail "estim can write $writable: $(stat -c '%U:%G %A' "$writable"), $(ls -ld "$(dirname "$writable")")"
ok "the service user cannot write the code"
[ "$(stat -c '%U %a' "$DATA")" = "estim 700" ] || fail "$DATA is $(stat -c '%U %a' "$DATA")"
! runuser -u nobody -- ls "$DATA" >/dev/null 2>&1 || fail "another user lists $DATA"
ok "only the service user reaches $DATA"

pid=$(systemctl show -p MainPID --value estim)
inside() { nsenter --target "$pid" --mount --setuid "$(id -u estim)" --setgid "$(id -g estim)" -- "$@"; }    # its view
inside sh -c ": > $DATA/tmp/sandbox && rm $DATA/tmp/sandbox" || fail "the server cannot write its own data"
for d in /tmp /var/tmp /run/lock; do
  as_estim sh -c ": > $d/estim-sandbox && rm $d/estim-sandbox" || fail "estim cannot write $d even outside the server"
  ! inside sh -c ": > $d/estim-sandbox" 2>/dev/null || fail "the server can write $d, outside its data"
done
! inside ls /home >/dev/null 2>&1 || fail "the server sees /home"
grep -q '^NoNewPrivs:[[:space:]]*1$' "/proc/$pid/status" || fail "the server may gain privileges"
ok "the server writes only its data, not /tmp, /var/tmp or /run/lock as estim can outside it; it sees no home and \
gains no privileges"

settings=$(apt-config dump)
for want in 'APT::Periodic::Update-Package-Lists "1";' 'APT::Periodic::Unattended-Upgrade "1";' \
  'Unattended-Upgrade::Origins-Pattern:: "origin=cloudsmith/caddy/stable";' 'DPkg::Options:: "--force-confold";'; do
  grep -qixF "$want" <<< "$settings" || fail "apt's settings lack $want"
done
said=$(unattended-upgrade --dry-run --debug 2>&1) || true
origins=$(grep -m1 'Allowed origins are:' <<< "$said") ||
  fail "unattended-upgrade names no origins: $(tail -3 <<< "$said")"
codename=$(. /etc/os-release && echo "$VERSION_CODENAME")
[[ $origins == *"$codename-security"* && $origins == *origin=cloudsmith/caddy/stable* ]] ||
  fail "unattended-upgrade does not take Ubuntu's security updates and Caddy's: $origins"
[ "$(systemctl is-enabled apt-daily.timer apt-daily-upgrade.timer | sort -u)" = enabled ] ||
  fail "apt's daily timers are not enabled"
ok "security updates are on: apt's daily timers are enabled, and unattended-upgrade takes Ubuntu's and Caddy's"

pid=$(systemctl show -p MainPID --value estim)
kill -KILL "$pid"
sleep 3
ready
[ "$(systemctl show -p MainPID --value estim)" != "$pid" ] || fail "the server was not started again after it died"
[ "$(systemctl is-enabled estim)" = enabled ] || fail "the server does not start at boot"
ok "the server starts again when it dies, and at boot"

[ "$(systemctl is-enabled estim-backup.timer) $(systemctl is-active estim-backup.timer)" = "enabled active" ] ||
  fail "the backup timer is not enabled and running"
web -f -o /dev/null -b "$JAR/session" "$URL/api/projects/brf-lonnen" || fail "the invented project does not open"
before=$(backups)
systemctl start estim-backup.service
[ "$(backups)" = $((before + 1)) ] || fail "a run of the backup left no backup"
newest=$(ls -t "$DATA"/backups/estim-*.db | head -1)
copy=$DATA/rehearsal-copy
as_estim mkdir -p "$copy"
as_estim cp "$DATA/state/estim.db" "$copy/"
estim restore "$newest" --state "$copy" >/dev/null
[ "$(as_estim "$CODE/.venv/bin/python" -I -c 'import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
print(db.execute("SELECT count(*) FROM pins WHERE slug = ?", sys.argv[2:]).fetchone()[0],
      db.execute("SELECT count(*) FROM logins").fetchone()[0])' "$copy/estim.db" brf-lonnen)" = "1 0" ] ||
  fail "the backup restored onto a copy lacks the opened project's pin, or keeps a session"
rm -rf "$copy"
ok "the backup timer is enabled, one run of it leaves a backup, and that backup restores onto a copy, without sessions"

as_estim sleep 600 &    # a reading the server has just started, which holds no lock yet
starting=$!
if "$HERE/machine.sh" --rehearse > "$JAR/deploy" 2>&1; then fail "a deploy went on while a reading started"; fi
grep -q 'a reading runs' "$JAR/deploy" || { cat "$JAR/deploy"; fail "the deploy failed for another reason"; }
pkill -u estim -x sleep
wait "$starting" || true
ready
ok "a deploy while a reading starts, before it holds its lock, changes nothing, and the server goes on"

curl -sS -o /dev/null -d '{"hold": ["frame"]}' "$STANDIN/standin"
run=$(upload rehearsal-2)
if ship > "$JAR/deploy" 2>&1; then fail "a deploy from GitHub went on while a reading ran"; fi
grep -q '^ship.sh: a reading runs on the server, so this deploy changed nothing' "$JAR/deploy" ||
  { cat "$JAR/deploy"; journalctl -t estim-deploy --no-pager -n 30; fail "the deploy failed for another reason"; }
ready
[ "$(state rehearsal-2 "$run")" = running ] || fail "the reading did not outlive the server's stop and start"
[ "$(web -b "$JAR/session" "$URL/api/me" | json 'd["email"]')" = "$EMAIL" ] || fail "the server is not back"
ok "a deploy from GitHub while a reading runs changes nothing, the reading and the server go on, and it says why"
curl -sS -o /dev/null -d '{"go": true}' "$STANDIN/standin"
curl -sS -o /dev/null -d '{}' "$STANDIN/standin"
[ "$(ended rehearsal-2 "$run")" = done ] || fail "the held reading did not end done"

# A commit whose server exits at start, on a branch of this checkout, which machine.sh fetches from. A deploy of one
# said "runs on the server" and left 502 on 14 Dec 2026 (#81, finding 2). Only the server exits: the next deploy backs
# up with serve.py backup before the code moves, and a serve.py that fails at import fails that too, so every deploy.
commit=$(git -C "$HERE/.." -c safe.directory='*' rev-parse HEAD)
fails=$(runuser -u "$RUNNER" -- env GIT_INDEX_FILE="$SHIP/index" bash -c 'set -e; cd "$1"; git read-tree HEAD
  blob=$({ printf "%s\n" "import sys" \
    "if \"--public\" in sys.argv: raise SystemExit(\"rehearsal: a server that does not start\")"; cat api/serve.py; } |
    git hash-object -w --stdin)
  git update-index --cacheinfo "100644,$blob,api/serve.py"
  fails=$(git -c user.name=rehearsal -c user.email=rehearsal@example.invalid commit-tree "$(git write-tree)" -p HEAD \
    -m "rehearsal: a server that does not start")
  git update-ref refs/heads/rehearsal-fails "$fails"
  echo "$fails"' _ "$HERE/..")
main_at "$fails"
since=$(date '+%Y-%m-%d %H:%M:%S')
if ship > "$JAR/deploy" 2>&1; then fail "a deploy of a commit whose server exits at start went on"; fi
grep -q '^ship.sh: deploy/machine.sh failed on the machine (exit 1)' "$JAR/deploy" ||
  { cat "$JAR/deploy"; journalctl -t estim-deploy --no-pager -n 30; fail "the deploy failed for another reason"; }
journalctl --sync
journalctl -t estim-deploy --since "$since" --no-pager --output=cat > "$JAR/journal"
grep -q '^machine.sh: the server does not answer on 127.0.0.1:8787 30 s after its start' "$JAR/journal" ||
  { tail -5 "$JAR/journal"; fail "the machine's journal does not say that the server did not answer"; }
! grep -q '^Done:' "$JAR/journal" || fail "the machine's journal ends the deploy of a server that does not start"
status=$(web -o /dev/null -w '%{http_code}' "$URL/")
[ "$status" = 502 ] || fail "after the deploy of a server that does not start, $URL/ answers $status, not 502"
ok "a deploy of a commit whose server exits at start is red, and leaves the server down until the next deploy"
main_at "$commit"
before=$(backups)
# apt's lists lock for 15 s and dpkg's for 40 s, as the machine's own apt runs hold them at first boot and each day
/usr/bin/python3 -I -c 'import fcntl, sys, time
lists, dpkg = open(sys.argv[1], "a"), open(sys.argv[2], "a")
fcntl.lockf(lists, fcntl.LOCK_EX); fcntl.lockf(dpkg, fcntl.LOCK_EX)
time.sleep(15); lists.close(); time.sleep(25)' /var/lib/apt/lists/lock /var/lib/dpkg/lock-frontend &
apt_busy=$!
sleep 1
since=$(date '+%Y-%m-%d %H:%M:%S')
ship > "$JAR/deploy" 2>&1 ||
  { cat "$JAR/deploy"; journalctl -t estim-deploy --no-pager -n 50; fail "the deploy after the reading failed"; }
wait "$apt_busy"
journalctl --sync
journalctl -t estim-deploy --since "$since" --no-pager --output=cat > "$JAR/journal"
grep -q 'Could not get lock /var/lib/apt/lists/lock' "$JAR/journal" || fail "the deploy did not meet apt's lock"
[ "$(backups)" -gt "$before" ] || fail "the deploy made no backup first"
ready
[ "$(web -b "$JAR/session" "$URL/api/me" | json 'd["email"]')" = "$EMAIL" ] || fail "the session ended with the deploy"
ok "a deploy from GitHub of a commit that starts waits for apt's locks, backs up first, and the sessions stay"
grep -qx "Done: https://localhost serves $commit." "$JAR/journal" ||
  fail "the machine's journal does not end the deploy"
[ "$(cat "$JAR/deploy")" = "ship.sh: $commit runs on the server." ] ||
  fail "the deploy from GitHub said more than its own line: $(cat "$JAR/deploy")"
settings=$(stat -c '%U %a' /etc/estim/deploy)
[ "$settings" = "root 600" ] || fail "/etc/estim/deploy, which root runs as shell, is $settings"
ok "it found the host and the rest where the setup left them, for root alone, and the machine spoke only to its journal"

for i in $(seq 20); do
  status=$(post /api/login -o /dev/null -w '%{http_code}' -H "X-Forwarded-For: 203.0.113.$i" \
    -H 'Content-Type: application/json' -d "{\"email\": \"guess$i@example.com\", \"password\": \"wrong-password\"}")
  [ "$status" = 401 ] || fail "wrong password $i, for an email Google's console does not hold, gave $status"
done
status=$(post /api/login -o /dev/null -w '%{http_code}' -H "X-Forwarded-For: 203.0.113.21" \
  -H 'Content-Type: application/json' -d '{"email": "guess21@example.com", "password": "wrong-password"}')
[ "$status" = 429 ] || fail "the 21st wrong password, each from another X-Forwarded-For, gave $status, not 429"
ok "Caddy writes the connection's address last in X-Forwarded-For: a forged one does not escape the guess limit"

curl -fsS -o /dev/null -d "{\"block\": \"$EMAIL\"}" "$GOOGLE/standin"
me() { web -o /dev/null -w '%{http_code}' -b "$JAR/session" "$URL/api/me"; }
for _ in $(seq 75); do [ "$(me)" = 401 ] && break; sleep 1; done
[ "$(me)" = 401 ] || fail "a person blocked in Google's console still has a session after 75 s"
ok "a person blocked in Google's console is out within 75 s, as the server asks Google once a minute"
! journalctl -u estim --no-pager | grep -qF -e "$PASSWORD" -e standin-key -e standin-access-token ||
  fail "the server's log holds the password, the API key or the machine's token"
ok "the server's log holds no password, API key or token"
