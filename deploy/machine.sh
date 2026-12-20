#!/usr/bin/env bash
# Turns a fresh Ubuntu 24.04 LTS machine into the estim-os server, and moves a running one to another commit (README,
# Deploy). Run as root. deploy/golive.sh runs it on the Google machines, deploy/ship.sh on each deploy started by hand, and the
# rehearsal on the check's runner:
#
#   deploy/machine.sh <host> <commit> <repository> <bucket> <AI gateway url> <its token's secret>
#       the code at <commit> from <repository>, the data on the disk estim-data, the AI gateway's token from that secret
#       and the API key of Google's log-in service from Secret Manager, and the daily backup to <bucket>, all with the
#       machine's own identity; it keeps all but the commit in /etc/estim/deploy
#   deploy/machine.sh <commit>
#       the same, with what the last run above left in /etc/estim/deploy; one from before the token's secret was kept
#       there is the live server's, whose secret is ai-gateway-token
#   deploy/machine.sh --rehearse
#       this checkout's commit at https://localhost with Caddy's own certificate, the data on the boot disk with the
#       invented runs of app/e2e-live/runs, and no Google: the stand-ins deploy/rehearse.sh starts in its place; a run
#       given only a commit after it rehearses again
#
# The service user estim runs api/serve.py --public on 127.0.0.1:8787 and the readings it starts. Each commit's code,
# with its Python packages as requirements.txt pins them by hash and the app built, is a folder of its own,
# /opt/estim/releases/<commit>, which root owns; /opt/estim/current names the one the server runs and
# /opt/estim/previous the one before, and sudo estim-rollback swaps them, by hand or from GitHub by deploy/rollback.sh.
# Every version reads the same data in /srv/estim, which only estim reaches. Caddy takes https on 80 and 443. Run
# again, it first does all that leaves the server running, the new commit's folder built beside the running one among
# it, then backs up, stops the server, and points current at the new folder only when no reading runs; else it starts
# the server again as it was and fails with 75. It ends by asking the server: when that does not answer within 30 s,
# it puts the version before back and fails. It keeps the two versions the links name and deletes the other folders,
# the layout of one checkout in /opt/estim itself among them once neither link names it. Each time a version starts,
# by a deploy or by sudo estim-rollback, and answers, the code it runs builds each finished result again from the
# answers the run holds, deploy/rebuild.py, while the server answers. Last it asks the AI gateway at the address in
# $DATA/.env, with the token there, its name, GET /name, and keeps it in /run/estim-gateway, where deploy/ship.sh reads
# it: the app on the server reaches the AI gateway that answers so.
set -euo pipefail
umask 022
export HOME=/root DEBIAN_FRONTEND=noninteractive
CODE=/opt/estim
DATA=/srv/estim
BUN_VERSION=1.4.5
BUN_SHA256=94559b3b528995a49452f9f2404cec74f2efd7d06e0a000a8cd214b02c3666eb    # bun-linux-x64.zip of that release
CADDY_SIGNER_SHA256=783dfee04b19e851a928cd87b34710213ebbe7628f98d9f34595ab83be578c00    # Caddy's apt signing key
CADDY_REPO=https://dl.cloudsmith.io/public/caddy/stable
SETTINGS=/etc/estim/deploy    # only root writes it: a run as root reads it as shell
NAME_WAIT=240 NAME_EVERY=5    # how long gateway_name below asks again, Cloud Run's 4 minutes to start, and how often

die() { echo "machine.sh: $*" >&2; exit 1; }
# The machine's own apt runs, at first boot and each day, hold apt's locks. apt-get install waits for dpkg's with
# DPkg::Lock::Timeout; apt-get update fails at once on its lists lock (apt 2.8), so it is tried again for ten minutes.
apt_update() {
  for _ in $(seq 60); do apt-get -qq update && return; sleep 10; done
  die "apt-get update failed for ten minutes"
}
apt_install() { apt-get -qq -y -o DPkg::Lock::Timeout=600 install "$@" >/dev/null; }
if [ "${1:-}" = --rehearse ]; then
  REHEARSE=1 HOST=localhost SOURCE=$(cd "$(dirname "$0")/.." && pwd) BUCKET= GATEWAY= TOKEN=
  COMMIT=$(git -C "$SOURCE" -c safe.directory='*' rev-parse HEAD)
