"""deploy/managed/deploy.sh with a gcloud that keeps each service's template and traffic and fails where told, and an
app that answers as told."""
import re
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "deploy/managed/deploy.sh"
IMAGES = "europe-north1-docker.pkg.dev/demo/estim"
APP, PARTS, GATEWAY, CONSUMER = NEW = [f"{IMAGES}/{n}@sha256:{n}" for n in ("app", "parts", "gateway", "consumer")]
# Service, container and the image that serves before the deploy.
SERVICES = {"estim-parts-dev": ("parts", f"{IMAGES}/parts@sha256:before"),
            "ai-gateway-dev": ("gateway", f"{IMAGES}/gateway@sha256:before"),
            "estim-wake-dev": ("wake", f"{IMAGES}/parts@sha256:before"),
            "estim-dev": ("app", f"{IMAGES}/app@sha256:before")}
# As gcloud does, it refuses its own flags after --container, which belong to that container. Each service keeps its
# template's image, its newest revision, its newest ready revision and its traffic, "latest" or a revision, in files
# named after it. An update makes a revision from the changed template, which starts unless the call matches the regex
# $FAIL. Latest traffic goes to the newest ready revision.
GCLOUD = r'''#!/bin/bash
case "$*" in *--container=*--quiet*|*--container=*--project=*|*--container=*--region=*) exit 2 ;; esac
echo "$*" >> journal
s=$4
created=$(cat "$s.created" 2>/dev/null || echo 1) ready=$(cat "$s.ready" 2>/dev/null || echo 1)
to=$(cat "$s.to" 2>/dev/null || echo latest)
case "$*" in
  "run services describe "*)
    if [[ $to == latest ]]; then target="\"revisionName\":\"$s-$ready\",\"latestRevision\":true"
    else target="\"revisionName\":\"$to\""; fi
    printf '{"spec":{"template":{"spec":{"containers":[{"name":"%s","image":"%s"},{"name":"proxy"}]}}},
      "status":{"latestCreatedRevisionName":"%s","latestReadyRevisionName":"%s","traffic":[{%s,"percent":100}]}}' \
      "$(cat "$s.container")" "$(cat "$s.image")" "$s-$created" "$s-$ready" "$target"
    exit ;;
  "compute instances describe "*) echo "$OLD"; exit ;;
  "run services update "*)
    for a; do [[ $a != --image=* ]] || echo "${a#*=}" > "$s.image"; done
    echo $((created + 1)) > "$s.created"
    [[ ! $* =~ $FAIL ]] || exit 1
    echo $((created + 1)) > "$s.ready"
    exit ;;
esac
[[ ! $* =~ $FAIL ]] || exit 1
case "$*" in
  *--to-latest*) echo latest > "$s.to" ;;
  *--to-revisions=*) for a; do [[ $a != --to-revisions=* ]] || { a=${a#*=}; echo "${a%=*}" > "$s.to"; }; done ;;
esac
'''
# The app answers as it should, or never, or only once the services have moved back.
CURL = r'''#!/bin/bash
if [[ $APP == down ]] || { [[ $APP == new-down ]] && ! grep -q to-revisions journal; }; then echo 503; exit; fi
case ${!#} in */logga-in) echo 200 ;; */api/me) echo 401 ;; esac
'''


def deploy(tmp_path, fail="^$", app="up", images=NEW, traffic=None):
    for name, body in (("gcloud", GCLOUD), ("curl", CURL)):
        (tmp_path / name).write_text(body)
        (tmp_path / name).chmod(0o755)
    for service, (container, image) in SERVICES.items():
        (tmp_path / f"{service}.container").write_text(container)
        (tmp_path / f"{service}.image").write_text(image)
    for service, to in (traffic or {}).items():
        (tmp_path / f"{service}.to").write_text(to)
    (tmp_path / "journal").touch()
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "PROJECT": "demo", "APP_URL": "https://estim.example",
           "GITHUB_OUTPUT": str(tmp_path / "output"), "OLD": f"{IMAGES}/consumer@sha256:old", "FAIL": fail, "APP": app}
    result = subprocess.run(["/bin/bash", str(SCRIPT), *images], cwd=tmp_path, env=env, capture_output=True,
                            text=True, timeout=10)
    calls = [re.sub(r" --(project|region|zone)=\S+| --quiet", "", line)
             for line in (tmp_path / "journal").read_text().splitlines() if " describe " not in line]
    output = tmp_path / "output"
    return result.returncode, calls, output.read_text() if output.exists() else ""


