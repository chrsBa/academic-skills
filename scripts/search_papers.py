#!/usr/bin/env python3
"""Search scientific papers in OpenAlex, Semantic Scholar and arXiv (standard library only).

Commands:
    python search_papers.py search "QUERY" [--per-source 25] [--sources openalex,s2,arxiv]
                                           [--from-year 2018] [--to-year 2024] [--oa-only]
        Keyword search. Merges duplicates across services and ranks by combined relevance.
    python search_papers.py references ID [--limit 100]
        Papers that the given paper cites (backward snowballing).
    python search_papers.py citations ID [--limit 100]
        Papers that cite the given paper (forward snowballing).
    python search_papers.py lookup ID_OR_URL | --title "TITLE"
        Metadata for one paper, e.g. one found by web search. Accepts any URL that contains a DOI
        or arXiv ID (doi.org, dl.acm.org, arxiv.org, ...). By title it returns up to 3 candidates.

ID is a DOI (10.1145/...), an arXiv ID (arXiv:2110.01691 or 2110.01691), an OpenAlex ID (W123...)
or a Semantic Scholar paper ID.

Output: JSON with "results" (title, authors, year, venue, doi, arxiv, abstract, tldr, citations,
pdf_url, url, found_in), "errors" per service, and for searches a Google Scholar search link.
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

USER_AGENT = "academic-skills-find-papers/0.1"
OPENALEX = "https://api.openalex.org"
S2 = "https://api.semanticscholar.org/graph/v1"
ARXIV = "https://export.arxiv.org/api/query"
S2_FIELDS = "title,abstract,tldr,year,venue,authors,externalIds,citationCount,openAccessPdf,url"
OA_SELECT = ("id,doi,display_name,publication_year,authorships,primary_location,best_oa_location,"
             "cited_by_count,abstract_inverted_index,ids,type")


# ---------------------------------------------------------------- HTTP

def http_get(url, retries=4):
    """GET with retries on rate limits (429) and server errors."""
    delay = 2
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            raise
        except (urllib.error.URLError, TimeoutError):  # timeouts, dropped connections
            if attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            raise


def get_json(url):
    return json.loads(http_get(url))


# ---------------------------------------------------------------- helpers

def norm_doi(d):
    d = (d or "").strip().lower()
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", d) or None


def norm_arxiv(a):
    a = (a or "").strip()
    a = re.sub(r"^(arxiv:|https?://arxiv\.org/(abs|pdf)/)", "", a, flags=re.I)
    return re.sub(r"v\d+$", "", a) or None


def norm_title(t):
    return re.sub(r"\W+", " ", (t or "").lower()).strip()


def record(**kw):
    base = {"title": None, "authors": [], "year": None, "venue": None, "doi": None, "arxiv": None,
            "openalex": None, "s2": None, "abstract": None, "tldr": None, "citations": None,
            "pdf_url": None, "url": None, "found_in": []}
    base.update({k: v for k, v in kw.items() if v not in (None, "", [])})
    if base["doi"] and base["doi"].startswith("10.48550/arxiv."):  # arXiv's own DOIs
        base["arxiv"] = base["arxiv"] or base["doi"].split("arxiv.", 1)[1]
    return base


# ---------------------------------------------------------------- OpenAlex

def oa_abstract(inv):
    if not inv:
        return None
    words = {}
    for word, positions in inv.items():
        for p in positions:
            words[p] = word
    return " ".join(words[i] for i in sorted(words))


def oa_record(w):
    ids = w.get("ids") or {}
    prim = w.get("primary_location") or {}
    best = w.get("best_oa_location") or {}
    venue = (prim.get("source") or {}).get("display_name")
    return record(
        title=w.get("display_name"),
        authors=[(a.get("author") or {}).get("display_name") for a in w.get("authorships") or []
                 if (a.get("author") or {}).get("display_name")],
        year=w.get("publication_year"),
        venue=venue,
        doi=norm_doi(w.get("doi") or ids.get("doi")),
        openalex=(w.get("id") or "").rsplit("/", 1)[-1] or None,
        abstract=oa_abstract(w.get("abstract_inverted_index")),
        citations=w.get("cited_by_count"),
        pdf_url=best.get("pdf_url"),
        url=w.get("doi") or prim.get("landing_page_url") or w.get("id"),
        found_in=["openalex"],
    )


def oa_filter(args):
    parts = []
    if getattr(args, "from_year", None):
        parts.append(f"from_publication_date:{args.from_year}-01-01")
    if getattr(args, "to_year", None):
        parts.append(f"to_publication_date:{args.to_year}-12-31")
    if getattr(args, "oa_only", False):
        parts.append("is_oa:true")
    return ",".join(parts)


def openalex_search(q, n, args):
    params = {"search": q, "per-page": min(n, 100), "select": OA_SELECT}
    f = oa_filter(args)
    if f:
        params["filter"] = f
    data = get_json(f"{OPENALEX}/works?" + urllib.parse.urlencode(params))
    return [oa_record(w) for w in data.get("results", [])]


def oa_work_path(pid):
    if re.fullmatch(r"W\d+", pid, re.I):
        return pid.upper()
    if norm_arxiv(pid) and re.fullmatch(r"\d{4}\.\d{4,5}|[a-z\-]+/\d{7}", norm_arxiv(pid), re.I) and not pid.startswith("10."):
        return "doi:10.48550/arXiv." + norm_arxiv(pid)
    if pid.lower().startswith(("10.", "doi:", "http")):
        return "doi:" + norm_doi(pid)
    return None


def openalex_snowball(pid, direction, n):
    path = oa_work_path(pid)
    if not path:
        raise ValueError("OpenAlex needs a DOI, arXiv ID or OpenAlex ID")
    work = get_json(f"{OPENALEX}/works/{path}?select=id,referenced_works")
    wid = work["id"].rsplit("/", 1)[-1]
    out = []
    if direction == "citations":
        params = {"filter": f"cites:{wid}", "per-page": min(n, 100), "select": OA_SELECT,
                  "sort": "cited_by_count:desc"}
        out = [oa_record(w) for w in get_json(f"{OPENALEX}/works?" + urllib.parse.urlencode(params))["results"]]
    else:
        refs = [r.rsplit("/", 1)[-1] for r in work.get("referenced_works") or []][:n]
        for i in range(0, len(refs), 50):
            chunk = "|".join(refs[i:i + 50])
            params = {"filter": f"openalex:{chunk}", "per-page": 50, "select": OA_SELECT}
            out += [oa_record(w) for w in get_json(f"{OPENALEX}/works?" + urllib.parse.urlencode(params))["results"]]
    return out


# ---------------------------------------------------------------- Semantic Scholar

def s2_record(p):
    ext = p.get("externalIds") or {}
    return record(
        title=p.get("title"),
        authors=[a.get("name") for a in p.get("authors") or [] if a.get("name")],
        year=p.get("year"),
        venue=p.get("venue"),
        doi=norm_doi(ext.get("DOI")),
        arxiv=norm_arxiv(ext.get("ArXiv")),
        s2=p.get("paperId"),
        abstract=p.get("abstract"),
        tldr=(p.get("tldr") or {}).get("text"),
        citations=p.get("citationCount"),
        pdf_url=(p.get("openAccessPdf") or {}).get("url"),
        url=p.get("url"),
        found_in=["semantic_scholar"],
    )


def s2_search(q, n, args):
    params = {"query": q, "limit": min(n, 100), "fields": S2_FIELDS}
    if args.from_year or args.to_year:
        params["year"] = f"{args.from_year or ''}-{args.to_year or ''}"
    if args.oa_only:
        params["openAccessPdf"] = ""
    data = get_json(f"{S2}/paper/search?" + urllib.parse.urlencode(params))
    return [s2_record(p) for p in data.get("data") or []]


def s2_paper_id(pid):
    if re.fullmatch(r"W\d+", pid, re.I):
        return None
    if pid.lower().startswith(("10.", "doi:", "http")) and norm_doi(pid).startswith("10."):
        return "DOI:" + norm_doi(pid)
    a = norm_arxiv(pid)
    if a and re.fullmatch(r"\d{4}\.\d{4,5}|[a-z\-]+/\d{7}", a, re.I):
        return "ARXIV:" + a
    return pid  # Semantic Scholar paper ID


def s2_snowball(pid, direction, n):
    sid = s2_paper_id(pid)
    if not sid:
        raise ValueError("Semantic Scholar needs a DOI, arXiv ID or Semantic Scholar ID")
    key = "citedPaper" if direction == "references" else "citingPaper"
    fields = S2_FIELDS.replace("tldr,", "")  # tldr is not offered on these endpoints
    url = f"{S2}/paper/{urllib.parse.quote(sid, safe=':')}/{direction}?" + urllib.parse.urlencode(
        {"fields": fields, "limit": min(n, 1000)})
    data = get_json(url)
    return [s2_record(item[key]) for item in data.get("data") or [] if (item.get(key) or {}).get("title")]


# ---------------------------------------------------------------- arXiv

ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def arxiv_search(q, n, args):
    terms = re.findall(r'"[^"]+"|\S+', q)
    query = " AND ".join(f"all:{t}" for t in terms) or f"all:{q}"
    params = {"search_query": query, "start": 0, "max_results": min(n, 100), "sortBy": "relevance"}
    return arxiv_entries(http_get(f"{ARXIV}?" + urllib.parse.urlencode(params)),
                         args.from_year, args.to_year)


def arxiv_entries(xml, from_year=None, to_year=None):
    root = ET.fromstring(xml)
    out = []
    for e in root.findall("a:entry", ATOM):
        year = int((e.findtext("a:published", "", ATOM) or "0")[:4] or 0) or None
        if (from_year and year and year < from_year) or (to_year and year and year > to_year):
            continue
        if not e.findtext("a:title", "", ATOM).strip() or e.findtext("a:title", "", ATOM).strip() == "Error":
            continue
        abs_url = e.findtext("a:id", "", ATOM)
        pdf = next((l.get("href") for l in e.findall("a:link", ATOM) if l.get("title") == "pdf"), None)
        out.append(record(
            title=re.sub(r"\s+", " ", e.findtext("a:title", "", ATOM)).strip(),
            authors=[a.findtext("a:name", "", ATOM) for a in e.findall("a:author", ATOM)],
            year=year,
            venue=e.findtext("arxiv:journal_ref", None, ATOM) or "arXiv",
            doi=norm_doi(e.findtext("arxiv:doi", None, ATOM)),
            arxiv=norm_arxiv(abs_url),
            abstract=re.sub(r"\s+", " ", e.findtext("a:summary", "", ATOM)).strip(),
            pdf_url=pdf,
            url=abs_url,
            found_in=["arxiv"],
        ))
    return out


# ---------------------------------------------------------------- lookup

def extract_id(text):
    """Pull a DOI, arXiv ID or OpenAlex ID out of a URL or text (e.g. from a web search result)."""
    text = (text or "").strip()
    m = re.search(r"arxiv\.org/(?:abs|pdf|html)/([a-z\-]+/\d{7}|\d{4}\.\d{4,5})", text, re.I) \
        or re.fullmatch(r"(?:arxiv:)?(\d{4}\.\d{4,5}|[a-z\-]+/\d{7})(?:v\d+)?", text, re.I)
    if m:
        return "arXiv:" + m.group(1)
    m = re.search(r"10\.\d{4,9}/[^\s?#\"<>]+", text)
    if m:
        doi = re.sub(r"(\.pdf|/full|/abstract|/fulltext)$", "", m.group(0).rstrip(".,;)"), flags=re.I)
        return doi
    m = re.search(r"\b(W\d{5,})\b", text)
    if m:
        return m.group(1)
    return None


def lookup_tasks(pid, title):
    tasks = []
    if pid:
        path = oa_work_path(pid)
        if path:
            tasks.append(("openalex", lambda: [oa_record(get_json(
                f"{OPENALEX}/works/{path}?" + urllib.parse.urlencode({"select": OA_SELECT})))]))
        sid = s2_paper_id(pid)
        if sid:
            tasks.append(("semantic_scholar", lambda: [s2_record(get_json(
                f"{S2}/paper/{urllib.parse.quote(sid, safe=':')}?" + urllib.parse.urlencode({"fields": S2_FIELDS})))]))
        if pid.lower().startswith("arxiv:"):
            tasks.append(("arxiv", lambda: arxiv_entries(http_get(
                f"{ARXIV}?" + urllib.parse.urlencode({"id_list": norm_arxiv(pid)})))))
    if title:
        tasks.append(("openalex", lambda: [oa_record(w) for w in get_json(
            f"{OPENALEX}/works?" + urllib.parse.urlencode(
                {"filter": "title.search:" + title.replace(",", " "), "per-page": 3, "select": OA_SELECT}))["results"]]))
    return tasks


# ---------------------------------------------------------------- merging

def merge(result_lists):
    """Merge duplicates (same DOI, arXiv ID or title) and rank by reciprocal-rank fusion."""
    merged, score, index = [], [], {}

    def keys(r):
        ks = []
        if r["doi"]:
            ks.append("doi:" + r["doi"])
        if r["arxiv"]:
            ks.append("arxiv:" + r["arxiv"])
        if r["title"]:
            ks.append("title:" + norm_title(r["title"]))
        return ks

    for results in result_lists:
        for rank, r in enumerate(results):
            hit = next((index[k] for k in keys(r) if k in index), None)
            if hit is None:
                hit = len(merged)
                merged.append(r)
                score.append(0.0)
            else:
                m = merged[hit]
                for f, v in r.items():
                    if f == "found_in":
                        m[f] = sorted(set(m[f]) | set(v))
                    elif f == "abstract":
                        if v and len(v) > len(m[f] or ""):
                            m[f] = v
                    elif f == "citations":
                        if v is not None:
                            m[f] = max(v, m[f] or 0)
                    elif m.get(f) in (None, "", []):
                        m[f] = v
            score[hit] += 1.0 / (rank + 10)
            for k in keys(merged[hit]):
                index[k] = hit
    order = sorted(range(len(merged)), key=lambda i: -score[i])
    return [merged[i] for i in order]


def run(tasks):
    lists, errors = [], {}
    for name, fn in tasks:
        try:
            lists.append(fn())
        except Exception as e:  # one service failing must not stop the others
            msg = f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else str(e)
            if isinstance(e, urllib.error.HTTPError) and e.code == 429:
                msg += " (rate limited; try again in a minute)"
            errors[name] = msg
    return merge(lists), errors


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--per-source", type=int, default=25)
    s.add_argument("--sources", default="openalex,s2,arxiv")
    s.add_argument("--from-year", type=int)
    s.add_argument("--to-year", type=int)
    s.add_argument("--oa-only", action="store_true", help="only papers with a free PDF")
    for name in ("references", "citations"):
        p = sub.add_parser(name)
        p.add_argument("id")
        p.add_argument("--limit", type=int, default=100)
    lk = sub.add_parser("lookup", help="metadata for one paper, e.g. found by web search")
    lk.add_argument("id", nargs="?", help="DOI, arXiv ID, OpenAlex ID, or a URL containing one")
    lk.add_argument("--title", help="look up by title instead (returns up to 3 candidates)")
    args = ap.parse_args()

    if args.cmd == "lookup":
        pid = extract_id(args.id) if args.id else None
        if not pid and not args.title:
            sys.exit("ERROR: no DOI, arXiv ID or OpenAlex ID found in the input; use --title instead")
        results, errors = run(lookup_tasks(pid, args.title))
        out = {"lookup": pid or args.title, "errors": errors, "results": results}
    elif args.cmd == "search":
        n, chosen = args.per_source, {x.strip() for x in args.sources.split(",")}
        tasks = []
        if "openalex" in chosen:
            tasks.append(("openalex", lambda: openalex_search(args.query, n, args)))
        if "s2" in chosen:
            tasks.append(("semantic_scholar", lambda: s2_search(args.query, n, args)))
        if "arxiv" in chosen:
            tasks.append(("arxiv", lambda: arxiv_search(args.query, n, args)))
        results, errors = run(tasks)
        if args.oa_only:
            results = [r for r in results if r["pdf_url"]]
        out = {"query": args.query,
               "google_scholar": "https://scholar.google.com/scholar?" + urllib.parse.urlencode({"q": args.query}),
               "errors": errors, "results": results}
    else:
        tasks = [("openalex", lambda: openalex_snowball(args.id, args.cmd, args.limit)),
                 ("semantic_scholar", lambda: s2_snowball(args.id, args.cmd, args.limit))]
        results, errors = run(tasks)
        out = {args.cmd + "_of": args.id, "errors": errors, "results": results}

    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
