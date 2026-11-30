"""Self-check : python test_app.py (dans le conteneur : docker exec papiers python test_app.py)."""

import os
import tempfile
from datetime import date

os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ["MEMBERS"] = "Alice,Bob"
from fastapi.testclient import TestClient  # noqa: E402

import app  # noqa: E402

c = TestClient(app.app)
t = date(2026, 1, 1)
assert app.status(None, t) == "none"
assert app.status("2025-12-31", t) == "expired"
assert app.status("2026-03-01", t) == "soon"
assert app.status("2027-01-01", t) == "ok"

r = c.post("/api/members/Alice/documents", data={"type": "Carte de mutuelle", "expires": "2030-12-31", "note": "n° 42"},
           files=[("files", ("recto.jpg", b"img1")), ("files", ("verso.pdf", b"pdf2"))])
assert r.status_code == 201, r.text
doc = r.json()
assert doc["files"] == [f"carte-de-mutuelle-{doc['id']}-1.jpg", f"carte-de-mutuelle-{doc['id']}-2.pdf"]
assert c.get(f"/files/Alice/{doc['files'][0]}").content == b"img1"
assert c.get("/files/Alice/..%2Fdocuments.json").status_code == 404
assert c.post("/api/members/Inconnu/documents", data={"type": "x"}, files=[("files", ("a.pdf", b"x"))]).status_code == 404
assert c.post("/api/members/Alice/documents", data={"type": "x"}, files=[("files", ("a.exe", b"x"))]).status_code == 422
assert c.post("/api/members/Alice/documents", data={"type": "x", "expires": "31/12"}, files=[("files", ("a.pdf", b"x"))]).status_code == 422
assert c.patch(f"/api/members/Alice/documents/{doc['id']}", data={"type": "Mutuelle", "expires": ""}).json()["status"] == "none"
assert [d["type"] for d in c.get("/api/documents").json()["documents"]] == ["Mutuelle"]
r = c.patch(f"/api/members/Alice/documents/{doc['id']}", data={"type": "Mutuelle"}, files=[("files", ("neuve.png", b"img3"))])
new = r.json()["files"]
assert len(new) == 1 and new[0].endswith(".png") and c.get(f"/files/Alice/{new[0]}").content == b"img3"
assert c.get(f"/files/Alice/{doc['files'][0]}").status_code == 404 and (app.TRASH / "Alice" / doc["files"][0]).exists()
doc["files"] = new
assert c.delete(f"/api/members/Alice/documents/{doc['id']}").status_code == 204
assert c.get("/api/documents").json()["documents"] == []
assert (app.TRASH / "Alice" / doc["files"][0]).exists()
r = c.get("/")
assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
print("OK")
