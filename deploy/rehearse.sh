#!/usr/bin/env bash
# The rehearsal of a deploy on the check's runner (.github/workflows/rehearse.yml), as root under sudo, after main's
# deploy/machine.sh --rehearse set the machine up as the live server is. It deploys this commit over that, as the merge
# will, with a probe of the server each second, and starts the stand-ins of the AI gateway and Google's log-in on the
# ports machine.sh wrote in $DATA/.env. Through https://localhost it proves what README's Deploy says of the server,
# then deploys again: while a reading starts and while one runs, which must change nothing; a rollback from GitHub,
# under a reading; this commit back; a commit whose server exits at start, which must be red and leave the version
# before answering; a rollback with no version before, which must be red and change nothing, and one to a version
# whose server exits at start, which must be red until it is run again; one whose lock has a hash changed, which must
# be red before the server stops; a commit after this one whose check builds each result otherwise, which must build
# the stored results again, and a rollback from it, which must build them back as they were; a release of the commit
# whose server exits at start, which never ran on the development server, which must be red and reach no machine, and
# one of that next commit, which must put it on the live server, and a rollback after it, which must put back the
# version before. All but the first two as a merge to main does, with deploy/ship.sh to the development server, which
# must reach the development AI gateway, each release as .github/workflows/release.yml does, with deploy/ship.sh to
# the live server, which must reach the production one, and each rollback as .github/workflows/rollback.yml does, with
# deploy/rollback.sh on the live server: the machine plays both. Each proof prints a line; the first that fails ends it.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
CODE=/opt/estim DATA=/srv/estim URL=https://localhost
CA=/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt
TENDER="$CODE/current/app/e2e-live/tender/Brf Lönnen/Beskrivning.pdf"
STANDIN=http://127.0.0.1:8796 GOOGLE=http://127.0.0.1:8795
EMAIL=rehearsal@example.com PASSWORD=rehearsal-password
JAR=$(mktemp -d)
trap 'pkill -f tests/standin || true; kill "${WATCH:-}" 2>/dev/null || true; rm -rf "$JAR" "${SHIP:-}"' EXIT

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
# A probe of the server through Caddy each second, from watch until unanswered, which sets gap to how many seconds it
# went without the server's own answer to /api/projects, 401; Caddy answers 502 while the server does not.
watch() {
  while :; do
    sleep 1 &
    echo "$(date +%s.%N) $(curl -4 -s -o /dev/null -w '%{http_code}' --max-time 2 --cacert "$CA" "$URL/api/projects")"
    wait $!
  done > "$JAR/probe" &
  WATCH=$!
}
unanswered() {
  kill "$WATCH"
  wait "$WATCH" 2>/dev/null || true
  WATCH=
  gap=$(awk 'NR > 1 && code != 401 { gap += $1 - at } { at = $1; code = $2 } END { printf "%.0f", gap }' "$JAR/probe")
}
restart() {  # the probe saw no more than a restart; main's deploy that built after the stop was 11 to 18 s here
  [ "$gap" -le 5 ] || fail "$*: the server went $gap s without an answer, more than the 5 s of a restart"
}
links() { echo "$(readlink "$CODE/current") $(readlink "$CODE/previous" || true)"; }    # the version and the one before
mark() {  # the cursor of the deploys' last line in the journal so far
  journalctl --sync
  journalctl -t estim-deploy -n 1 --show-cursor --no-pager | sed -n 's/^-- cursor: //p'
}
# deploy/ship.sh as .github/workflows/deploy.yml and release.yml run it, and deploy/rollback.sh as rollback.yml does,
# as the runner's own user, from a clone whose main is this commit. Their gcloud reaches this machine as that user, who
# may sudo, as the real one reaches a server as the deploy account, and only by the name of the machine their workflow
# acts on; ship.sh gives machine.sh only the commit, and machine.sh finds the rest where the rehearsal left it. Their gh
# gives a commit's statuses as GitHub would: the status development deploy.yml sets once a merge's commit ran on the
# development server, which merge below sets as deploy.yml's step does, and none on any other commit.
RUNNER=${SUDO_USER:?run it with sudo}
SHIP=$(runuser -u "$RUNNER" -- mktemp -d)
runuser -u "$RUNNER" -- mkdir "$SHIP/statuses"
cat > "$SHIP/gh" <<'GH'
#!/bin/bash
[ "$1" = api ] && [[ $2 =~ ^repos/[^/]+/[^/]+/commits/([0-9a-f]{40})/statuses ]] || exit 1
cat "$STATUSES/${BASH_REMATCH[1]}" 2>/dev/null || echo '[]'
GH
chmod 755 "$SHIP/gh"
cat > "$SHIP/gcloud" <<'GCLOUD'
#!/bin/bash
words=()
for a in "$@"; do case $a in --command=*) command=${a#--command=} ;; --*) ;; *) words+=("$a") ;; esac; done
case "${words[0]} ${words[1]}" in
  "auth login") ;;
  "compute scp") [ "${words[3]%%:*}" = "$REACHES" ] && cp "${words[2]}" "$HOME/${words[3]#*:}" ;;
  "compute ssh") [ "${words[2]}" = "$REACHES" ] && cd && bash -c "$command" ;;
  *) exit 1 ;;
