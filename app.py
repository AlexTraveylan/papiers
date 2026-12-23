"""Papiers : les documents administratifs de la famille, rangés dans un dossier par personne."""

import json
import os
import re
import secrets
import shutil
import threading
import unicodedata
from datetime import date, datetime
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

DATA = Path(os.environ.get("DATA_DIR", "data"))
MEMBERS = [m.strip() for m in os.environ.get("MEMBERS", "Alice,Bob").split(",") if m.strip()]
SOON_DAYS = int(os.environ.get("SOON_DAYS", "90"))
CODES = DATA / "codes.json"
ALLOWED_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif"}
TRASH = DATA / ".corbeille"
lock = threading.Lock()  # sync endpoints run in a threadpool: serialize index read-modify-write

app = FastAPI(title="Papiers")


@app.middleware("http")
async def revalidate(request, call_next):
    # Without it, the iPhone home-screen app keeps an old index.html after an update.
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


def status(expires: str | None, today: date | None = None) -> str:
    if not expires:
        return "none"
    left = (date.fromisoformat(expires) - (today or date.today())).days
    if left < 0:
        return "expired"
    return "soon" if left <= SOON_DAYS else "ok"


def slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "document"


def folder(member: str) -> Path:
    if member not in MEMBERS:
        raise HTTPException(404, "Membre inconnu")
    path = DATA / member
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_json(path: Path, default):
    return json.loads(path.read_text("utf-8")) if path.exists() else default


def write_json(path: Path, value) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), "utf-8")
    os.replace(tmp, path)


def load(member: str) -> list[dict]:
    return read_json(folder(member) / "documents.json", [])


def save(member: str, docs: list[dict]) -> None:
    write_json(folder(member) / "documents.json", docs)


def check_date(value: str, message: str) -> None:
    try:
        date.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, message) from None


def clean(type_: str, expires: str, note: str) -> dict:
    type_, note, expires = type_.strip(), note.strip(), expires.strip()
    if not type_ or len(type_) > 80:
        raise HTTPException(422, "Type de document manquant ou trop long")
    if len(note) > 500:
        raise HTTPException(422, "Note trop longue")
    if expires:
        check_date(expires, "Date d'expiration invalide")
    return {"type": type_, "expires": expires or None, "note": note}


def clean_code(name: str, code: str) -> dict:
    name, code = name.strip(), code.strip()
    if not name or not code or len(name) > 80 or len(code) > 80:
        raise HTTPException(422, "Lieu ou code manquant ou trop long")
    return {"name": name, "code": code}


def write_files(base: Path, type_: str, files: list[UploadFile], tag: str) -> list[str]:
    exts = [Path(f.filename or "").suffix.lower() for f in files]
    if not files or any(ext not in ALLOWED_EXT for ext in exts):
        raise HTTPException(422, "Formats acceptés : PDF, JPG, PNG, WEBP, HEIC")
    names = []
    try:
        for n, (upload, ext) in enumerate(zip(files, exts), start=1):
            name = f"{slug(type_)}-{tag}{f'-{n}' if len(files) > 1 else ''}{ext}"
            with open(base / name, "wb") as out:
                shutil.copyfileobj(upload.file, out)
            names.append(name)
    except Exception:
        for name in names:
            (base / name).unlink(missing_ok=True)
        raise
    return names


def to_trash(member: str, names: list[str]) -> Path:
    # Moved to a trash folder rather than deleted: recoverable by hand if removed by mistake.
    trash = TRASH / member
    trash.mkdir(parents=True, exist_ok=True)
    for name in names:
        src = folder(member) / name
        if src.exists():
            shutil.move(src, trash / name)
    return trash


def find(docs: list[dict], doc_id: str) -> dict:
    for doc in docs:
        if doc["id"] == doc_id:
            return doc
    raise HTTPException(404, "Introuvable")


@app.get("/api/documents")
def list_documents():
    docs = [
        {**doc, "member": member, "status": status(doc.get("expires"))} for member in MEMBERS for doc in load(member)
    ]
    infos = {member: read_json(folder(member) / "infos.json", {}) for member in MEMBERS}
    return {
        "members": MEMBERS,
        "soon_days": SOON_DAYS,
        "documents": docs,
        "infos": infos,
        "codes": read_json(CODES, []),
    }