elif [ $# -eq 6 ]; then
  REHEARSE= HOST=$1 COMMIT=$2 SOURCE=$3 BUCKET=$4 GATEWAY=$5 TOKEN=$6
elif [ $# -eq 1 ]; then
  [ -f "$SETTINGS" ] || die "no $SETTINGS: a run of deploy/golive.sh from this commit or a later one leaves it"
  TOKEN=ai-gateway-token
  . "$SETTINGS"
  COMMIT=$1
else
  die "usage: machine.sh <host> <commit> <repository> <bucket> <AI gateway url> <its token's secret>, <commit>, or" \
    "--rehearse"
fi
[[ $HOST =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]] || die "not a host name: $HOST"
[[ $COMMIT =~ ^[0-9a-f]{40}$ ]] || die "not a commit: $COMMIT"
# This installer supplies only the pilot's SQLite store. Stop before changing the running installation.
[ "${REHEARSE:-}" = 1 ] || die "this revision requires DATABASE_URL and the private services in deploy/managed"
[ "$(id -u)" = 0 ] || die "run it as root"
install -d -m 755 /etc/estim
(umask 077 && printf 'REHEARSE=%q\nHOST=%q\nSOURCE=%q\nBUCKET=%q\nGATEWAY=%q\nTOKEN=%q\n' "$REHEARSE" "$HOST" \
  "$SOURCE" "$BUCKET" "$GATEWAY" "$TOKEN" > "$SETTINGS.new")
mv "$SETTINGS.new" "$SETTINGS"
INSTALLED=$(systemctl cat estim.service >/dev/null 2>&1 && echo 1 || true)
RELEASE=$CODE/releases/$COMMIT
point() { ln -sfn "$2" "$CODE/$1.new" && mv -T "$CODE/$1.new" "$CODE/$1"; }    # the link $1 to $2, in one step
# The server answers within 30 s what the outside check of deploy/golive.sh asks, here of the server itself: through
# Caddy the name may not resolve yet.
answers() {
  local code
  for _ in $(seq 30); do
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 -H "Host: $HOST" http://127.0.0.1:8787/api/projects)
    [ "$code" = 401 ] && return
    sleep 1
  done
  return 1
}
# Each finished result built again by the code current names, from the answers its run holds, while the server answers
# (deploy/rebuild.py, as estim-rebuild.service). What it does to each run goes to that unit's journal; its line of
# counts goes here and to /run/estim-rebuilt, where deploy/ship.sh and deploy/rollback.sh read it.
rebuilt() {
  rm -f /run/estim-rebuilt
  systemctl start estim-rebuild.service ||
    echo "the results were not rebuilt, so each stays as it was: journalctl -u estim-rebuild" >&2
  cat /run/estim-rebuilt 2>/dev/null || true
}
# The name the AI gateway at the address in $DATA/.env gives the token there, GET /name, with the token to curl on
# stdin; nothing when it gives none. A name or a refusal is final at once. A 404, as from the code before GET /name, and
# an answer that is a timeout, as on a cold start, are asked again every NAME_EVERY s until NAME_WAIT s have passed:
# none within 10 s, an empty or a cut one, or a 504, which Cloud Run gives a request that its time, "including the
# container startup time", ran out on. Its instances "must listen for requests within 4 minutes after being started",
# and the request waits for one "pending in a queue" (https://cloud.google.com/run/docs/container-contract), so a cold
# start is a late answer; a refused connection or an unknown host is no AI gateway at that address, and is not asked
# again.
gateway_name() {
  local out code end=$((SECONDS + NAME_WAIT))
  while :; do
    out=$(sed -n 's/^AI_GATEWAY_TOKEN=/Authorization: Bearer /p' "$DATA/.env" | curl -sS --max-time 10 -H @- \
      -w '\n%{http_code}' "$(sed -n 's/^AI_GATEWAY_URL=//p' "$DATA/.env")/name" 2>/dev/null) && code=0 || code=$?
    case ${out##*$'\n'} in
      200) echo "${out%$'\n'*}"; return ;;
      404 | 504) ;;
      *) [[ " 28 52 56 " == *" $code "* ]] || return 0 ;;    # curl: timed out, an empty answer, a cut answer
    esac
    [ "$SECONDS" -lt "$end" ] || return 0
    sleep "$NAME_EVERY"
  done
}

