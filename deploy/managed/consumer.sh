#!/bin/sh
set -eu
# The VM mounts three files from tmpfs. Keep their contents out of the Docker configuration.
DATABASE_URL=$(cat secrets/DATABASE_URL)
PARTS_TOKEN=$(cat secrets/PARTS_TOKEN)
AI_GATEWAY_TOKEN=$(cat secrets/AI_GATEWAY_TOKEN)
export DATABASE_URL PARTS_TOKEN AI_GATEWAY_TOKEN
exec python -I tools/managed_service.py "$@"