@app.post("/api/members/{member}/documents", status_code=201)
def add_document(
    member: str,
    files: list[UploadFile] = File(...),
    type: str = Form(...),
    expires: str = Form(""),
    note: str = Form(""),
):
    meta = clean(type, expires, note)
    doc_id = secrets.token_hex(3)
    names = write_files(folder(member), meta["type"], files, doc_id)
    doc = {"id": doc_id, **meta, "files": names, "added": datetime.now().isoformat(timespec="seconds")}
    with lock:
        save(member, [*load(member), doc])
    return {**doc, "member": member, "status": status(doc["expires"])}


@app.patch("/api/members/{member}/documents/{doc_id}")
def edit_document(
    member: str,
    doc_id: str,
    type: str = Form(...),
    expires: str = Form(""),
    note: str = Form(""),
    files: list[UploadFile] | None = File(None),  # given = replaces all current files
):
    meta = clean(type, expires, note)
    with lock:
        docs = load(member)
        doc = find(docs, doc_id)
        old = doc["files"]
        if files:  # fresh tag: new names, so browsers don't show the cached old image
            doc["files"] = write_files(folder(member), meta["type"], files, secrets.token_hex(3))
        doc.update(meta)
        save(member, docs)
        if files:
            to_trash(member, old)
    return {**doc, "member": member, "status": status(doc["expires"])}


@app.delete("/api/members/{member}/documents/{doc_id}", status_code=204)
def delete_document(member: str, doc_id: str):
    with lock:
        docs = load(member)
        doc = find(docs, doc_id)
        trash = to_trash(member, doc["files"])
        (trash / f"{doc_id}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), "utf-8")
        save(member, [d for d in docs if d["id"] != doc_id])


@app.put("/api/members/{member}/infos")
def edit_infos(
    member: str,
    nom: str = Form(""),
    prenom: str = Form(""),
    naissance: str = Form(""),
    telephone: str = Form(""),
    adresse: str = Form(""),
    email: str = Form(""),
):
    infos = {
        "nom": nom,
        "prenom": prenom,
        "naissance": naissance,
        "telephone": telephone,
        "adresse": adresse,
        "email": email,
    }
    infos = {key: value.strip() for key, value in infos.items()}
    if any(len(value) > 200 for value in infos.values()):
        raise HTTPException(422, "Texte trop long")
    if infos["naissance"]:
        check_date(infos["naissance"], "Date de naissance invalide")
    with lock:
        write_json(folder(member) / "infos.json", infos)
    return infos


@app.post("/api/codes", status_code=201)
def add_code(name: str = Form(...), code: str = Form(...)):
    entry = {"id": secrets.token_hex(3), **clean_code(name, code)}
    with lock:
        write_json(CODES, [*read_json(CODES, []), entry])
    return entry


@app.patch("/api/codes/{code_id}")
def edit_code(code_id: str, name: str = Form(...), code: str = Form(...)):
    values = clean_code(name, code)
    with lock:
        codes = read_json(CODES, [])
        entry = find(codes, code_id)
        entry.update(values)
        write_json(CODES, codes)
    return entry


@app.delete("/api/codes/{code_id}", status_code=204)
def delete_code(code_id: str):
    with lock:
        codes = read_json(CODES, [])
        entry = find(codes, code_id)
        trash = TRASH / "codes"
        trash.mkdir(parents=True, exist_ok=True)
        write_json(trash / f"{code_id}.json", entry)
        write_json(CODES, [c for c in codes if c["id"] != code_id])


@app.get("/files/{member}/{name}")
def get_file(member: str, name: str):
    # Only names listed in the index are served, which rules out path traversal.
    if not any(name in doc["files"] for doc in load(member)):
        raise HTTPException(404, "Fichier introuvable")
    return FileResponse(folder(member) / name, content_disposition_type="inline", filename=name)


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")