def served(tmp_path):
    """Each service's template image, and "newest" when its newest revision is ready and takes the traffic."""
    def read(service, name, default):
        path = tmp_path / f"{service}.{name}"
        return path.read_text().strip() if path.exists() else default
    return {s: (read(s, "image", ""), "newest" if read(s, "to", "latest") == "latest" and
                read(s, "created", "1") == read(s, "ready", "1") else read(s, "to", "latest")) for s in SERVICES}


def test_the_peers_the_reader_and_then_the_app_move_to_the_new_images(tmp_path):
    assert deploy(tmp_path) == (0, [
        f"run services update estim-parts-dev --container=parts --image={PARTS}",
        "run services update-traffic estim-parts-dev --to-latest",
        f"run services update ai-gateway-dev --container=gateway --image={GATEWAY}",
        "run services update-traffic ai-gateway-dev --to-latest",
        f"run services update estim-wake-dev --container=wake --image={PARTS}",
        "run services update-traffic estim-wake-dev --to-latest",
        f"compute instances add-metadata estim-dev-consumer --metadata=consumer-image={CONSUMER}",
        f"run services update estim-dev --container=app --image={APP}",
        "run services update-traffic estim-dev --to-latest",
    ], "")
    assert served(tmp_path) == {"estim-parts-dev": (PARTS, "newest"), "ai-gateway-dev": (GATEWAY, "newest"),
                                "estim-wake-dev": (PARTS, "newest"), "estim-dev": (APP, "newest")}


# Traffic goes back first, so the revisions that served take the requests at once, and then the reader.
BACK = [*(f"run services update-traffic {s} --to-revisions={s}-1=100" for s in SERVICES),
        f"compute instances add-metadata estim-dev-consumer --metadata=consumer-image={IMAGES}/consumer@sha256:old"]


@pytest.mark.parametrize(("fail", "app", "tried", "said"), [
    ("--image=" + GATEWAY, "up", 3, "Cloud Run did not serve gateway@sha256:gateway on ai-gateway-dev, so every"
     " service is back on the image that served before and the reader on its image, and the app answers again."),
    ("--image=" + APP, "up", 8, "Cloud Run did not serve app@sha256:app on estim-dev, so every service is back"),
    ("^$", "new-down", 9, "the app did not answer 200 on /logga-in and 401 on /api/me, so every service is back"),
    ("^$", "down", 9, "but the app still does not answer: Finland needs a look now."),
    ("to-revisions=ai-gateway-dev", "new-down", 9, "so every service is back on the image that served before"),
])
def test_a_failure_moves_every_service_and_the_reader_back_and_says_whether_the_app_answers(
        tmp_path, fail, app, tried, said):
    code, calls, output = deploy(tmp_path, fail, app)
    assert code == 1 and calls[tried:tried + len(BACK)] == BACK
    assert output.startswith("why=") and said in output and output.count("\n") == 1
    # A revision that a later apply makes from the template runs the image that served, and takes the requests.
    assert served(tmp_path) == {s: (image, "newest") for s, (_, image) in SERVICES.items()}


@pytest.mark.parametrize(("fail", "gateway", "said"), [
    ("gateway@sha256:before", "ai-gateway-dev-1", "Every service serves the revision that served before, but"
     " ai-gateway-dev did not return its template to that image: Finland needs a look now."),
    ("to-revisions=ai-gateway-dev|gateway@sha256:before", "latest",
     "and moving back failed on ai-gateway-dev: Finland needs a look now."),
])
def test_a_service_that_does_not_move_back_needs_a_look(tmp_path, fail, gateway, said):
    code, calls, output = deploy(tmp_path, fail, "new-down")
    assert code == 1 and calls[9:9 + len(BACK)] == BACK and said in output
    assert served(tmp_path)["ai-gateway-dev"][1] == gateway


def test_a_service_whose_template_does_not_serve_changes_nothing(tmp_path):
    code, calls, output = deploy(tmp_path, traffic={"estim-dev": "estim-dev-1"})
    assert (code, calls) == (1, []) and "estim-dev does not serve its newest revision with all its" in output


def test_an_image_from_elsewhere_changes_nothing(tmp_path):
    code, calls, output = deploy(tmp_path, images=[APP, PARTS, "docker.io/library/busybox@sha256:bad", CONSUMER])
    assert (code, calls) == (1, []) and "busybox@sha256:bad is not an image of estim by digest" in output
