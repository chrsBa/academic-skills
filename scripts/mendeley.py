#!/usr/bin/env python3
"""Minimal Mendeley REST API client for the academic-skills plugin (standard library only).

Commands:
    python mendeley.py auth
        Browser login. Stores the access token in ~/.academic-skills/mendeley_token.json.
        A login lasts about an hour; run it again when a command says the login expired.
    python mendeley.py find [--key CITATION_KEY] [--doi DOI] [--title TITLE]
        Find documents in your Mendeley library. Prints JSON.
    python mendeley.py download DOCUMENT_ID [--out-dir DIR]
        Download the document's attached PDF(s). Prints the saved paths.
    python mendeley.py add --meta PAPER.json [--pdf FILE.pdf]
        Add a paper to your library (skipped if it is already there), optionally with its PDF.
        PAPER.json: one result object from search_papers.py, or any JSON with the keys
        title, authors (list of "First Last"), year, venue, doi, arxiv, abstract, url, type.

The login uses the OAuth implicit grant: it needs only the plugin's public client ID, no secret.
Optional environment variables, to use a different Mendeley app:
    MENDELEY_CLIENT_ID      default: the plugin's app
    MENDELEY_REDIRECT_URI   default http://localhost:5000/callback
                            (must equal the redirect URL registered for the app)
"""
import argparse
import difflib
import json
import os
import re
import secrets
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

API = "https://api.mendeley.com"
AUTH_URL = API + "/oauth/authorize"
DOC_TYPE = "application/vnd.mendeley-document.1+json"
FILE_TYPE = "application/vnd.mendeley-file.1+json"
TOKEN_FILE = Path.home() / ".academic-skills" / "mendeley_token.json"
# Public client ID of the plugin's Mendeley app (not a secret; the implicit grant needs no secret).
CLIENT_ID = "28152"
DEFAULT_REDIRECT = "http://localhost:5000/callback"
# Implicit-grant tokens come without a refresh token; Mendeley access tokens last about an hour.
TOKEN_LIFETIME = 3600
# Mendeley sits behind Cloudflare, which blocks the default "Python-urllib" User-Agent (error 1010).
USER_AGENT = "academic-skills-find-citation/0.1"
EXPIRED = "Mendeley login expired (a login lasts about an hour). Run: python mendeley.py auth"


def fail(msg):
    sys.exit(f"ERROR: {msg}")


def client_id():
    return os.environ.get("MENDELEY_CLIENT_ID") or CLIENT_ID


def redirect_uri():
    return os.environ.get("MENDELEY_REDIRECT_URI") or DEFAULT_REDIRECT


# ---------------------------------------------------------------- login

def save_token(token):
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(json.dumps(token), encoding="utf-8")
    try:
        os.chmod(TOKEN_FILE, 0o600)
    except OSError:
        pass


def access_token():
    if not TOKEN_FILE.exists():
        fail("not logged in to Mendeley. Run: python mendeley.py auth")
    token = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
    if token.get("expires_at", 0) - 60 < time.time():
        fail(EXPIRED)
    return token["access_token"]


# The token comes back in the URL fragment, which the browser does not send to the server.
# This page reads it and passes it on to /token on the local server.
CALLBACK_PAGE = b"""<!doctype html><meta charset="utf-8"><title>Mendeley login</title>
<p id="m">Finishing Mendeley login...</p>
<script>
var params = location.hash.slice(1) || location.search.slice(1);
fetch("/token?" + params).then(function () {
  document.getElementById("m").textContent = "Mendeley login received. You can close this tab.";
});
</script>"""


def cmd_auth(_args):
    redirect = redirect_uri()
    parsed = urllib.parse.urlparse(redirect)
    if parsed.hostname not in ("localhost", "127.0.0.1") or not parsed.port:
        fail("MENDELEY_REDIRECT_URI must be http://localhost:<port>/<path> for the local login.")

    state = secrets.token_urlsafe(16)
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id(), "redirect_uri": redirect, "response_type": "token",
        "scope": "all", "state": state,
    })
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path == (parsed.path or "/"):
                body, ctype = CALLBACK_PAGE, "text/html; charset=utf-8"
            elif u.path == "/token":
                result.update({k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()})
                result["received"] = True
                body, ctype = b"ok", "text/plain; charset=utf-8"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = HTTPServer((parsed.hostname, parsed.port), Handler)
    print("Opening the Mendeley login in your browser. If it does not open, visit:\n" + url, flush=True)
    webbrowser.open(url)
    while "received" not in result:
        server.handle_request()
    server.server_close()

    if "error" in result:
        fail(f"login refused: {result.get('error')} {result.get('error_description', '')}")
    if result.get("state") != state:
        fail("login state mismatch; try again.")
    if not result.get("access_token"):
        fail("Mendeley sent no access token; try again.")
    lifetime = int(result.get("expires_in") or TOKEN_LIFETIME)
    save_token({"access_token": result["access_token"], "expires_at": time.time() + lifetime})
    print(f"Logged in for about {lifetime // 60} minutes. Token stored in {TOKEN_FILE}")


