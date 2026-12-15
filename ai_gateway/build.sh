#!/usr/bin/env bash
# ai_gateway/build.sh COMMIT TAG builds the AI gateway's image of the commit, tagged TAG: the commit's own files of
# ai_gateway/, so a change in the checkout that is not committed is never in it, with the commit in the image, which
# GET /version answers. These are the one set of build lines: ai_gateway/deploy.sh builds what it deploys with them, and
# ai_gateway/try.sh builds what each pull request and main start with them.
set -euo pipefail
cd "$(dirname "$0")/.."
git archive --format=tar "$1:ai_gateway" | docker build --platform=linux/amd64 --build-arg="COMMIT=$1" --tag="$2" -
