"""One real managed reading, synthetic material obligations, no remote requests."""
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor

import openpyxl
import pytest
from client import Client
from test_final_citation import NOTE, with_post_citation
from test_jobs import status, submit
from test_managed_reader import model_step
from test_membership import assign, firm, member, replica
from test_private_upload import grant, intent, send, start
from test_workers import a4_pdf

from ai_gateway import fake
from tools.managed_reader import SyntheticGateway, read

pytest_plugins = ("test_private_upload",)


def documents():
    return [a4_pdf([["Leverera och montera 1 uttag", "Angebud", "Pris kr"], [NOTE]]),
            a4_pdf([["Leverera och montera 2 uttag", "Angebud", "Pris kr"]])]


def supply(body):
    step = model_step(body)
    code, result = with_post_citation(body)
    part = result["candidates"][0]["content"]["parts"][0]
    value = json.loads(part["text"].replace("Installera", "Leverera och montera"))
    if step == "list-1":
        value["tallies"] = []
        for row in value["krav"]:
            row.update(cat="material", text=row["refs"][0]["q"])
    if step.startswith("posts-"):
        value["products"][0]["materialIds"] = ["K" + step[-1]]
    part["text"] = json.dumps(value)
    return code, result


def submitted(owner, site, google, name="owner"):
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, name)
    grant(owner, company, pid)
    docs = documents()
    upload = start(user, company, intent(*docs))
    for i, data in enumerate(docs):
        assert send(user, upload, data, i) == 204
    return company, user, submit(user, upload)


@pytest.fixture
def ready(owner, site, google, bucket, deliver):
    company, user, url = submitted(owner, site, google)
    assert deliver()
    assert user("GET", url + "/review")[0] == 404
    assert deliver(read, SyntheticGateway(fake.Cloud(supply)))
    assert status(user, url)["state"] == "completed"
    return company, user, url + "/review"


def action(user, url, kind, review, **fields):
    return user("POST", url + "/" + kind, {"revision": review["revision"], **fields})


def workbook(reply, quantity):
    code, headers, body = reply
    assert code == 200 and headers["Cache-Control"] == "no-store"
    assert "attachment" in headers["Content-Disposition"]
    book = openpyxl.load_workbook(io.BytesIO(body), data_only=True)
    rows = list(book["Kalkyl"].values)
    assert book["Kalkyl"].freeze_panes == "C2"
    assert book["Källor"]["D2"].alignment.wrap_text
    assert book["Kalkyl"]["F2"].data_type == "n"
    assert rows[1][2:6] == (quantity, "st", 2, quantity * 2)
    assert rows[-1][5] == quantity * 2 + 4
    assert list(book["Inköp"].values)[1][2:4] == (quantity, "st")
    approval = list(book["Historik"].values)[-1]
    assert approval[2] == "Godkänd" and rows[-1][6] == f"Version {approval[6]}"


def test_reopen_and_recalculate_on_an_independent_instance(ready, cluster, tmp_path):
    _, user, url = ready
    initial = status(user, url)
    assert not initial["blocked"] and initial["hours"] == 6 and not initial["approved"]
    assert action(user, url, "export", initial)[0] == 409
    current = initial
    (tmp_path / "runs").mkdir()
    with replica(cluster, tmp_path) as port:
        other = Client(port, user.cookie, headers=user.headers)
        for q in (4, 8, 3):
            start_time = time.perf_counter()
            code, _, data = action(other, url, "correct", current, nr="1.1", quantity=q)
            updated = json.loads(data)
            print(f"correct + recalculate {1000 * (time.perf_counter() - start_time):.2f} ms")
            assert code == 200 and updated["hours"] == 2 * q + 4
            assert updated["products"][0]["q"] == q
            assert not updated["approved"] and updated == status(user, url)
            assert action(user, url, "approve", current)[0] == 409
            assert action(user, url, "export", current)[0] == 409
            assert action(user, url, "export", updated)[0] == 409
            assert action(user, url, "approve", updated)[0] == 200
            current = status(other, url)
            assert current["approved"] and current["revision"] == updated["revision"]
            workbook(action(other, url, "export", current), q)
    assert status(user, url) == current
    assert [(e["before"], e["quantity"]) for e in current["history"] if e["nr"]] == [(1, 4), (4, 8), (8, 3)]


def colleagues(owner, site, google, company, url):
    clients = []
    for role in ("editor", "viewer"):
        pid, client = member(owner, google, site[0], company, role)
        assign(owner, company, url.split("/")[3], pid, role)
        clients.append(client)
    return clients