# ---------------------------------------------------------------- API

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api_get(url, accept, follow=True):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token()}",
                                               "User-Agent": USER_AGENT,
                                               "Accept": accept})
    opener = urllib.request.build_opener() if follow else urllib.request.build_opener(_NoRedirect)
    try:
        return opener.open(req)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            fail(EXPIRED)
        raise


def api_post(url, data, headers):
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Authorization": f"Bearer {access_token()}",
                                          "User-Agent": USER_AGENT, **headers})
    try:
        with urllib.request.urlopen(req) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            fail(EXPIRED)
        fail(f"request to {url} failed ({e.code}): {e.read().decode(errors='replace')}")


def next_link(link_header):
    for part in (link_header or "").split(","):
        m = re.match(r'\s*<([^>]+)>\s*;\s*rel="?next"?', part)
        if m:
            return m.group(1)
    return None


def all_documents():
    url = API + "/documents?" + urllib.parse.urlencode({"view": "all", "limit": 500})
    docs = []
    while url:
        try:
            with api_get(url, DOC_TYPE) as r:
                docs.extend(json.load(r))
                url = next_link(r.headers.get("Link"))
        except urllib.error.HTTPError as e:
            fail(f"listing documents failed ({e.code}): {e.read().decode(errors='replace')}")
    return docs


def norm_title(t):
    return re.sub(r"\W+", " ", (t or "").lower()).strip()


def norm_doi(d):
    d = (d or "").strip().lower()
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", d)


def summarize(doc, match):
    return {
        "match": match,
        "id": doc.get("id"),
        "title": doc.get("title"),
        "year": doc.get("year"),
        "authors": [f"{a.get('last_name', '')}, {a.get('first_name', '')}".strip(", ")
                    for a in doc.get("authors") or []],
        "source": doc.get("source"),
        "pages": doc.get("pages"),
        "doi": (doc.get("identifiers") or {}).get("doi"),
        "arxiv": (doc.get("identifiers") or {}).get("arxiv"),
        "citation_key": doc.get("citation_key"),
        "file_attached": doc.get("file_attached"),
    }


def cmd_find(args):
    if not (args.key or args.doi or args.title):
        fail("give at least one of --key, --doi, --title")
    key = (args.key or "").lower()
    doi = norm_doi(args.doi)
    title = norm_title(args.title)

    found = []
    for doc in all_documents():
        if key and (doc.get("citation_key") or "").lower() == key:
            found.append((3, summarize(doc, "citation_key")))
        elif doi and norm_doi((doc.get("identifiers") or {}).get("doi")) == doi:
            found.append((3, summarize(doc, "doi")))
        elif title:
            t = norm_title(doc.get("title"))
            if t == title:
                found.append((2, summarize(doc, "title_exact")))
            elif t:
                ratio = difflib.SequenceMatcher(None, t, title).ratio()
                if ratio >= 0.85:
                    found.append((1, summarize(doc, f"title_similar_{ratio:.2f}")))
    found.sort(key=lambda f: -f[0])
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps([f[1] for f in found], indent=2, ensure_ascii=False))


def safe_name(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "file").strip() or "file"


def cmd_download(args):
    url = API + "/files?" + urllib.parse.urlencode({"document_id": args.document_id})
    try:
        with api_get(url, FILE_TYPE) as r:
            files = json.load(r)
    except urllib.error.HTTPError as e:
        fail(f"listing files failed ({e.code}): {e.read().decode(errors='replace')}")
    if not files:
        fail("no files attached to this document in Mendeley.")

    pdfs = [f for f in files if (f.get("mime_type") or "").lower() == "application/pdf"] or files
    out_dir = Path(args.out_dir or Path(tempfile.gettempdir()) / "academic-skills" / "mendeley")
    out_dir.mkdir(parents=True, exist_ok=True)

    for f in pdfs:
        target = out_dir / f"{f['id'][:8]}_{safe_name(f.get('file_name'))}"
        try:
            # /files/{id} answers with a redirect to a signed download URL; fetch that without our token
            resp = api_get(f"{API}/files/{f['id']}", "*/*", follow=False)
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                resp = urllib.request.urlopen(urllib.request.Request(
                    e.headers["Location"], headers={"User-Agent": USER_AGENT}))
            else:
                fail(f"download failed ({e.code}): {e.read().decode(errors='replace')}")
        with resp:
            data = resp.read()
        # Some files are stored in Mendeley still wrapped in a multipart upload envelope
        # ("--boundary / Content-Disposition ..." before %PDF): keep only the PDF itself.
        if not data.startswith(b"%PDF"):
            start = data.find(b"%PDF", 0, 65536)
            end = data.rfind(b"%%EOF")
            if start >= 0 and end > start:
                data = data[start:end + len(b"%%EOF")] + b"\n"
        target.write_bytes(data)
        print(target)