echo "1/11 Packages: git, Python 3.12, Caddy from its own repository, and unattended security updates."
apt_update
apt_install git curl unzip python3.12 python3.12-venv unattended-upgrades
install -d -m 755 /etc/apt/keyrings
curl -fsSL -o /etc/apt/keyrings/caddy.asc.new "$CADDY_REPO/gpg.key"
echo "$CADDY_SIGNER_SHA256  /etc/apt/keyrings/caddy.asc.new" | sha256sum -c --quiet ||
  die "Caddy's signing key is not the one this script knows"
mv /etc/apt/keyrings/caddy.asc.new /etc/apt/keyrings/caddy.asc
echo "deb [signed-by=/etc/apt/keyrings/caddy.asc] $CADDY_REPO/deb/debian any-version main" \
  > /etc/apt/sources.list.d/caddy.list
apt_update
apt_install caddy
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF
cat > /etc/apt/apt.conf.d/52estim-upgrades <<'EOF'
// Caddy takes the requests from the internet, so its updates are installed as Ubuntu's security updates are.
Unattended-Upgrade::Origins-Pattern { "origin=cloudsmith/caddy/stable"; };
// An update keeps a config file changed here, such as the Caddyfile; without this it would not be installed at all.
DPkg::Options { "--force-confdef"; "--force-confold"; };
EOF
systemctl enable --quiet apt-daily.timer apt-daily-upgrade.timer    # on in Ubuntu's image; said here, not assumed
if [ "$(bun --version 2>/dev/null)" != "$BUN_VERSION" ]; then
  tmp=$(mktemp -d)
  curl -fsSL -o "$tmp/bun.zip" "https://github.com/oven-sh/bun/releases/download/bun-v$BUN_VERSION/bun-linux-x64.zip"
  echo "$BUN_SHA256  $tmp/bun.zip" | sha256sum -c --quiet || die "bun-linux-x64.zip is not the one this script knows"
  unzip -q "$tmp/bun.zip" -d "$tmp"
  install -m 755 "$tmp/bun-linux-x64/bun" /usr/local/bin/bun
  rm -rf "$tmp"
fi

echo "2/11 The service user estim, and the data in $DATA that only it reaches."
id estim >/dev/null 2>&1 ||
  useradd --system --user-group --home-dir "$DATA" --no-create-home --shell /usr/sbin/nologin estim
install -d -m 700 "$DATA"
if [ -z "$REHEARSE" ]; then
  DISK=/dev/disk/by-id/google-estim-data
  [ -b "$DISK" ] || die "no data disk $DISK"
  blkid "$DISK" >/dev/null || mkfs.ext4 -q -m 0 -E lazy_itable_init=0,lazy_journal_init=0,discard "$DISK"
  UUID=$(blkid -s UUID -o value "$DISK")
  [ -n "$UUID" ] || die "$DISK holds no file system with a UUID"
  # nofail: a machine whose disk is missing still boots and can be reached; estim.service then does not start.
  grep -q "^UUID=$UUID " /etc/fstab || echo "UUID=$UUID $DATA ext4 discard,defaults,nofail 0 2" >> /etc/fstab
  mountpoint -q "$DATA" || mount "$DATA"
fi
chown estim:estim "$DATA"
chmod 700 "$DATA"
for d in runs projects state backups tmp; do install -d -o estim -g estim -m 700 "$DATA/$d"; done

