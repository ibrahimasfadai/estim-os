"""deploy/managed/deploy.sh with a gcloud that keeps a journal and fails where told, and an app that answers as told."""
import re
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "deploy/managed/deploy.sh"
IMAGES = "europe-north1-docker.pkg.dev/demo/estim"
APP, PARTS, GATEWAY, CONSUMER = NEW = [f"{IMAGES}/{n}@sha256:{n}" for n in ("app", "parts", "gateway", "consumer")]
# As gcloud does, it refuses its own flags after --container, which belong to that container. Each service serves its
# revision 1 until it moves to its latest, 2, or back. A call that matches $LATE moves the traffic and still fails, as
# gcloud does when a service's newest revision failed.
GCLOUD = r'''#!/bin/bash
case "$*" in *--container=*--quiet*|*--container=*--project=*|*--container=*--region=*) exit 2 ;; esac
echo "$*" >> journal
serving=$(cat "$4" 2>/dev/null || echo "$4-1")
case "$*" in
  "run services describe "*) printf '{"status":{"traffic":[{"revisionName":"%s","percent":100}]}}' "$serving" ;;
  "compute instances describe "*) echo "$OLD" ;;
  *"$FAIL"*) exit 1 ;;
  *--to-latest*) echo "$4-2" > "$4" ;;
  *--to-revisions=*)
    for a; do [[ $a != --to-revisions=* ]] || { a=${a#*=}; echo "${a%=*}" > "$4"; }; done
    [[ $* != *"$LATE"* ]] ;;
esac
'''
# The app answers as it should, or never, or only once the services have moved back.
CURL = r'''#!/bin/bash
if [[ $APP == down ]] || { [[ $APP == new-down ]] && ! grep -q to-revisions journal; }; then echo 503; exit; fi
case ${!#} in */logga-in) echo 200 ;; */api/me) echo 401 ;; esac
'''


def deploy(tmp_path, fail="none", app="up", images=NEW, late="none"):
    for name, body in (("gcloud", GCLOUD), ("curl", CURL)):
        (tmp_path / name).write_text(body)
        (tmp_path / name).chmod(0o755)
    (tmp_path / "journal").touch()
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "PROJECT": "demo", "APP_URL": "https://estim.example",
           "GITHUB_OUTPUT": str(tmp_path / "output"), "OLD": f"{IMAGES}/consumer@sha256:old", "FAIL": fail, "APP": app,
           "LATE": late}
    result = subprocess.run(["/bin/bash", str(SCRIPT), *images], cwd=tmp_path, env=env, capture_output=True,
                            text=True, timeout=10)
    calls = [re.sub(r" --(project|region|zone)=\S+| --quiet", "", line)
             for line in (tmp_path / "journal").read_text().splitlines() if " describe " not in line]
    output = tmp_path / "output"
    return result.returncode, calls, output.read_text() if output.exists() else ""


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


BACK = [*(f"run services update-traffic {s} --to-revisions={s}-1=100"
          for s in ("estim-parts-dev", "ai-gateway-dev", "estim-wake-dev", "estim-dev")),
        f"compute instances add-metadata estim-dev-consumer --metadata=consumer-image={IMAGES}/consumer@sha256:old"]


@pytest.mark.parametrize(("fail", "app", "tried", "said"), [
    ("--image=" + GATEWAY, "up", 3, "Cloud Run did not serve gateway@sha256:gateway on ai-gateway-dev, so every"
     " service is back on the revision that served before and the reader on its image, and the app answers again."),
    ("--image=" + APP, "up", 8, "Cloud Run did not serve app@sha256:app on estim-dev, so every service is back"),
    ("none", "new-down", 9, "the app did not answer 200 on /logga-in and 401 on /api/me, so every service is back"),
    ("none", "down", 9, "but the app still does not answer: Finland needs a look now."),
    ("to-revisions=ai-gateway-dev", "new-down", 9, "and moving back failed on ai-gateway-dev: Finland needs a look"),
])
def test_a_failure_moves_every_service_and_the_reader_back_and_says_whether_the_app_answers(
        tmp_path, fail, app, tried, said):
    code, calls, output = deploy(tmp_path, fail, app)
    assert code == 1 and calls[tried:] == BACK
    assert output.startswith("why=") and said in output and output.count("\n") == 1


def test_traffic_that_moved_back_counts_even_when_gcloud_says_it_failed(tmp_path):
    code, calls, output = deploy(tmp_path, "--image=" + APP, late="to-revisions=estim-dev")
    assert code == 1 and calls[8:] == BACK and "the app answers again." in output


def test_an_image_from_elsewhere_changes_nothing(tmp_path):
    code, calls, output = deploy(tmp_path, images=[APP, PARTS, "docker.io/library/busybox@sha256:bad", CONSUMER])
    assert (code, calls) == (1, []) and "busybox@sha256:bad is not an image of estim by digest" in output
