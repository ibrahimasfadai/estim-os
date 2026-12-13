#!/usr/bin/env bash
# The daily backup on the server (estim-backup.timer, deploy/machine.sh), as the service user: a checked copy of
# estim.db in $ESTIM_DATA/backups, sent to the bucket $ESTIM_BUCKET with the machine's own identity, which may add a
# file there and do nothing else. Copies here older than 30 days are deleted, as the bucket's rule deletes its own.
set -euo pipefail
CODE=$(cd "$(dirname "$0")/.." && pwd)
if [ ! -f "$ESTIM_DATA/state/estim.db" ]; then
  echo "no estim.db yet: nothing to back up"
  exit 0
fi
said=$("$CODE/.venv/bin/python" -I "$CODE/api/serve.py" backup "$ESTIM_DATA/backups")
echo "$said"
file=${said%%: whole,*}
if [ -n "${ESTIM_BUCKET:-}" ]; then
  access=$(curl -fsS -H 'Metadata-Flavor: Google' \
    http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["access_token"])')
  # ifGenerationMatch=0: a file is only added, never written over
  curl -fsS -o /dev/null -H @- -H 'Content-Type: application/octet-stream' --data-binary "@$file" \
    "https://storage.googleapis.com/upload/storage/v1/b/$ESTIM_BUCKET/o?uploadType=media&ifGenerationMatch=0&name=${file##*/}" \
    <<< "Authorization: Bearer $access"
  echo "sent to gs://$ESTIM_BUCKET/${file##*/}"
fi
find "$ESTIM_DATA/backups" -name 'estim-*.db' -mtime +30 -delete