if [ -z "$REHEARSE" ]; then
  echo "3/11 The AI gateway's address and token, and the project and API key of Google's log-in, in $DATA/.env."
  meta() { curl -fsS -H 'Metadata-Flavor: Google' "http://metadata.google.internal/computeMetadata/v1/$1"; }
  field() { python3 -c "import base64, json, sys; d = json.load(sys.stdin); print($1)"; }
  access=$(meta instance/service-accounts/default/token | field 'd["access_token"]')
  project=$(meta project/project-id)
  secrets="https://secretmanager.googleapis.com/v1/projects/$project/secrets"
  secret() {  # the latest value of the secret $1 in Secret Manager; fails when it is empty
    local value
    value=$(curl -fsS -H @- "$secrets/$1/versions/latest:access" <<< "Authorization: Bearer $access" |
      field 'base64.b64decode(d["payload"]["data"]).decode()')
    [ -n "$value" ] || die "the secret $1 is empty"
    echo "$value"
  }
  token=$(secret "$TOKEN")
  key=$(secret identity-api-key)
  settings="AI_GATEWAY_URL=$GATEWAY
AI_GATEWAY_TOKEN=$token
GOOGLE_CLOUD_PROJECT=$project
IDENTITY_API_KEY=$key"
else
  # PROJECT and KEY of tests/standin_identity.py, and the ports deploy/rehearse.sh starts the stand-ins on
  echo "3/11 A rehearsal: the stand-ins of the AI gateway and Google's log-in in $DATA/.env, not Google."
  settings="AI_GATEWAY_URL=http://127.0.0.1:8796
AI_GATEWAY_TOKEN=rehearsal
GOOGLE_CLOUD_PROJECT=standin-project
IDENTITY_API_KEY=standin-key
IDENTITY_URL=http://127.0.0.1:8795
GCE_METADATA_HOST=127.0.0.1:8795"
fi
(umask 077 && echo "$settings" > "$DATA/.env.new")
chown estim:estim "$DATA/.env.new"
mv "$DATA/.env.new" "$DATA/.env"

echo "4/11 Caddy: https://$HOST to 127.0.0.1:8787, restarted only when that changed."
cat > /etc/caddy/Caddyfile.new <<EOF
{
	# No admin endpoint: a process on this machine could otherwise change where requests go.
	admin off
}

$HOST {
	# Caddy passes Host on as the browser sent it, and sets X-Forwarded-For to the address its connection came from.
	reverse_proxy 127.0.0.1:8787
}
EOF
systemctl enable --quiet caddy
if cmp -s /etc/caddy/Caddyfile.new /etc/caddy/Caddyfile && systemctl is-active --quiet caddy; then
  rm /etc/caddy/Caddyfile.new
else
  mv /etc/caddy/Caddyfile.new /etc/caddy/Caddyfile
  systemctl restart caddy
fi

echo "5/11 The commit $COMMIT in $RELEASE, its packages as requirements.txt and app/bun.lock pin them, and the app" \
  "built there, with the server still running."
# The layout before releases was one checkout in $CODE itself: it is the version that runs, and current names it.
[ -L "$CODE/current" ] || [ ! -d "$CODE/.venv" ] || point current "$CODE"
if [ ! -e "$RELEASE/.built" ]; then
  rm -rf "$RELEASE"
  install -d -m 755 "$CODE" "$CODE/releases"
  git init --quiet "$RELEASE"
  git -C "$RELEASE" -c safe.directory='*' fetch --quiet --depth 1 "$SOURCE" "$COMMIT"
  git -C "$RELEASE" checkout --quiet --detach "$COMMIT"
  rm -rf "$RELEASE/.git"
  python3.12 -m venv "$RELEASE/.venv"
  "$RELEASE/.venv/bin/python" -m pip install --quiet --disable-pip-version-check --root-user-action=ignore \
    --require-hashes --only-binary :all: -r "$RELEASE/requirements.txt" ||
    die "the packages of $COMMIT are not the ones requirements.txt pins, so the server runs on as it was"
  # The app's build needs its packages, the tools for development among them, as bun cannot leave those out. None
  # runs a script of its own here, and they go once the app is built.
  (cd "$RELEASE/app" && bun install --frozen-lockfile --ignore-scripts >/dev/null &&
    VITE_ESTIM_API=/ bun run build >/dev/null)
  rm -rf "$RELEASE/app/node_modules"
  chmod -R go-w "$RELEASE"    # whatever the folder above or a package's own modes would let others write
  install -m 644 /dev/null "$RELEASE/.built"    # its own mode, as a default ACL on the folder above outweighs umask