esac
GCLOUD
chmod 755 "$SHIP/gcloud"
runuser -u "$RUNNER" -- git init --quiet --bare --initial-branch=main "$SHIP/origin.git"
runuser -u "$RUNNER" -- git -C "$SHIP/origin.git" config receive.shallowUpdate true    # the checkout is shallow
runuser -u "$RUNNER" -- git -C "$HERE/.." push --quiet "$SHIP/origin.git" HEAD:refs/heads/main
runuser -u "$RUNNER" -- git clone --quiet "$SHIP/origin.git" "$SHIP/estim-os"
github() {  # the script $2 of deploy/ with the words after it, as its workflow runs it, on the machine $1
  runuser -u "$RUNNER" -- env HOME="$(getent passwd "$RUNNER" | cut -d: -f6)" PATH="$SHIP:$PATH" REACHES="$1" \
    CREDENTIALS="$SHIP/none.json" PROJECT=rehearsal ZONE=rehearsal GITHUB_REPOSITORY=rehearsal/estim-os \
    GITHUB_OUTPUT="$SHIP/output" STATUSES="$SHIP/statuses" "$SHIP/estim-os/deploy/$2" "${@:3}"
}
merge() {  # what deploy.yml runs on a merge to main, and the status its next step sets on the commit ship.sh names
  rm -f "$SHIP/output"
  github estim-dev ship.sh estim-dev || return
  ran=$(sed -n 's/^commit=//p' "$SHIP/output" 2>/dev/null)
  [ -z "$ran" ] || echo '[{"context": "development", "state": "success", "description": "Ran on the development' \
    'server", "creator": {"login": "github-actions[bot]", "type": "Bot"}}]' > "$SHIP/statuses/$ran"
}
release() { github estim ship.sh estim "$1"; }    # what release.yml runs for the commit $1
rollback() { github estim rollback.sh; }    # what rollback.yml runs
main_at() {  # main of that origin, and the clone ship.sh runs from, at the commit $1, as its merge leaves them
  runuser -u "$RUNNER" -- git -C "$HERE/.." push --quiet --force "$SHIP/origin.git" "$1:refs/heads/main"
  runuser -u "$RUNNER" -- git -C "$SHIP/estim-os" fetch --quiet origin
  runuser -u "$RUNNER" -- git -C "$SHIP/estim-os" checkout --quiet --force --detach "$1"
}
variant() {  # a commit after this one whose file $2 is what stdin gives, on the branch rehearsal-$1 of this checkout
  runuser -u "$RUNNER" -- env GIT_INDEX_FILE="$SHIP/index" bash -c 'set -e; cd "$1"; git read-tree HEAD
    git update-index --cacheinfo "100644,$(git hash-object -w --stdin),$3"
    commit=$(git -c user.name=rehearsal -c user.email=rehearsal@example.invalid commit-tree "$(git write-tree)" \
      -p HEAD -m "rehearsal: $2")
    git update-ref "refs/heads/rehearsal-$2" "$commit"
    echo "$commit"' _ "$HERE/.." "$1" "$2"
}
commit=$(git -C "$HERE/.." -c safe.directory='*' rev-parse HEAD)
RELEASE=$CODE/releases/$commit
invented=$(find "$DATA/runs" -mindepth 2 -maxdepth 2 -type d | wc -l)    # made with no records of their answers
counts() {
  echo "$1 rebuilt, $2 the same, $invented cannot be built, 0 kept for a stored change, 0 being read, 0 failed"
}