def test_review_browser(ready, site, owner, google, tmp_path):
    import os
    import subprocess
    from pathlib import Path

    if not os.getenv("ESTIM_TEST_BROWSER"):
        pytest.skip("set ESTIM_TEST_BROWSER=1 to run Chromium on the local fixtures")
    company, user, url = ready
    colleagues(owner, site, google, company, url)
    member(owner, google, site[0], firm(owner), "stranger")
    app = Path(__file__).resolve().parents[1] / "app"
    subprocess.run(["node_modules/.bin/vite", "build", "--outDir", tmp_path / "app"],
                   env={**os.environ, "VITE_ESTIM_API": "/"}, cwd=app, check=True, stdout=subprocess.DEVNULL)
    output = Path(os.getenv("ESTIM_REVIEW_PROOF") or tmp_path)
    config = {"baseURL": user.origin, "slug": url.split("/")[3], "note": NOTE,
              "accounts": {name: google.account(name + "@example.test")["password"]
                           for name in ("owner", "editor", "viewer", "stranger")},
              "output": str(output), "proof": os.getenv("ESTIM_REVIEW_PROOF")}
    subprocess.run(["node", "e2e-live/managed-review.mjs"], cwd=app, input=json.dumps(config), text=True,
                   check=True, timeout=90)
    for count in (4, 7):
        book = openpyxl.load_workbook(output / f"{count}.xlsx", data_only=True)
        assert book["Kalkyl"]["F4"].value == count * 2 + 4
        assert book["Inköp"]["C2"].value == count
        assert NOTE in [c.value for c in book["Källor"]["D"]]


def test_access_is_scoped_to_the_current_account_tender_and_action(ready, site, owner, google, bucket, deliver):
    company, user, url = ready
    editor, viewer = colleagues(owner, site, google, company, url)
    initial = status(editor, url)
    assert initial["role"] == "editor" and status(viewer, url)["role"] == "viewer"
    page = url + "/page?attempt=" + initial["attempt"] + "&d=D1&p=2"
    assert viewer("GET", page)[0] == 200
    assert editor("GET", page.replace(initial["attempt"], "old"))[0] == 403
    assert action(editor, url, "approve", initial)[0] == 403
    assert action(user, url, "approve", initial)[0] == 200
    workbook(action(editor, url, "export", initial), 1)
    for endpoint in ("approve", "correct", "export"):
        assert action(viewer, url, endpoint, initial)[0] == 403

    _, stranger, foreign = submitted(owner, site, google, "stranger")
    other_url = foreign + "/review"
    assert deliver() and deliver(read, SyntheticGateway(fake.Cloud(supply)))
    assert status(stranger, other_url)["revision"] != initial["revision"]
    assert action(stranger, other_url, "approve", initial)[0] == 409
    _, colleague = member(owner, google, site[0], company, "colleague", "admin")
    switched = Client(site[0], viewer.cookie, headers=user.headers)
    no_tab = Client(site[0], editor.cookie)
    owner.execute("DELETE FROM assignments WHERE role = 'editor'")
    for client, expected in ((stranger, 403), (colleague, 403), (switched, 401), (editor, 401)):
        assert client("GET", url)[0] == client("GET", page)[0] == expected
        for endpoint in ("approve", "correct", "export"):
            assert action(client, url, endpoint, initial)[0] == expected
    assert no_tab("GET", url)[0] == 401
    bare = Client(site[0], user.cookie)
    assert bare("GET", url)[0] == bare("GET", page)[0] == 403
    with site[1].pool.connection() as db:
        assert not db.execute("SELECT bundle FROM reading_results").fetchall()
        assert not db.execute("SELECT * FROM review_events").fetchall()
        assert not db.execute("SELECT * FROM reading_pages").fetchall()


def test_never_trust_client_totals_decisions_or_invalid_counts(ready):
    _, user, url = ready
    initial = status(user, url)
    for kind in ("correct", "approve", "export"):
        assert action(user, url, kind, initial, hours=55, approved=True, who="other", quantity=42, nr="1.1")[0] == 400
    for q in (True, None, "4", [], {}, -2, 0, 1, 1.5, 10**20, float("nan"), float("inf")):
        assert action(user, url, "correct", initial, nr="1.1", quantity=q)[0] == 400
    assert action(user, url, "correct", initial, nr="2.2", quantity=4)[0] == 400
    assert status(user, url) == initial


@pytest.mark.parametrize("site", [4], indirect=True)
def test_concurrent_changes_and_approval_cannot_overwrite_a_newer_revision(ready, site, owner, google):
    company, user, url = ready
    editor, _ = colleagues(owner, site, google, company, url)
    initial = status(user, url)
    with ThreadPoolExecutor(3) as pool:
        a = pool.submit(action, user, url, "correct", initial, nr="1.1", quantity=4)
        b = pool.submit(action, editor, url, "correct", initial, nr="1.1", quantity=6)
        c = pool.submit(action, user, url, "approve", initial)
        assert sorted([a.result()[0], b.result()[0]]) == [200, 409]
        assert c.result()[0] in (200, 409)
    current = status(user, url)
    assert not current["approved"] and current["number"] == 2 and current["hours"] in (12, 16)
    assert current["history"][-1]["nr"] == "1.1"
    assert action(user, url, "export", current)[0] == 409
    assert action(user, url, "export", initial)[0] == 409