fi
if [ -n "$REHEARSE" ] && [ -z "$(ls -A "$DATA/runs")" ]; then
  runuser -u estim -- cp -r "$RELEASE/app/e2e-live/runs/." "$DATA/runs/"
fi

echo "6/11 The server, its daily backup, its rebuild of the results, and the commands estim and estim-rollback, all" \
  "on the version current names."
cat > /etc/systemd/system/estim.service <<EOF
[Unit]
Description=estim-os: the app and the API on 127.0.0.1:8787, behind Caddy at https://$HOST
After=network-online.target
Wants=network-online.target
RequiresMountsFor=$DATA

[Service]
User=estim
Group=estim
UMask=0077
Environment=ESTIM_DATA=$DATA
WorkingDirectory=$DATA
# The folder current names, found at each start: a reading the server starts runs on that folder's code to its end,
# also when current moves on.
ExecStart=/bin/sh -c 'code=\$\$(readlink -e $CODE/current) && \\
  exec "\$\$code/.venv/bin/python" -I "\$\$code/api/serve.py" --public https://$HOST'
Restart=always
RestartSec=2
# It reads files strangers made with native libraries, so on disk it writes only its data, its temporary files too; a
# private /tmp would go when the unit stops, under a reading that outlives it. It sees no home and gains no privileges.
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$DATA
Environment=TMPDIR=$DATA/tmp
ProtectHome=yes
# A reading is a process of its own that outlives the server (api/README.md, Reading), also when the server restarts.
KillMode=process

[Install]
WantedBy=multi-user.target
EOF
cat > /etc/systemd/system/estim-backup.service <<EOF
[Unit]
Description=estim-os: a backup of estim.db, sent to the bucket
RequiresMountsFor=$DATA

[Service]
Type=oneshot
User=estim
Group=estim
UMask=0077
Environment=ESTIM_DATA=$DATA ESTIM_BUCKET=$BUCKET
WorkingDirectory=$DATA
ExecStart=$CODE/current/deploy/backup.sh
# It reads files strangers made with native libraries, so on disk it writes only its data, its temporary files too; a
# private /tmp would go when the unit stops, under a reading that outlives it. It sees no home and gains no privileges.
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$DATA
Environment=TMPDIR=$DATA/tmp
ProtectHome=yes
EOF
cat > /etc/systemd/system/estim-backup.timer <<'EOF'
[Unit]
Description=estim-os: the daily backup

[Timer]
OnCalendar=daily
Persistent=true

[Install]
WantedBy=timers.target
EOF
cat > /etc/systemd/system/estim-rebuild.service <<EOF
[Unit]
Description=estim-os: each finished result built again by the code current names, from the answers its run holds
RequiresMountsFor=$DATA

[Service]
Type=oneshot
User=estim
Group=estim
UMask=0077
Environment=ESTIM_DATA=$DATA
WorkingDirectory=$DATA
ExecStart=/bin/sh -c 'code=\$\$(readlink -e $CODE/current) && \\
  exec "\$\$code/.venv/bin/python" -I "\$\$code/deploy/rebuild.py"'
# Its stdout, the counts alone; what it does to each run, by the run's name, and a crash go to the unit's journal.
StandardOutput=truncate:/run/estim-rebuilt
StandardError=journal
# It reads the tenders' PDFs again with native libraries, as the server's readings do, so it has the server's limits.
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$DATA
Environment=TMPDIR=$DATA/tmp
ProtectHome=yes
EOF
cat > /usr/local/bin/estim <<EOF
#!/bin/sh
# api/serve.py's commands (api/README.md) as the service user on its data: sudo estim restore <backup>
cd /
code=$CODE/current
exec runuser -u estim -- env ESTIM_DATA=$DATA "\$code/.venv/bin/python" -I "\$code/api/serve.py" "\$@" \\
  --public https://$HOST
