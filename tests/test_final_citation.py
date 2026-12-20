"""The finalized post adds a checked quote absent from both preview lists."""
import io
import json

import pytest
from PIL import Image
from test_jobs import status, submit
from test_managed_reader import answer, documents, model_step
from test_membership import firm, member
from test_private_upload import grant, intent, send, start
from test_workers import a4_pdf

from ai_gateway import fake
from tools.managed_reader import SyntheticGateway, read

pytest_plugins = ("test_private_upload",)
NOTE = "Villkor arbetet i hus ett"


def with_post_citation(body):
    name = model_step(body)
    code, result = answer(body)
    part = result["candidates"][0]["content"]["parts"][0]
    if name == "frame":
        frame = json.loads(part["text"])
        frame["pages"]["sections"][0]["pages"][0]["p"] = [1, 2]
        part["text"] = json.dumps(frame)
    if name == "posts-1":
        post = json.loads(part["text"])
        post["posts"][0]["refs"].append(dict(d="D1", p=2, line=1, endLine=1, q=NOTE))
        part["text"] = json.dumps(post)
    return code, result


def test_final_only_citation_survives_scratch_cleanup(owner, site, google, bucket, deliver):
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "reader")
    grant(owner, company, pid)
    docs = documents()
    docs[0] = a4_pdf([["Installera 1 uttag", "Angebud", "Pris kr"], [NOTE]])
    upload = start(user, company, intent(*docs))
    for i, data in enumerate(docs):
        assert send(user, upload, data, i) == 204
    url = submit(user, upload)
    assert deliver() and deliver(read, SyntheticGateway(fake.Cloud(with_post_citation)))
    final = status(user, url + "?preview=latest")
    assert final["state"] == "completed"
    [(bundle,)] = owner.execute("SELECT bundle FROM reading_results").fetchall()
    post = next(p for p in bundle["posts"] if p["nr"] == "1.1")
    assert any(r["d"] == "D1" and r["p"] == 2 and r["q"] == NOTE for r in post["refs"])
    preview = final["preview"]
    assert not any(r["d"] == "D1" and r["p"] == 2
                   for row in preview["rows"] + preview.get("tallies", []) for r in row["refs"])
    page = url + "/preview/page?attempt=" + preview["attempt"] + "&d=D1&p=2"
    assert user("GET", page)[0] == 403
    result = status(user, url + "/review")
    source, = [r for r in result["sources"] if r["d"] == "D1" and r["p"] == 2]
    assert source["q"] == NOTE and source["line"] == source["endLine"] == 1
    page = url + "/review/page?attempt=" + result["attempt"] + "&d=D1&p=2"
    code, headers, image = user("GET", page)
    assert code == 200 and image[8:12] == b"WEBP" and headers["Cache-Control"] == "no-store"
    picture = Image.open(io.BytesIO(image)).convert("L")
    ink = picture.point([255 * (v < 128) for v in range(256)]).getbbox()
    [(x, y, w, h)] = source["boxes"]
    sx, sy = picture.width / 100, picture.height / 100
    assert (x * sx, y * sy, (x + w) * sx, (y + h) * sy) == pytest.approx(ink, abs=1)
    assert user("GET", page[:-1] + "3")[0] == 403
    _, other = member(owner, google, site[0], firm(owner), "other")
    assert other("GET", page)[0] == 403
    assert result["blocked"]
    assert user("POST", url + "/review/approve", {"revision": result["revision"]})[0] == 409