# The server as main's deploy/machine.sh set it up, and this commit deployed over it as the merge will deploy it.
ready
main=$(readlink "$CODE/current" || echo "$CODE")    # one checkout in $CODE itself before releases
watch
"$HERE/machine.sh" --rehearse > "$JAR/deploy" 2>&1 ||
  { cat "$JAR/deploy"; fail "the deploy of this commit over the server as main set it up failed"; }
unanswered
ready
[ "$(links)" = "$RELEASE $main" ] || fail "after the deploy over main's, current and previous are $(links)"
restart "the deploy over main's"
ok "this commit deployed over the server as main's deploy/machine.sh set it up answers, $gap s without an answer," \
  "and main's version is the one before"
grep -qx "$(counts 0 0)" "$JAR/deploy" || { cat "$JAR/deploy"; fail "the deploy did not say its rebuild's counts"; }
ok "it built none of the $invented invented runs again, as none holds the records of its answers, and said so"
installed=$("$RELEASE/.venv/bin/python" -I -m pip list --format=freeze --disable-pip-version-check |
  grep -v '^pip==' | tr 'A-Z_' 'a-z-' | sort)
locked=$(grep -oE '^[A-Za-z0-9_.-]+==[^ ]+' "$RELEASE/requirements.txt" | tr 'A-Z_' 'a-z-' | sort)
[ "$installed" = "$locked" ] || fail "the server's Python packages are not requirements.txt's: $installed"
[ ! -e "$RELEASE/app/node_modules" ] || fail "the app's packages are left in $RELEASE/app/node_modules"
ok "the server's Python packages are requirements.txt's and no other, and no package the app's build took is left"

(cd / && runuser -u nobody -- "$RELEASE/.venv/bin/python" -I "$RELEASE/tests/standin.py" "${STANDIN##*:}" &)
(cd / && runuser -u nobody -- "$RELEASE/.venv/bin/python" -I "$RELEASE/tests/standin_identity.py" "${GOOGLE##*:}" &)
for at in "$STANDIN/" "$GOOGLE/standin"; do
  for _ in $(seq 30); do curl -sS -o /dev/null "$at" 2>/dev/null && break; sleep 1; done
done
ready

head=$(web -D - -o /dev/null "$URL/")
grep -qi '^strict-transport-security: max-age=31536000' <<< "$head" || fail "$URL/ says no Strict-Transport-Security"
ok "the app answers at $URL with Strict-Transport-Security, on Caddy's own certificate"
grep -qi "^content-security-policy: script-src 'self'; frame-ancestors 'none'" <<< "$head" ||
  fail "$URL/ lets scripts of other sites run: $(grep -i '^content-security-policy:' <<< "$head")"
[ "$(grep -i '^server:' <<< "$head" | tr -d '\r' | tr 'A-Z' 'a-z')" = "server: estim" ] ||
  fail "$URL/ says $(grep -i '^server:' <<< "$head")"
ok "$URL/ runs no script but the app's own, and its Server names no version"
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

