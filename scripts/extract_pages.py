#!/usr/bin/env python3
"""Extract per-page text from a PDF, with printed page labels and section headings.

Dump pages (to read or grep):
    python extract_pages.py SOURCE.pdf [--pages 3-10] [--out FILE]

Find a quote (tolerates line breaks, hyphenation, ligatures, punctuation, case):
    python extract_pages.py SOURCE.pdf --find "quoted text" [--min-score 0.6]

Requires pypdf:  python -m pip install pypdf
"""
import argparse
import difflib
import re
import sys
import unicodedata
from collections import Counter

try:
    from pypdf import PdfReader
except ImportError:
    sys.exit("pypdf is not installed. Install it with: python -m pip install pypdf")


# ---------------------------------------------------------------- PDF reading

def outline_starts(reader):
    """Bookmarks as (page_index, depth, title), in document order."""
    starts = []

    def walk(items, depth):
        for item in items:
            if isinstance(item, list):
                walk(item, depth + 1)
                continue
            try:
                idx = reader.get_destination_page_number(item)
            except Exception:
                continue
            if idx is not None and idx >= 0:
                starts.append((idx, depth, str(item.title).strip()))

    try:
        walk(reader.outline, 0)
    except Exception:
        pass
    starts.sort(key=lambda s: s[0])  # stable: keeps document order within a page
    return starts


def sections_by_page(starts, n_pages):
    """For each page: (section path in effect at the top of the page, headings starting on it)."""
    result = []
    stack = {}
    j = 0
    for p in range(n_pages):
        at_top = " > ".join(stack[d] for d in sorted(stack))
        new = []
        while j < len(starts) and starts[j][0] <= p:
            _, depth, title = starts[j]
            stack = {d: t for d, t in stack.items() if d < depth}
            stack[depth] = title
            if starts[j][0] == p:
                new.append(title)
            j += 1
        result.append((at_top, new))
    return result


def load(path):
    reader = PdfReader(path)
    n = len(reader.pages)
    try:
        labels_from_pdf = "/PageLabels" in reader.trailer["/Root"]
    except Exception:
        labels_from_pdf = False
    try:
        labels = list(reader.page_labels)
    except Exception:
        labels = [str(i + 1) for i in range(n)]
    texts = []
    for page in reader.pages:
        try:
            texts.append(page.extract_text() or "")
        except Exception:
            texts.append("")
    sections = sections_by_page(outline_starts(reader), n)
    return texts, labels, labels_from_pdf, sections


def parse_range(spec, n):
    """'3-10,15' (1-based PDF page indices) -> sorted 0-based indices."""
    pages = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            a = int(a) if a else 1
            b = int(b) if b else n
            pages.update(range(a - 1, min(b, n)))
        else:
            pages.add(int(part) - 1)
    return sorted(p for p in pages if 0 <= p < n)


# ---------------------------------------------------------------- matching

def clean(text):
    text = unicodedata.normalize("NFKC", text)        # ligatures, full-width chars
    text = text.replace("­", "")                 # soft hyphen
    text = re.sub(r"(\w)[-‐‑]\s*\n\s*(\w)", r"\1\2", text)  # line-break hyphenation
    return text


def tokens(text):
    return re.findall(r"\w+", clean(text))


