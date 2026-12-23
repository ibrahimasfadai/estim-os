"""Backup and restore of managed tenders on disposable databases: the mirror, then tools/recover.py."""
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from typing import LiteralString, cast
from uuid import uuid4

import psycopg
import pytest
from client import Client
from psycopg import sql
from standin_identity import PROJECT
from test_managed_service import action, status, workbook
from test_membership import ROOT, assign, firm, member, replica, sign_in

from api import backup, recovery
from tools import originals

pytest_plugins = ("test_managed_service",)


@contextmanager
def fresh(cluster):
    name = "restore_" + uuid4().hex
    with psycopg.connect(cluster, user="postgres", autocommit=True) as db:
        db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    with psycopg.connect(cluster, user="postgres", dbname=name, autocommit=True) as db:
        for path in ("api/schema.sql", "deploy/managed/services.sql"):
            db.execute(cast(LiteralString, (ROOT / path).read_text()))
    yield name


def recover(owner, *args, expected=0):
    done = subprocess.run([sys.executable, "-I", ROOT / "tools/recover.py", *args, "--socket", owner.info.host,
                           "--current", owner.info.dbname], capture_output=True, env={"PATH": os.environ["PATH"]})
    assert done.returncode == expected, done.stderr
    return json.loads(done.stderr if expected == 1 else done.stdout)


def test_a_restored_backup_opens_the_approved_estimate_for_those_who_still_have_access(review, owner, site, google,
                                                                                      cluster, tmp_path, monkeypatch):
    user, url = review
    slug = url.split("/")[3]
    code, _, data = action(user, url, "correct", status(user, url), nr="1.1", quantity=4)
    assert code == 200 and action(user, url, "export", json.loads(data))[0] == 200
    before = status(user, url)
    company = next(p for p in status(user, "/api/projects") if p["id"] == slug)["firm"]
    gone, former = member(owner, google, site[0], company, "former")
    assign(owner, company, slug, gone, "viewer")
    assert former("GET", url)[0] == 200
    source, archive, output = (tmp_path / name for name in ("source", "archive", "output"))
    source.mkdir()
    monkeypatch.setattr(originals, "Google", lambda *_: google.google())
    mirrored = originals.mirror(owner, PROJECT, source / "objects")
    assert mirrored["projects"] == 1 and mirrored["versions"] == 3
    made = recover(owner, "backup", source, "--output", archive)
    assert made["projects"] == 1 and made["versions"] == 3
    owner.execute("DELETE FROM memberships WHERE person=%s", (gone,))
    with fresh(cluster) as target:
        restored = recover(owner, "restore", archive, "--digest", made["digest"], "--target", target,
                           "--output", output)
        assert (restored["projects"], restored["versions"], restored["held"]) == (1, 3, 0)
        assert backup.files(output / "objects") == backup.files(source / "objects")
        with replica(cluster + " dbname=" + target, tmp_path / "cold") as port:
            assert Client(port, user.cookie, headers=user.headers)("GET", url)[0] == 401
            people = {name: google.account(name + "@example.test")["password"] for name in ("owner", "former")}
            entered = {name: sign_in(port, {"email": name + "@example.test", "password": password})
                       for name, password in people.items()}
            assert entered["former"][0] == 403
            again = entered["owner"][1]
            assert status(again, url) == before and before["approved"]
            workbook(action(again, url, "export", before), 4)
            cited = before["sources"][0]
            assert again("GET", f"/b/{slug}/pages/{cited['d']}-{cited['p']}.webp")[2][:4] == b"RIFF"


def test_a_tender_that_is_not_managed_stops_the_backup_and_a_deleted_one_is_left_out(owner, tmp_path):
    slug, = owner.execute("INSERT INTO tenders (firm, name) VALUES (%s,'Demo') RETURNING id", (firm(owner),)).fetchone()
    with pytest.raises(backup.RecoveryError, match="not managed"):
        originals.mirror(owner, PROJECT, tmp_path / "objects")
    alert = recover(owner, "backup", tmp_path, "--output", tmp_path / "archive", expected=1)
    assert "not managed" in alert["alert"]
    assert not (tmp_path / "objects").exists() and not (tmp_path / "archive").exists()
    owner.execute("INSERT INTO recovery_exclusions(firm,tender) SELECT firm,id FROM tenders WHERE id=%s", (slug,))
    assert recovery.capture(owner, tmp_path, tmp_path / "archive")["projects"] == 0
