"""Run the rendered boot commands with a local journal and failed Secret Manager reads."""
import configparser
import shlex
import subprocess
from pathlib import Path

import pytest

MANAGED = Path(__file__).resolve().parents[1] / "deploy/managed"
SECRETS = {"AI_GATEWAY_TOKEN": "gateway-token", "DATABASE_URL": "consumer-database-url", "PARTS_TOKEN": "parts-token"}


def render():
    template = (MANAGED / "infra/reader.sh.tftpl").read_text()
    before, loop = template.split("%{ for name, id in secrets ~}")
    body, after = loop.split("%{ endfor ~}")
    reads = "".join(body.replace("${name}", name).replace("${id}", key).replace("${versions[id]}", "2")
                    for name, key in SECRETS.items())
    script = (before + reads + after).replace("${unit}", (MANAGED / "estim-consumer.service").read_text())
    for name in ("project", "number", "environment", "registry", "consumer", "proxy", "connection"):
        script = script.replace("${" + name + "}", "demo-" + name)
    return script.replace("/run/", "./run/")


STANDINS = r'''
install() { mkdir -p "${!#}"; }
chgrp() { :; }
docker() {
  [[ $1 == pull ]] || return 1
  echo "pull $2"
  [[ $OUTAGE != registry ]]
}
systemctl() {
  echo "systemctl $*"
  if [[ $* == "start docker.service" && $OUTAGE == docker ]]; then return 1; fi
  if [[ $* == *estim-consumer.service ]]; then
    [[ $* == "enable --runtime --now estim-consumer.service" ]] || exit 97
    grep -qx 'WantedBy=docker.service' ./run/systemd/system/estim-consumer.service || exit 98
    for name in AI_GATEWAY_TOKEN DATABASE_URL PARTS_TOKEN; do
      [[ $(cat "./run/estim/secrets/$name") == "ready-$name" ]] || exit 99
    done
  fi
}
gcloud() {
  [[ $1 == secrets ]] || return 0
  file=${!#}
  file=${file#--out-file=}
  name=${file##*/}
  if [[ $name == PARTS_TOKEN ]]; then
    echo read >> "reads"
    if (( $(wc -l < "reads") <= FAILURES )); then
      printf partial > "$file"
      return 1
    fi
    if [[ $OUTAGE == empty ]]; then : > "$file"; return 0; fi
  fi
  printf "ready-%s" "$name" > "$file"
}
'''


@pytest.mark.parametrize(("failures", "outage"), [
    (7, "temporary"), (100, "denied"), (0, "empty"), (0, "docker"), (0, "registry"),
])
def test_boot_waits_for_every_secret_and_recovers_without_a_reboot(tmp_path, failures, outage):
    units = tmp_path / "run/systemd/system"
    units.mkdir(parents=True)
    env = tmp_path / "standins"
    env.write_text(STANDINS)
    boot = tmp_path / "boot"
    boot.write_text(render())

    def run(command):
        settings = {"PATH": "/usr/bin:/bin", "BASH_ENV": str(env), "FAILURES": str(failures), "OUTAGE": outage}
        return subprocess.run(command, cwd=tmp_path, env=settings, text=True, capture_output=True, timeout=5)

    startup = run(["/bin/bash", str(boot)])
    assert startup.returncode == 0, (startup.stdout, startup.stderr)
    assert "estim-consumer.service" not in startup.stdout
    assert "start --no-block estim-bootstrap.service" in startup.stdout
    unit = configparser.ConfigParser()
    unit.read(units / "estim-bootstrap.service")
    service = unit["Service"]
    assert service["Restart"] == "on-failure" and unit["Unit"]["StartLimitIntervalSec"] == "0"
    assert 30 <= int(service["RestartSec"]) <= 300

    # Advance systemd's restart clock only on failure. Never retry a successful service.
    for attempt in range(1, 10):
        result = run(shlex.split(service["ExecStart"]))
        starts = result.stdout.count("estim-consumer.service")
        if result.returncode == 0:
            assert outage == "temporary" and attempt == 8 and starts == 1
            assert result.stdout.count("pull demo-") == 2
            return
        assert starts == 0 and not (tmp_path / "run/estim/secrets").exists()
        assert "bootstrap failed" in result.stderr
        assert "partial" not in result.stderr
    assert outage != "temporary"