def find_quote(quote, texts, min_score, max_hits=5):
    q = [w.lower() for w in tokens(quote)]
    m = len(q)
    if m == 0:
        return []

    doc, page_of = [], []
    for idx, text in enumerate(texts):
        for w in tokens(text):
            doc.append(w)
            page_of.append(idx)
    low = [w.lower() for w in doc]
    n = len(low)
    if n == 0:
        return []

    hits = []

    # 1) exact contiguous matches
    for i in range(n - m + 1):
        if low[i] == q[0] and low[i:i + m] == q:
            hits.append((1.0, i, i + m, True))

    # 2) fuzzy: rank windows by word overlap, then refine with ordered matching
    if not hits:
        qc = Counter(q)
        wc = Counter()
        overlap = 0
        scored = []
        for i, w in enumerate(low):
            if w in qc and wc[w] < qc[w]:
                overlap += 1
            wc[w] += 1
            if i >= m:
                old = low[i - m]
                wc[old] -= 1
                if old in qc and wc[old] < qc[old]:
                    overlap -= 1
            if i >= m - 1:
                scored.append((overlap, i - m + 1))
        if not scored:  # document shorter than the quote
            scored.append((sum(min(wc[w], qc[w]) for w in qc), 0))
        scored.sort(key=lambda s: -s[0])

        chosen = []
        for ov, start in scored:
            if ov < m * min_score or len(chosen) >= max_hits * 2:
                break
            if all(abs(start - c) >= m for c in chosen):
                chosen.append(start)

        slack = max(5, m // 2)
        for start in chosen:
            lo, hi = max(0, start - slack), min(n, start + m + slack)
            sm = difflib.SequenceMatcher(None, low[lo:hi], q, autojunk=False)
            blocks = [b for b in sm.get_matching_blocks() if b.size]
            if not blocks:
                continue
            matched = sum(b.size for b in blocks)
            score = matched / m
            if score >= min_score:
                s = lo + blocks[0].a
                e = lo + blocks[-1].a + blocks[-1].size
                hits.append((score, s, e, False))
        hits.sort(key=lambda h: -h[0])

    results = []
    for score, s, e, exact in hits[:max_hits]:
        ctx_lo, ctx_hi = max(0, s - 25), min(n, e + 25)
        results.append({
            "score": score,
            "exact": exact,
            "first_page": page_of[s],
            "last_page": page_of[e - 1],
            "matched": " ".join(doc[s:e]),
            "context": " ".join(doc[ctx_lo:ctx_hi]),
        })
    return results


# ---------------------------------------------------------------- output

def page_header(i, labels, labels_from_pdf, sections):
    at_top, new = sections[i]
    label = f"printed label {labels[i]}" if labels_from_pdf else "printed label unknown"
    lines = [f"===== PDF page {i + 1} | {label} ====="]
    if at_top:
        lines.append(f"[section at top of page: {at_top}]")
    if new:
        lines.append(f"[sections starting on this page: {' | '.join(new)}]")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf")
    ap.add_argument("--pages", help="1-based PDF page indices, e.g. 3-10,15")
    ap.add_argument("--out", help="write output to this file (UTF-8) instead of stdout")
    ap.add_argument("--find", metavar="QUOTE", help="search for this quote instead of dumping pages")
    ap.add_argument("--min-score", type=float, default=0.6,
                    help="minimum share of quote words found in order (default 0.6)")
    args = ap.parse_args()

    texts, labels, labels_from_pdf, sections = load(args.pdf)
    n = len(texts)
    empty = sum(1 for t in texts if not t.strip())

    out = []
    out.append(f"file: {args.pdf}")
    out.append(f"pages: {n}")
    out.append("page labels: " + ("defined in PDF" if labels_from_pdf
                                  else "NOT defined in PDF (labels are just 1..n; check printed numbers in the text)"))
    out.append(f"bookmarks/outline: {'yes' if any(s[0] or s[1] for s in sections) else 'none'}")
    if empty:
        out.append(f"WARNING: {empty} of {n} pages have no extractable text (scanned? may need OCR)")
    out.append("")

    if args.find:
        results = find_quote(args.find, texts, args.min_score)
        if not results:
            out.append(f"NO MATCH with score >= {args.min_score}")
        for r in results:
            fp, lp = r["first_page"], r["last_page"]
            pages = f"PDF page {fp + 1}" + (f"-{lp + 1}" if lp != fp else "")
            printed = (labels[fp] + (f"-{labels[lp]}" if lp != fp else "")) if labels_from_pdf else "unknown"
            out.append(f"--- {'EXACT' if r['exact'] else 'FUZZY'} match, score {r['score']:.2f} | "
                       f"{pages} | printed label {printed}")
            at_top, new = sections[fp]
            if at_top:
                out.append(f"section at top of page: {at_top}")
            if new:
                out.append(f"sections starting on this page: {' | '.join(new)}")
            out.append(f"matched words: {r['matched']}")
            out.append(f"context (punctuation stripped; read the page for verbatim text): {r['context']}")
            out.append("")
    else:
        idxs = parse_range(args.pages, n) if args.pages else range(n)
        for i in idxs:
            out.append(page_header(i, labels, labels_from_pdf, sections))
            out.append(texts[i].strip())
            out.append("")

    text = "\n".join(out)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"written to {args.out}")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main()
