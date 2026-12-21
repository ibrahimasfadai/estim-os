#!/usr/bin/env bash
# deploy/managed/deploy.sh APP PARTS GATEWAY CONSUMER puts four images, each named by digest in the project's
# repository estim, on the Finland development deployment (reader.md, Deploys). It records the revisions
# that serve, their images and the reader's image, moves parts, gateway, wake (the parts image), the reader's next boot
# and then the app to the new images, and checks that the app shows its sign-in page and refuses /api/me without a
# session. Any failure moves every service's traffic back to the revisions that served before and the reader back to
# its image, then each template back to the image that served, checks again and exits non-zero.
# .github/workflows/development.yml runs it as the account estim-dev-deploy; anyone with that account's rights can run
# it. The project is $PROJECT and the app's address $APP_URL.
#
# The log is public, and gcloud names the project's number, so nothing gcloud says is shown. Each outcome is one line
# of this script's, and on GitHub its last also goes to the step's output as why, for the issue a failure opens.
set -euo pipefail
say() { echo "deploy.sh: $*"; }
quiet() { "$@" >/dev/null 2>&1; }
outcome() { say "$1"; [[ -z ${GITHUB_OUTPUT:-} ]] || echo "why=$1" >> "$GITHUB_OUTPUT"; }
region=europe-north1
images=$region-docker.pkg.dev/${PROJECT:?}/estim
: "${APP_URL:?}"
(( $# == 4 )) || { outcome "Give the app, parts, gateway and consumer images, so nothing ran."; exit 1; }
for image in "$@"; do
  [[ $image == "$images"/*@sha256:* ]] || { outcome "${image##*/} is not an image of estim by digest, so nothing ran."; exit 1; }
done
run=(--project="$PROJECT" --region="$region" --quiet)
reader=(estim-dev-consumer --project="$PROJECT" --zone="$region-a" --quiet)
# Service, container and image, in the order they move. The app goes last, so it meets the new peers.
targets=("estim-parts-dev parts $2" "ai-gateway-dev gateway $3" "estim-wake-dev wake $2" "estim-dev app $1")
consumer=$4

describe() { gcloud run services describe "$1" --format=json "${run[@]}" 2>/dev/null | jq -r "$2" || true; }
# The revisions that take a service's requests, as revision=percent,...
traffic() { describe "$1" '[.status.traffic[] | select(.percent > 0) | "\(.revisionName)=\(.percent)"] | join(",")'; }
# The image that the service's template gives a container.
template() { describe "$1" '.spec.template.spec.containers[] | select(.name == "'"$2"'") | .image'; }
# The template's image only when the newest revision is ready and takes every request, so that it serves. A revision
# that a later apply makes from the template runs that image and takes the requests too.
settled() {
  describe "$1" 'select(.status.latestReadyRevisionName == .status.latestCreatedRevisionName and
    [.status.traffic[] | select(.percent > 0) | [.latestRevision, .percent]] == [[true, 100]]) |
    .spec.template.spec.containers[] | select(.name == "'"$2"'") | .image'
}
serving=()
was=()
for target in "${targets[@]}"; do
  read -r service container _ <<< "$target"
  image=$(settled "$service" "$container")
  [[ -n $image ]] || { outcome "$service does not serve its newest revision with all its requests, so nothing ran."; exit 1; }
  serving+=("$(traffic "$service")")
  was+=("$image")
done
before=$(gcloud compute instances describe "${reader[@]}" --format='value(metadata.items.consumer-image)' 2>/dev/null) || before=
[[ -n $before ]] || { outcome "The reader names no consumer image, so nothing ran."; exit 1; }
say "serving before: ${serving[*]} and ${before##*/} on the reader."

code() { curl -sS -o /dev/null -w '%{http_code}' --retry 3 --max-time 30 "$APP_URL$1" 2>/dev/null || true; }
checked() { [[ $(code /logga-in) == 200 && $(code /api/me) == 401 ]]; }

deployed() {
  for target in "${targets[@]}"; do
    read -r service container image <<< "$target"
    # Flags after --container belong to that container, so gcloud's own come first.
    quiet gcloud run services update "$service" "${run[@]}" --container="$container" --image="$image" &&
      quiet gcloud run services update-traffic "$service" --to-latest "${run[@]}" ||
      { failure="Cloud Run did not serve ${image##*/} on $service"; return 1; }
    say "$service serves ${image##*/}."
    if [[ $service == estim-wake-dev ]]; then
      quiet gcloud compute instances add-metadata "${reader[@]}" --metadata="consumer-image=$consumer" ||
        { failure="the reader did not take ${consumer##*/}"; return 1; }
      say "the reader boots next on ${consumer##*/}."
    fi
  done
  checked || { failure="the app did not answer 200 on /logga-in and 401 on /api/me"; return 1; }
}

failure=
if deployed; then
  say "Finland serves the new images, and the app answers."
  exit 0
fi
say "$failure. Moving back."
stuck=
pinned=
# First the traffic, so the revisions that served take the requests again at once. gcloud fails here when the
# service's newest revision failed, even though the traffic moved, so the check below asks where it goes.
for i in "${!targets[@]}"; do
  read -r service _ <<< "${targets[i]}"
  quiet gcloud run services update-traffic "$service" --to-revisions="${serving[i]}" "${run[@]}" || true
done
quiet gcloud compute instances add-metadata "${reader[@]}" --metadata="consumer-image=$before" || stuck+=" reader"
# Then each template goes back to the image that served, and its new revision takes the requests. Where that fails,
# the traffic stays on the revision that served.
for i in "${!targets[@]}"; do
  read -r service container _ <<< "${targets[i]}"
  { [[ $(template "$service" "$container") == "${was[i]}" ]] ||
    quiet gcloud run services update "$service" "${run[@]}" --container="$container" --image="${was[i]}"; } &&
    quiet gcloud run services update-traffic "$service" --to-latest "${run[@]}" || true
  if [[ $(settled "$service" "$container") == "${was[i]}" ]]; then continue; fi
  if [[ $(traffic "$service") == "${serving[i]}" ]]; then pinned+=" $service"; else stuck+=" $service"; fi
done
if [[ -n $stuck ]]; then
  outcome "$failure, and moving back failed on$stuck: Finland needs a look now."
elif [[ -n $pinned ]]; then
  outcome "$failure. Every service serves the revision that served before, but$pinned did not return its template to that image: Finland needs a look now."
elif checked; then
  outcome "$failure, so every service is back on the image that served before and the reader on its image, and the app answers again."
else
  outcome "$failure; every service is back on the image that served before, but the app still does not answer: Finland needs a look now."
fi
exit 1
