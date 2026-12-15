#!/usr/bin/env bash
# Turns a fresh Ubuntu 24.04 LTS machine into the estim-os server, and moves a running one to another commit (README,
# Deploy). Run as root. deploy/golive.sh runs it on the Google machine, deploy/ship.sh on each merge to main, and the
# rehearsal on the check's runner:
#
#   deploy/machine.sh <host> <commit> <repository> <bucket> <AI gateway url>
#       the code at <commit> from <repository>, the data on the disk estim-data, the AI gateway's token and the API key
#       of Google's log-in service from Secret Manager and the daily backup to <bucket>, all with the machine's own
#       identity; it keeps the host, the repository, the bucket and the address in /etc/estim/deploy
#   deploy/machine.sh <commit>
#       the same, with what the last run above left in /etc/estim/deploy
#   deploy/machine.sh --rehearse
#       this checkout's commit at https://localhost with Caddy's own certificate, the data on the boot disk with the
#       invented runs of app/e2e-live/runs, and no Google: the stand-ins deploy/rehearse.sh starts in its place; a run
#       given only a commit after it rehearses again
#
# The service user estim runs api/serve.py --public on 127.0.0.1:8787 and the readings it starts; it reads the code in
# /opt/estim, which root owns, and only it reaches the data in /srv/estim. Caddy takes https on 80 and 443. Run again,
# it first does all that leaves the server running, then backs up, stops the server, and moves the code only when no
# reading runs; else it starts the server again as it was and fails with 75. It ends by asking the server, and fails
# when the server does not answer within 30 s. A failure once the code moves leaves the server stopped, or not
# answering: run it again with a commit whose server starts. A commit whose api/serve.py fails as it loads also fails
# the backup of the next run, which runs it.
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

die() { echo "machine.sh: $*" >&2; exit 1; }
# The machine's own apt runs, at first boot and each day, hold apt's locks. apt-get install waits for dpkg's with
# DPkg::Lock::Timeout; apt-get update fails at once on its lists lock (apt 2.8), so it is tried again for ten minutes.
apt_update() {
  for _ in $(seq 60); do apt-get -qq update && return; sleep 10; done
  die "apt-get update failed for ten minutes"
}
apt_install() { apt-get -qq -y -o DPkg::Lock::Timeout=600 install "$@" >/dev/null; }
if [ "${1:-}" = --rehearse ]; then
  REHEARSE=1 HOST=localhost SOURCE=$(cd "$(dirname "$0")/.." && pwd) BUCKET= GATEWAY=
  COMMIT=$(git -C "$SOURCE" -c safe.directory='*' rev-parse HEAD)
elif [ $# -eq 5 ]; then
  REHEARSE= HOST=$1 COMMIT=$2 SOURCE=$3 BUCKET=$4 GATEWAY=$5
elif [ $# -eq 1 ]; then
  [ -f "$SETTINGS" ] || die "no $SETTINGS: a run of deploy/golive.sh from this commit or a later one leaves it"
  . "$SETTINGS"
  COMMIT=$1
else
  die "usage: machine.sh <host> <commit> <repository> <bucket> <AI gateway url>, <commit>, or --rehearse"
fi
[[ $HOST =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]] || die "not a host name: $HOST"
[[ $COMMIT =~ ^[0-9a-f]{40}$ ]] || die "not a commit: $COMMIT"
[ "$(id -u)" = 0 ] || die "run it as root"
install -d -m 755 /etc/estim
(umask 077 && printf 'REHEARSE=%q\nHOST=%q\nSOURCE=%q\nBUCKET=%q\nGATEWAY=%q\n' "$REHEARSE" "$HOST" "$SOURCE" \
  "$BUCKET" "$GATEWAY" > "$SETTINGS.new")
mv "$SETTINGS.new" "$SETTINGS"
INSTALLED=$(systemctl cat estim.service >/dev/null 2>&1 && echo 1 || true)

echo "1/8 Packages: git, Python 3.12, Caddy from its own repository, and unattended security updates."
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
ln -sf bun /usr/local/bin/bunx    # ./setup runs bunx; bun's installer makes this link, its zip does not

echo "2/8 The service user estim, and the data in $DATA that only it reaches."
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
  echo "3/8 The AI gateway's address and token, and the project and API key of Google's log-in, in $DATA/.env."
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
  token=$(secret ai-gateway-token)
  key=$(secret identity-api-key)
  settings="AI_GATEWAY_URL=$GATEWAY
AI_GATEWAY_TOKEN=$token
GOOGLE_CLOUD_PROJECT=$project
IDENTITY_API_KEY=$key"
else
  # PROJECT and KEY of tests/standin_identity.py, and the ports deploy/rehearse.sh starts the stand-ins on
  echo "3/8 A rehearsal: the stand-ins of the AI gateway and Google's log-in in $DATA/.env, not Google."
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

echo "4/8 The commit $COMMIT fetched into $CODE, with the server still running."
[ -d "$CODE/.git" ] || git init --quiet "$CODE"
git -C "$CODE" -c safe.directory='*' fetch --quiet --depth 1 "$SOURCE" "$COMMIT"

# Nothing above moves the server's code, so a failure up to here leaves it running as it was.
if [ -n "$INSTALLED" ]; then
  echo "5/8 A backup before the code moves, and the server stopped while no reading runs."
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
  echo "5/8 A new machine: nothing to back up or stop."
fi

echo "6/8 The code at $COMMIT in $CODE, which only root can write, ./setup, and the app built."
git -C "$CODE" checkout --quiet --force --detach "$COMMIT"
if [ -n "$REHEARSE" ] && [ -z "$(ls -A "$DATA/runs")" ]; then
  runuser -u estim -- cp -r "$CODE/app/e2e-live/runs/." "$DATA/runs/"
fi
(cd "$CODE" && ./setup >/dev/null)
(cd "$CODE/app" && VITE_ESTIM_API=/ bun run build >/dev/null)
chmod -R go-w "$CODE"    # whatever the folder above or a package's own modes would let others write

echo "7/8 The server, its daily backup, and the command estim."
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
ExecStart=$CODE/.venv/bin/python -I $CODE/api/serve.py --public https://$HOST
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
ExecStart=$CODE/deploy/backup.sh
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
cat > /usr/local/bin/estim <<EOF
#!/bin/sh
# api/serve.py's commands (api/README.md) as the service user on its data: sudo estim restore <backup>
cd /
exec runuser -u estim -- env ESTIM_DATA=$DATA $CODE/.venv/bin/python -I $CODE/api/serve.py "\$@" --public https://$HOST
EOF
chmod 755 /usr/local/bin/estim
systemctl daemon-reload
systemctl enable --quiet estim.service estim-backup.timer
systemctl restart estim.service estim-backup.timer

echo "8/8 Caddy: https://$HOST to 127.0.0.1:8787, and the server answering there within 30 s, or the deploy fails."
cat > /etc/caddy/Caddyfile <<EOF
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
systemctl restart caddy
# What the outside check of deploy/golive.sh asks, here of the server itself: through Caddy the name may not resolve yet.
answers() {
  [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 -H "Host: $HOST" http://127.0.0.1:8787/api/projects)" = 401 ]
}
for _ in $(seq 30); do answers && break; sleep 1; done
answers || die "the server does not answer on 127.0.0.1:8787 30 s after its start: sudo journalctl -u estim"

echo "Done: https://$HOST serves $COMMIT."