EOF
cat > /usr/local/sbin/estim-rollback <<EOF
#!/bin/bash
# sudo estim-rollback: the version that ran before the last deploy runs again, on the same data (README, Deploy), and
# the one that ran becomes the version before. A reading goes on to its end on the code it started with. With no
# version before it changes nothing and exits 3, and it exits 4 when the version before does not answer: then, run
# again, it goes forward. deploy/rollback.sh tells them apart. Once it answers, the version that runs builds each
# finished result again (deploy/rebuild.py); a version without deploy/rebuild.py rebuilds none.
set -euo pipefail
CODE=$CODE HOST=$HOST
$(declare -f point answers rebuilt)
back=\$(readlink "\$CODE/previous") || { echo "estim-rollback: there is no version before this one" >&2; exit 3; }
now=\$(readlink "\$CODE/current")
point previous "\$now"
point current "\$back"
# systemd refuses a sixth start within 10 s, a limit for a server that dies at each start: a rollback just after one
# would be refused too, so its own start clears the count.
systemctl reset-failed estim.service
systemctl restart estim.service
if ! answers; then
  echo "estim-rollback: \$back does not answer on 127.0.0.1:8787 30 s after its start: journalctl -u estim" >&2
  exit 4
fi
rebuilt
echo "estim-rollback: \$back runs, and \$now is the version before."
EOF
chmod 755 /usr/local/bin/estim /usr/local/sbin/estim-rollback
systemctl daemon-reload
systemctl enable --quiet estim.service estim-backup.timer
systemctl restart estim-backup.timer

# Nothing above stops the server or moves what it runs, so a failure up to here leaves it running as it was.
if [ -n "$INSTALLED" ]; then
  echo "7/11 A backup, and the server stopped while no reading runs."
  systemctl start estim-backup.service
  systemctl stop estim.service
  # A reading is a process the server started that outlives it, and it takes its lock only once it is running, so a
  # process of estim's left now is a reading, with its lock or not yet.
  busy=$(pgrep -a -u estim || true)
  if [ -n "$busy" ]; then
    systemctl start estim.service
    echo "machine.sh: a reading runs, so the code stays as it was and the server runs again: $busy. Deploy when it" \
      "has ended." >&2
    exit 75    # not a failure of the deploy: deploy/ship.sh tells it apart
  fi
else
  echo "7/11 A new machine: nothing to back up or stop."
fi

echo "8/11 The server on $RELEASE, answering on 127.0.0.1:8787 within 30 s, or the version before runs again."
was=$(readlink "$CODE/current" || true) before=$(readlink "$CODE/previous" || true)
if [ "$was" != "$RELEASE" ]; then
  [ -z "$was" ] || point previous "$was"
  point current "$RELEASE"
fi
systemctl restart estim.service
if ! answers; then
  [ -n "$was" ] && [ "$was" != "$RELEASE" ] ||
    die "the server does not answer on 127.0.0.1:8787 30 s after its start: sudo journalctl -u estim"
  point current "$was"
  if [ -n "$before" ]; then point previous "$before"; else rm "$CODE/previous"; fi
  systemctl restart estim.service
  answers || die "neither the server of $COMMIT nor that of $was answers on 127.0.0.1:8787 30 s after its start:" \
    "sudo journalctl -u estim"
  die "the server of $COMMIT does not answer on 127.0.0.1:8787 30 s after its start, so $was runs again: sudo" \
    "journalctl -u estim"
fi

echo "9/11 Each finished result built again by the code of $COMMIT, from the answers its run holds, while the server" \
  "answers."
rebuilt

echo "10/11 The two versions current and previous name kept, and the other folders of code deleted."
keep=" $(readlink -e "$CODE/current") $(readlink -e "$CODE/previous" || true) "
shopt -s nullglob
for folder in "$CODE"/releases/*; do [[ $keep == *" $folder "* ]] || rm -rf "$folder"; done
if [[ $keep != *" $CODE "* ]]; then    # the layout before releases, and the browser its ./setup downloaded as root
  find "$CODE" -mindepth 1 -maxdepth 1 ! -name releases ! -name current ! -name previous -exec rm -rf {} +
  rm -rf /root/.cache/ms-playwright
fi

# A name only in the form Cloud Run gives one, as deploy/ship.sh says it in a public log.
gateway=$(gateway_name)
[[ $gateway =~ ^[a-z][-a-z0-9]{0,62}$ ]] || gateway=
echo "$gateway" > /run/estim-gateway
echo "11/11 The AI gateway at the address in $DATA/.env names itself to the token there: ${gateway:-no name}."

echo "Done: https://$HOST serves $COMMIT."