held() {  # a connection through Caddy that sends its headers and no body; prints the seconds until it is closed
  /usr/bin/python3 -I -c 'import socket, ssl, sys, time
s = ssl.create_default_context(cafile=sys.argv[1]).wrap_socket(
    socket.create_connection(("127.0.0.1", 443), timeout=90), server_hostname="localhost")
s.sendall(b"POST /api/login HTTP/1.1\r\nHost: localhost\r\nOrigin: https://localhost\r\n"
          b"Content-Type: application/json\r\nContent-Length: 1000\r\n\r\n")
t = time.time()
try:
    while s.recv(65536):
        pass
except OSError:
    pass
print(round(time.time() - t))' "$CA"
}
pid=$(systemctl show -p MainPID --value estim)
threads() { ls "/proc/$pid/task" | wc -l; }
before=$(threads)
held > "$JAR/held" &
sleep 5
during=$(threads)
wait $!
sleep 1
after=$(threads)
[ "$(cat "$JAR/held")" -le 75 ] && [ "$after" -le "$before" ] || fail "a connection that sent no body through Caddy" \
  "was open $(cat "$JAR/held") s, and the server's threads were $before, $during while it waited and $after after"
ok "a connection that sends its headers and no body through Caddy is closed after $(cat "$JAR/held") s, and the" \
  "server's threads were $before, $during while it waited and $after after"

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
[ "$(as_estim "$RELEASE/.venv/bin/python" -I -c 'import sqlite3, sys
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
[ "$(links)" = "$RELEASE $main" ] || fail "a deploy while a reading started moved current or previous: $(links)"
ok "a deploy while a reading starts, before it holds its lock, changes nothing, and the server goes on"

curl -sS -o /dev/null -d '{"hold": ["frame"]}' "$STANDIN/standin"
run=$(upload rehearsal-2)
if merge > "$JAR/deploy" 2>&1; then fail "a deploy from GitHub went on while a reading ran"; fi
grep -q '^ship.sh: a reading runs on the development server, so this deploy changed nothing' "$JAR/deploy" ||
  { cat "$JAR/deploy"; journalctl -t estim-deploy --no-pager -n 30; fail "the deploy failed for another reason"; }
ready
[ "$(state rehearsal-2 "$run")" = running ] || fail "the reading did not outlive the server's stop and start"
[ "$(web -b "$JAR/session" "$URL/api/me" | json 'd["email"]')" = "$EMAIL" ] || fail "the server is not back"
[ "$(links)" = "$RELEASE $main" ] || fail "a deploy while a reading ran moved current or previous: $(links)"
ok "a deploy from GitHub while a reading runs changes nothing, the reading and the server go on, and it says why"

reading=$(pgrep -u estim -f pipeline/run.py)
since=$(mark)
watch
rollback > "$JAR/back" 2>&1 ||
  { cat "$JAR/back"; journalctl -u estim --no-pager -n 30; fail "the rollback from GitHub failed"; }
unanswered
ready
[ "$(links)" = "$main $RELEASE" ] || fail "after the rollback from GitHub, current and previous are $(links)"
restart "the rollback from GitHub"
[ "$(state rehearsal-2 "$run")" = running ] || fail "the reading did not outlive the rollback"
[[ "$(tr '\0' ' ' < "/proc/$reading/cmdline")" == "$RELEASE/.venv/bin/python -I $RELEASE/pipeline/run.py "* ]] ||
  fail "the reading runs on other code than it started with: $(tr '\0' ' ' < "/proc/$reading/cmdline")"
ok "a rollback from GitHub puts main's version back, which answers, $gap s without an answer, while a reading goes" \
  "on on the code it started with"
# main's code builds the finished upload's result as this commit's did, or otherwise when this commit changes the build
back="rollback.sh: ${main##*/} runs on the server, and $commit is the version before.
rollback.sh: stored results:"
again=
for n in 0 1; do [ "$(cat "$JAR/back")" = "$back $(counts $n $((1 - n)))" ] && again=$n; done
[ "$again" ] || fail "the rollback from GitHub said other than its two lines: $(cat "$JAR/back")"
journalctl --sync
journalctl -t estim-deploy --after-cursor="$since" --no-pager --output=cat |
  grep -qx "estim-rollback: $main runs, and $RELEASE is the version before." ||
  fail "the machine's journal does not hold what estim-rollback said"
ok "it said which commit runs and which is the version before, and estim-rollback spoke only to the machine's journal"
curl -sS -o /dev/null -d '{"go": true}' "$STANDIN/standin"
curl -sS -o /dev/null -d '{}' "$STANDIN/standin"
[ "$(ended rehearsal-2 "$run")" = done ] || fail "the held reading did not end done"

main_at "$commit"
before=$(backups)
# apt's lists lock for 15 s and dpkg's for 40 s, as the machine's own apt runs hold them at first boot and each day
/usr/bin/python3 -I -c 'import fcntl, sys, time
lists, dpkg = open(sys.argv[1], "a"), open(sys.argv[2], "a")
fcntl.lockf(lists, fcntl.LOCK_EX); fcntl.lockf(dpkg, fcntl.LOCK_EX)
time.sleep(15); lists.close(); time.sleep(25)' /var/lib/apt/lists/lock /var/lib/dpkg/lock-frontend &
apt_busy=$!
sleep 1
since=$(mark)
watch
merge > "$JAR/deploy" 2>&1 ||
  { cat "$JAR/deploy"; journalctl -t estim-deploy --no-pager -n 50; fail "the deploy after the rollback failed"; }
unanswered
wait "$apt_busy"
journalctl --sync
journalctl -t estim-deploy --after-cursor="$since" --no-pager --output=cat > "$JAR/journal"
grep -q 'Could not get lock /var/lib/apt/lists/lock' "$JAR/journal" || fail "the deploy did not meet apt's lock"
[ "$(backups)" -gt "$before" ] || fail "the deploy made no backup first"
ready
[ "$(web -b "$JAR/session" "$URL/api/me" | json 'd["email"]')" = "$EMAIL" ] || fail "the session ended with the deploy"
[ "$(links)" = "$RELEASE $main" ] || fail "after this commit's deploy from GitHub, current and previous are $(links)"
restart "this commit's deploy from GitHub"
ok "a deploy from GitHub of this commit after the rollback waits for apt's locks, backs up first, $gap s without an" \
  "answer, and the sessions stay"
grep -qx "Done: https://localhost serves $commit." "$JAR/journal" ||
  fail "the machine's journal does not end the deploy"
[ "$(cat "$JAR/deploy")" = "ship.sh: $commit runs on the development server.
ship.sh: stored results: $(counts $again $((2 - again)))
ship.sh: the app of $commit on the development server reaches the AI gateway ai-gateway-dev, the development one." ] ||
  fail "the deploy from GitHub said more than its own lines: $(cat "$JAR/deploy")"
settings=$(stat -c '%U %a' /etc/estim/deploy)
[ "$settings" = "root 600" ] || fail "/etc/estim/deploy, which root runs as shell, is $settings"
ok "it found the host and the rest where the setup left them, for root alone, the machine spoke only to its journal," \
  "and it named the AI gateway the server reaches with its own settings, the stand-in of the development one"

# A commit whose server exits at start, on a branch of this checkout, which machine.sh fetches from. A deploy of one
# said "runs on the server" and left 502 on 14 Dec 2026 (#81, finding 2).
fails=$({ printf '%s\n' "import sys" \
  "if \"--public\" in sys.argv: raise SystemExit(\"rehearsal: a server that does not start\")"
  cat "$HERE/../api/serve.py"; } | variant fails api/serve.py)
main_at "$fails"
since=$(mark)
watch
if merge > "$JAR/deploy" 2>&1; then fail "a deploy of a commit whose server exits at start went on"; fi
unanswered
grep -q '^ship.sh: deploy/machine.sh failed on the development server (exit 1)' "$JAR/deploy" ||
  { cat "$JAR/deploy"; journalctl -t estim-deploy --no-pager -n 30; fail "the deploy failed for another reason"; }
journalctl --sync
journalctl -t estim-deploy --after-cursor="$since" --no-pager --output=cat > "$JAR/journal"
grep -qx "machine.sh: the server of $fails does not answer on 127.0.0.1:8787 30 s after its start, so $RELEASE runs \
again: sudo journalctl -u estim" "$JAR/journal" ||
  { tail -5 "$JAR/journal"; fail "the machine's journal does not say that the server did not answer and went back"; }
! grep -q '^Done:' "$JAR/journal" || fail "the machine's journal ends the deploy of a server that does not start"
ready
[ "$(web -b "$JAR/session" "$URL/api/me" | json 'd["email"]')" = "$EMAIL" ] || fail "the version before is not back"
[ "$(links)" = "$RELEASE $main" ] || fail "after the deploy that went back, current and previous are $(links)"
ok "a deploy of a commit whose server exits at start is red, and the version before answers again, $gap s without" \
  "an answer"

# No version before, as on a machine deploy/golive.sh has just made, or after its first deploy went back
pid=$(systemctl show -p MainPID --value estim)
rm "$CODE/previous"
watch
if rollback > "$JAR/back" 2>&1; then fail "a rollback with no version before went on"; fi
unanswered
[ "$(cat "$JAR/back")" = "rollback.sh: the server has no version before $commit, so this rollback changed nothing." ] ||
  { cat "$JAR/back"; journalctl -t estim-deploy --no-pager -n 10; fail "the rollback failed for another reason"; }
[ "$(links)" = "$RELEASE " ] || fail "a rollback with no version before moved current or previous: $(links)"
[ "$(systemctl show -p MainPID --value estim)" = "$pid" ] && [ "$gap" = 0 ] ||
  fail "the server stopped for a rollback with no version before, $gap s without an answer"
ok "a rollback from GitHub with no version before is red, says so, and changes nothing: the server answered throughout"

# The version before is one whose server exits at start, as when it cannot read what the newer one wrote: the
# commit of the deploy that went back, whose folder that deploy left.
ln -s "$CODE/releases/$fails" "$CODE/previous"
if rollback > "$JAR/back" 2>&1; then fail "a rollback to a version whose server exits at start went on"; fi
[ "$(cat "$JAR/back")" = "rollback.sh: $fails does not answer on the server 30 s after its start. Run this workflow \
again to go forward to $commit: Actions, rollback, Run workflow." ] ||
  { cat "$JAR/back"; journalctl -t estim-deploy --no-pager -n 10; fail "the rollback failed for another reason"; }
[ "$(links)" = "$CODE/releases/$fails $RELEASE" ] ||
  fail "after the rollback to a version that does not answer, current and previous are $(links)"
rollback > "$JAR/back" 2>&1 || { cat "$JAR/back"; fail "the rollback run again did not go forward"; }
ready
[ "$(cat "$JAR/back")" = "rollback.sh: $commit runs on the server, and $fails is the version before.
rollback.sh: stored results: $(counts 0 2)" ] ||
  fail "the rollback run again said other than its own line: $(cat "$JAR/back")"
[ "$(web -b "$JAR/session" "$URL/api/me" | json 'd["email"]')" = "$EMAIL" ] || fail "the server is not back"
ln -sfn "$main" "$CODE/previous"
ok "a rollback to a version whose server exits at start is red and says to run it again, which goes forward and" \
  "answers"

# The lock with typing-extensions's one hash changed, as a wheel that is not the one requirements.txt pins
sum=$(grep -A1 '^typing-extensions==' "$HERE/../requirements.txt" | grep -o 'sha256:[0-9a-f]*')
changed=${sum%?}$([ "${sum: -1}" = 0 ] && echo 1 || echo 0)
tampered=$(sed "s/$sum/$changed/" "$HERE/../requirements.txt" | variant tampered requirements.txt)
main_at "$tampered"
pid=$(systemctl show -p MainPID --value estim)
since=$(mark)
watch
if merge > "$JAR/deploy" 2>&1; then fail "a deploy whose lock has a hash changed went on"; fi
unanswered
grep -q '^ship.sh: deploy/machine.sh failed on the development server (exit 1)' "$JAR/deploy" ||
  { cat "$JAR/deploy"; journalctl -t estim-deploy --no-pager -n 30; fail "the deploy failed for another reason"; }
journalctl --sync
journalctl -t estim-deploy --after-cursor="$since" --no-pager --output=cat > "$JAR/journal"
grep -q 'THESE PACKAGES DO NOT MATCH THE HASHES' "$JAR/journal" &&
  grep -qx "machine.sh: the packages of $tampered are not the ones requirements.txt pins, so the server runs on as it \
was" "$JAR/journal" || { tail -20 "$JAR/journal"; fail "the machine's journal does not say that a hash did not match"; }
[ "$(systemctl show -p MainPID --value estim)" = "$pid" ] && [ "$gap" = 0 ] ||
  fail "the server stopped for a deploy whose lock has a hash changed, $gap s without an answer"
[ "$(links)" = "$RELEASE $main" ] || fail "after the deploy whose install failed, current and previous are $(links)"
ok "a deploy whose lock has one package's hash changed is red before the server stops: it answered throughout"

# A commit after this one, as the next merge brings it: the version before becomes this commit's, and the rest goes.
# Its check builds each result otherwise, as a merged fix does, so it builds the two uploads' results again.
next=$({ cat "$HERE/../pipeline/check.py"; printf '%s\n' "" "_build = build" "" "" "def build(*args):" \
  "    bundle, checked, guided = _build(*args)" "    bundle[\"meta\"][\"name\"] = \"rehearsal: built otherwise\"" \
  "    return bundle, checked, guided"; } | variant next pipeline/check.py)
first=$(find "$DATA/runs/rehearsal-1" -mindepth 1 -maxdepth 1 -type d)
cp "$first/bundle.json" "$JAR/bundle"
main_at "$next"
watch
merge > "$JAR/deploy" 2>&1 ||
  { cat "$JAR/deploy"; journalctl -t estim-deploy --no-pager -n 50; fail "the next deploy failed"; }
unanswered
ready
[ "$(links)" = "$CODE/releases/$next $RELEASE" ] || fail "after the next deploy, current and previous are $(links)"
restart "the next deploy"
left="$(ls -A "$CODE" | tr '\n' ' ')/ $(ls -A "$CODE/releases" | tr '\n' ' ')"
[ "$left" = "current previous releases / $commit $next " ] ||
  [ "$left" = "current previous releases / $next $commit " ] || fail "$CODE holds more than the two versions: $left"
[ ! -e /root/.cache/ms-playwright ] || fail "the browser the old layout's ./setup downloaded is still there"
ok "a deploy of a commit after this one, $gap s without an answer, keeps this one as the version before and deletes" \
  "the other folders of code"
[ "$(sed -n 2p "$JAR/deploy")" = "ship.sh: stored results: $(counts 2 0)" ] ||
  { cat "$JAR/deploy"; journalctl -u estim-rebuild --no-pager -n 20; fail "the next deploy rebuilt otherwise"; }
name=$(web -b "$JAR/session" "$URL/api/projects/rehearsal-1" | json 'd["meta"]["name"]')
[ "$name" = "rehearsal: built otherwise" ] || fail "the result the app gets is not the next commit's build: $name"
replaced=$(find "$first" -mindepth 1 -maxdepth 1 -name 'replaced-*' | sort | tail -n 1)    # the newest
cmp -s "$replaced/bundle.json" "$JAR/bundle" || fail "the result the rebuild replaced is not kept byte for byte"
[ "$(cat /run/estim-rebuilt)" = "$(counts 2 0)" ] ||
  { cat /run/estim-rebuilt; fail "/run/estim-rebuilt holds more than the rebuild's line of counts"; }
journalctl --sync
journalctl -u estim-rebuild --no-pager --output=cat | grep -q "^rehearsal-1/[^:]*: rebuilt: " ||
  fail "what the rebuild did to each run is not in journalctl -u estim-rebuild, where the deploy's log points"
ok "its check builds the uploads' results otherwise, so it built them again from their records while the server" \
  "answered, and kept the files it replaced; the deploy's log says the counts alone, the unit's journal each run"

watch
rollback > "$JAR/back" 2>&1 || { cat "$JAR/back"; fail "the rollback from the next commit failed"; }
unanswered
ready
[ "$(links)" = "$RELEASE $CODE/releases/$next" ] || fail "after the rollback from the next commit, they are $(links)"
restart "the rollback from the next commit"
[ "$(cat "$JAR/back")" = "rollback.sh: $commit runs on the server, and $next is the version before.
rollback.sh: stored results: $(counts 2 0)" ] || { cat "$JAR/back"; fail "the rollback said other than its two lines"; }
cmp -s "$first/bundle.json" "$JAR/bundle" || fail "the rollback did not build the upload's result back as it was"
[ "$(find "$first" -mindepth 1 -maxdepth 1 -name 'replaced-*' | wc -l)" = $((2 + 2 * again)) ] ||
  fail "a replaced result was not kept"
ok "a rollback from it builds the results back, byte for byte, $gap s without an answer, and keeps what it replaced"

# A release of the commit whose server exits at start: its deploy to the development server was red, so GitHub holds
# no record that it ran there.
pid=$(systemctl show -p MainPID --value estim)
since=$(mark)
watch
if release "$fails" > "$JAR/release" 2>&1; then fail "a release of a commit that never ran on the development server" \
  "went on"; fi
unanswered
[ "$(cat "$JAR/release")" = "ship.sh: $fails has not run on the development server: GitHub holds no status \
development that deploy.yml set on it, so this release changed nothing. A merge to main puts its commit there." ] ||
  { cat "$JAR/release"; fail "the release failed for another reason"; }
journalctl --sync
[ -z "$(journalctl --quiet -t estim-deploy --after-cursor="$since" --no-pager --output=cat)" ] ||
  fail "a release of a commit that never ran on the development server ran deploy/machine.sh"
[ "$(links)" = "$RELEASE $CODE/releases/$next" ] && [ "$(systemctl show -p MainPID --value estim)" = "$pid" ] &&
  [ "$gap" = 0 ] || fail "a refused release moved current or previous, $(links), or stopped the server for $gap s"
ok "a release from GitHub of a commit that never ran on the development server is red, says so, and reaches no" \
  "machine: the server answered throughout. It said:"
sed 's/^/    /' "$JAR/release"

# A release of the next commit, which ran on the development server, to the live server, which calls the production
# AI gateway: the stand-in names itself so from now on.
curl -sS -o /dev/null -d '{"name": "ai-gateway"}' "$STANDIN/standin"
watch
release "$next" > "$JAR/release" 2>&1 ||
  { cat "$JAR/release"; journalctl -t estim-deploy --no-pager -n 50; fail "the release of the next commit failed"; }
unanswered
ready
[ "$(links)" = "$CODE/releases/$next $RELEASE" ] || fail "after the release, current and previous are $(links)"
restart "the release"
[ "$(cat "$JAR/release")" = "ship.sh: $next runs on the live server.
ship.sh: stored results: $(counts 2 0)
ship.sh: the app of $next on the live server reaches the AI gateway ai-gateway, the production one." ] ||
  fail "the release said other than its own lines: $(cat "$JAR/release")"
ok "a release from GitHub of the next commit, which ran on the development server, puts it on the live server, $gap" \
  "s without an answer, and its last line names the commit, the live server and the production AI gateway. It said:"
sed 's/^/    /' "$JAR/release"

watch
rollback > "$JAR/back" 2>&1 || { cat "$JAR/back"; fail "the rollback after the release failed"; }
unanswered
ready
[ "$(links)" = "$RELEASE $CODE/releases/$next" ] || fail "after the rollback of the release, they are $(links)"
restart "the rollback after the release"
[ "$(cat "$JAR/back")" = "rollback.sh: $commit runs on the server, and $next is the version before.
rollback.sh: stored results: $(counts 2 0)" ] || { cat "$JAR/back"; fail "the rollback said other than its two lines"; }
ok "a rollback from GitHub after the release puts back the version before it, $gap s without an answer. It said:"
sed 's/^/    /' "$JAR/back"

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
