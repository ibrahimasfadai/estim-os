"""Run the rendered boot commands with a local journal, failed Secret Manager reads and the deploy's consumer image."""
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
    for name in ("project", "number", "environment", "managed_limit", "registry", "proxy", "connection"):
        script = script.replace("${" + name + "}", "demo-" + name)
    return script.replace("/run/", "./run/")


STANDINS = r'''
install() { mkdir -p "${!#}"; }
chgrp() { :; }
curl() {
  [[ ${!#} == */instance/attributes/consumer-image ]] || return 1
  if [[ $OUTAGE == tag ]]; then echo demo-registry/demo-project/estim/consumer:latest; return 0; fi
  echo demo-registry/demo-project/estim/consumer@sha256:feed
}
docker() {
  [[ $1 == pull ]] || return 1
  echo "pull $2"
  if [[ $OUTAGE == registry ]]; then return 1; fi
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
    (7, "temporary"), (100, "denied"), (0, "empty"), (0, "docker"), (0, "registry"), (0, "tag"),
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
            assert "pull demo-registry/demo-project/estim/consumer@sha256:feed" in result.stdout
            return
        assert starts == 0 and not (tmp_path / "run/estim/secrets").exists()
        assert "bootstrap failed" in result.stderr
        assert "partial" not in result.stderr
    assert outage != "temporary"


def test_only_deliberate_idle_exit_on_live_development_vm_requests_shutdown(tmp_path):
    units = tmp_path / "run/systemd/system"
    units.mkdir(parents=True)
    env = tmp_path / "standins"
    env.write_text(STANDINS)
    # No real power controls or docker on PATH. Use only a temporary command journal.
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("grep", "mkdir", "cat"):
        (tools / name).symlink_to("/usr/bin/" + name if name == "grep" else "/bin/" + name)
    settings = {"PATH": str(tools), "BASH_ENV": str(env), "IMAGE": "demo-consumer"}
    subprocess.run(["/bin/bash"], input=render().replace("demo-environment", "development"), env=settings,
                   cwd=tmp_path, check=True, text=True, timeout=5)
    unit = configparser.ConfigParser(interpolation=None)
    unit.read(units / "estim-consumer.service")
    service = unit["Service"]
    command = shlex.split(service["ExecStart"].replace("\\\n", " "))[:2]
    assert command == ["/bin/bash", "./run/estim/launch"]
    assert service["Restart"] == "always" and service["RestartPreventExitStatus"] == "42"
    env.write_text(r'''
cat() { echo boot-id; }
curl() { echo "$*"; }
docker() { echo "$MARK"; return "$EXIT"; }
systemctl() { echo "$*"; [[ "$*" != "$FAIL" ]]; }
''')

    def attempt(code="42", marker="estim-consumer-idle", fail=""):
        return subprocess.run([*command, "docker"], cwd=tmp_path,
                              env={**settings, "MARK": marker, "EXIT": code, "FAIL": fail},
                              capture_output=True, text=True, timeout=5)

    request = "--no-block poweroff"
    stopped = attempt()
    assert "--data demo-consumer boot-id" in stopped.stdout and "/guest-attributes/estim/idle" in stopped.stdout
    assert stopped.returncode == 42 and stopped.stdout.splitlines().count(request) == 1
    assert attempt(fail=request).returncode != 42
    for result in (attempt("137"), attempt("0"), attempt("1"), attempt(marker=""),
                   attempt(fail="is-active --quiet docker.service"),
                   attempt(fail="is-active --quiet estim-consumer.service"),
                   attempt(fail="is-enabled --quiet estim-consumer.service")):
        assert result.returncode != 42 and request not in result.stdout
    runtime = tmp_path / "run/estim/runtime"
    for value in ("ENVIRONMENT=development", "ENVIRONMENT=production\nESTIM_ON_DEMAND=1"):
        runtime.write_text(value + "\n")
        result = attempt()
        assert result.returncode != 42 and request not in result.stdout
