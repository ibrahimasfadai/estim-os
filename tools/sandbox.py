"""Read a tender with the live reader alone: no database, API, gateway or network.

.venv/bin/python tools/sandbox.py <tender folder, or a stored run folder> <new run folder>

A stored run folder gives its intake and none of its answers. The model is a stand-in that knows the invented tender in
tests/tender and stops the reading of any other. To ask another model, call read_tender in pipeline/run.py with your own
Direct. The same command again goes on where a reading stopped."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_gateway import fake
from pipeline import data_dir
from pipeline.intake import guard
from pipeline.read import Direct, Stop
from pipeline.run import read_tender, second_build, take_intake


def standin(step, retry, segment, route, model, body, files) -> bytes:
    if route == "decisions":
        return json.dumps({"probabilities": dict.fromkeys(body["questions"], 0.0),
                           "usage": {"prompt": 1, "cached": 0, "output": 0, "thoughts": 0}}).encode()
    status, answer = fake.stored(body)
    if status != 200:
        raise Stop("request", "the stand-in has answers to the invented tender alone")
    return json.dumps(answer).encode()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path)
    parser.add_argument("run", type=Path)
    a = parser.parse_args()
    tender = take_intake(a.source, a.run) if (a.source / "intake.json").is_file() else a.source
    guard(tender, data_dir() / "MANIFEST.json")
    try:
        read_tender(tender, a.run, Direct(prepare=standin, balance=bytes, save_cut=lambda *_: None,
                                          checkpoint=lambda: None))
    except Stop as stop:
        raise SystemExit(f"stopped: {stop}") from None
    if found := second_build(a.run):
        raise SystemExit(f"the second build {found}")


if __name__ == "__main__":
    main()
