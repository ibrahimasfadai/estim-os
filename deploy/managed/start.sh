#!/bin/sh
set -eu
umask 077
if [ -n "${K_SERVICE:-}" ]; then
  : "${DATABASE_URL:?Cloud Run needs the application database}"
  set -- --host 0.0.0.0
else
  # The offline check keeps both servers on the isolated container's loopback.
  : "${IDENTITY_URL:?local login needs the identity simulator}" "${GCE_METADATA_HOST:?missing simulator}"
  set -- --host 127.0.0.1
fi
mkdir -p "$ESTIM_DATA/runs"
exec python -I api/serve.py "$@" --port "${PORT:-8080}" --public "${PUBLIC_ORIGIN:?missing https origin}"