@pytest.mark.parametrize("changed", ["page", "quote", "highlight", "version"])
def test_changed_evidence_blocks_export_and_reapproval(ready, owner, changed):
    _, user, url = ready
    initial = status(user, url)
    assert action(user, url, "approve", initial)[0] == 200
    if changed == "page":
        owner.execute("UPDATE reading_pages SET image='changed' WHERE path='D1-2.webp'")
    elif changed == "quote":
        owner.execute("""UPDATE reading_results SET bundle=jsonb_set(bundle,'{posts,0,refs,1,q}','"other"')""")
    elif changed == "highlight":
        owner.execute("""UPDATE reading_results SET sources=jsonb_set(sources,'{refs,0,boxes}', '[]')""")
    else:
        owner.execute("UPDATE file_versions SET generations=ARRAY[999]")
    assert user("GET", url)[0] == 409
    page = url + "/page?attempt=" + initial["attempt"] + "&d=D1&p=2"
    assert user("GET", page)[0] == 403
    assert action(user, url, "approve", initial)[0] == action(user, url, "export", initial)[0] == 409


def test_revoke_during_workbook_creation_sends_no_bytes(ready, owner, site, google, monkeypatch):
    from api import review

    company, user, url = ready
    editor, _ = colleagues(owner, site, google, company, url)
    initial = status(user, url)
    assert action(user, url, "approve", initial)[0] == 200
    export = review.excel

    def revoke(result):
        book = export(result)
        owner.execute("DELETE FROM assignments WHERE role='editor'")
        return book

    monkeypatch.setattr(review, "excel", revoke)
    code, _, data = action(editor, url, "export", initial)
    assert code == 403 and json.loads(data) == {"error": "access denied"}


def test_scope_and_purchase_gaps_are_not_approvable_totals(ready, owner):
    from api.review import calculate, excel

    _, user, url = ready
    [(bundle,)] = owner.execute("SELECT bundle FROM reading_results").fetchall()
    # The percentage row must follow its section, including after a change. The option never counts.
    first = bundle["posts"][0]
    bundle["posts"].extend([dict(first, nr="3.1", sec="3", outside=True),
                            dict(first, nr="4.1", sec="4", unit="%", q=None, t=0.25, pctOf={"secs": ["1"]})])
    calc = calculate(bundle, {"1.1": 6})
    assert not calc["blocked"] and calc["hours"] == (6 * 2) * 1.25 + 2 * 2
    assert calc["products"][0]["q"] == 6 and not calc["posts"][2]["included"]
    calc["posts"][0]["name"] = "=1+2"
    book = openpyxl.load_workbook(io.BytesIO(excel(status(user, url) | calc)))
    assert book["Kalkyl"]["B2"].data_type == "s" and book["Kalkyl"]["B2"].value == "=1+2"
    assert book["Kalkyl"]["F5"].value == calc["hours"]
    assert book["Kalkyl"]["C4"].value == 12 and book["Kalkyl"]["F4"].value == 3
    for changes in ({"unresolved": {"K1": "unassigned"}}, {"missingMaterials": {"1.1": ["K1"]}},
                    {"unresolvedTallies": 1}, {"assumedPurchases": 1}):
        altered = bundle | {"qualityReview": bundle["qualityReview"] | changes}
        assert calculate(altered, {"1.1": 5})["blocked"]
    for change in ({"posts": ["1.1", "2.1"]}, {"q": 2}, {"unit": "m"}, {"materialIds": []}):
        item, other = bundle["products"]
        altered = bundle | {"products": [item | change, other]}
        after = calculate(altered, {"1.1": 5})
        assert after["blocked"] and after["products"][0]["q"] is None
    assert calculate(bundle | {"products": []}, {})["blocked"]


def test_a_required_material_without_a_purchase_stays_open_after_correction(owner, site, google, bucket, deliver):
    def missing(body):
        code, result = supply(body)
        if model_step(body) == "posts-1":
            part = result["candidates"][0]["content"]["parts"][0]
            part["text"] = json.dumps(json.loads(part["text"]) | {"products": []})
        return code, result

    _, user, job = submitted(owner, site, google)
    url = job + "/review"
    assert deliver() and deliver(read, SyntheticGateway(fake.Cloud(missing)))
    initial = status(user, url)
    assert initial["blocked"]
    code, _, data = action(user, url, "correct", initial, nr="1.1", quantity=4)
    changed = json.loads(data)
    assert code == 200 and changed["blocked"] and changed["hours"] == 12
    assert action(user, url, "approve", changed)[0] == action(user, url, "export", changed)[0] == 409


@pytest.mark.parametrize("file", ["sources.json", "b/pages/D1-2.webp"])
def test_changed_final_artifact_cannot_publish(owner, site, google, bucket, deliver, file):
    def altered(tender, run, calls):
        read(tender, run, calls)
        (run / file).write_bytes(b"changed")

    _, user, job = submitted(owner, site, google)
    assert deliver() and deliver(altered, SyntheticGateway(fake.Cloud(supply)))
    assert status(user, job)["state"] == "stopped"
    assert user("GET", job + "/review")[0] == 404
    assert not owner.execute("SELECT FROM reading_results").fetchall()
    assert not owner.execute("SELECT FROM reading_pages WHERE path='D1-2.webp'").fetchall()