MENDELEY_TYPES = {"journal", "book", "generic", "book_section", "conference_proceedings", "working_paper",
                  "report", "web_page", "thesis", "magazine_article", "patent", "newspaper_article",
                  "computer_program", "encyclopedia_article"}


def split_name(name):
    """'First Middle Last' -> Mendeley author; also accepts 'Last, First'."""
    name = (name or "").strip()
    if "," in name:
        last, first = [x.strip() for x in name.split(",", 1)]
    else:
        parts = name.split()
        last, first = (parts[-1], " ".join(parts[:-1])) if parts else ("", "")
    author = {"last_name": last}
    if first:
        author["first_name"] = first
    return author


def guess_type(meta):
    t = (meta.get("type") or "").lower()
    if t in MENDELEY_TYPES:
        return t
    venue = (meta.get("venue") or "").lower()
    if re.search(r"conference|proceedings|symposium|workshop|\bchi\b|\buist\b|\bcscw\b", venue):
        return "conference_proceedings"
    if venue and venue != "arxiv":
        return "journal"
    if meta.get("arxiv"):
        return "working_paper"
    return "generic"


def find_existing(meta):
    doi, arxiv, title = norm_doi(meta.get("doi")), (meta.get("arxiv") or "").lower(), norm_title(meta.get("title"))
    for doc in all_documents():
        ids = doc.get("identifiers") or {}
        same_doi = doi and norm_doi(ids.get("doi")) == doi
        same_arxiv = arxiv and (ids.get("arxiv") or "").lower() == arxiv
        same_title = title and norm_title(doc.get("title")) == title
        if same_doi or same_arxiv or same_title:
            return doc
    return None


def attach_pdf(doc_id, pdf):
    path = Path(pdf)
    if not path.exists():
        fail(f"PDF not found: {pdf}")
    name = safe_name(path.name).replace('"', "_")
    f = api_post(f"{API}/files", path.read_bytes(), {
        "Content-Type": "application/pdf",
        "Content-Disposition": f'attachment; filename="{name}"',
        "Link": f'<{API}/documents/{doc_id}>; rel="document"',
        "Accept": FILE_TYPE,
    })
    return f.get("id")


def cmd_add(args):
    meta = json.loads(Path(args.meta).read_text(encoding="utf-8"))
    if not meta.get("title"):
        fail("the metadata needs at least a title")
    sys.stdout.reconfigure(encoding="utf-8")

    existing = find_existing(meta)
    if existing:
        print(json.dumps({"status": "already_in_library", "id": existing.get("id"),
                          "title": existing.get("title"), "file_attached": existing.get("file_attached")},
                         indent=2, ensure_ascii=False))
        return

    doc = {"title": meta["title"], "type": guess_type(meta)}
    authors = [split_name(a) for a in meta.get("authors") or [] if a]
    if authors:
        doc["authors"] = [a for a in authors if a["last_name"]]
    if meta.get("year"):
        doc["year"] = int(meta["year"])
    if meta.get("venue") and meta.get("venue").lower() != "arxiv":
        doc["source"] = meta["venue"]
    if meta.get("abstract"):
        doc["abstract"] = meta["abstract"]
    identifiers = {k: v for k, v in (("doi", norm_doi(meta.get("doi"))), ("arxiv", meta.get("arxiv"))) if v}
    if identifiers:
        doc["identifiers"] = identifiers
    if meta.get("url"):
        doc["websites"] = [meta["url"]]

    created = api_post(f"{API}/documents", json.dumps(doc).encode("utf-8"),
                       {"Content-Type": DOC_TYPE, "Accept": DOC_TYPE})
    result = {"status": "added", "id": created.get("id"), "title": created.get("title"), "file_id": None}
    if args.pdf:
        result["file_id"] = attach_pdf(created["id"], args.pdf)
    print(json.dumps(result, indent=2, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("auth", help="log in via browser (lasts about an hour)").set_defaults(func=cmd_auth)
    f = sub.add_parser("find", help="find documents in your library")
    f.add_argument("--key", help="citation key, e.g. smith2020")
    f.add_argument("--doi")
    f.add_argument("--title")
    f.set_defaults(func=cmd_find)
    d = sub.add_parser("download", help="download attached PDF(s) of a document")
    d.add_argument("document_id")
    d.add_argument("--out-dir")
    d.set_defaults(func=cmd_download)
    a = sub.add_parser("add", help="add a paper to your library, optionally with its PDF")
    a.add_argument("--meta", required=True, help="JSON file with the paper's metadata")
    a.add_argument("--pdf", help="PDF file to attach")
    a.set_defaults(func=cmd_add)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
