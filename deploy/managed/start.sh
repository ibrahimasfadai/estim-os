#!/bin/sh
set -eu
umask 077
exec python -I api/serve.py --host 0.0.0.0 --port "${PORT:-8080}" --public "${PUBLIC_ORIGIN:?missing https origin}"
