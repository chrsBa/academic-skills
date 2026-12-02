---
name: find-citation
description: Find where a cited passage appears in a named source, and report its page number, section, the original wording and how well it matches. Use when the user wants to locate, verify or get the page number for a quote, paraphrase or claim attributed to a source (given by BibTeX citation key, or by author/year/title), e.g. "where in smith2020 does it say ...", "which page is this quote on", "does Miller (2019) really claim ...".
argument-hint: <source: citation key or author/year/title> <quote or claim>
---

# find-citation

Locate a cited part (exact quote, paraphrase or claim) in a named source and report where it is.

First read `shared/get-full-text.md` in the plugin root (two levels above this skill's folder). It covers the scripts, which Python to use, how to resolve the source and get its PDF, how to read the text and how to work out printed page numbers. Script paths below are relative to the plugin root.

## 1. Understand the request

Pull out:
- **Source**: a citation key (e.g. `smith2020`), or author / year / title.
- **Cited part**: the text to find.
- **Mode**:
  - *exact quote*: given in quotation marks or called a quote. Find it word for word.
  - *paraphrase/claim*: the user's own wording. Find the passage(s) that support it.
  - If unclear, search for an exact match first, then treat it as a paraphrase.

If the source or the cited part is missing, ask with `AskUserQuestion`.

## 2. Get the source's full text

Follow `shared/get-full-text.md` steps 1–2: resolve the source in BibTeX, then get the PDF.

## 3. Search the text

Check the header lines first, as described in `shared/get-full-text.md` step 3.

**Exact quote (and the first try in unclear mode):**
```
python scripts/extract_pages.py <pdf> --find "<quote>"
```
This ignores line breaks, hyphenation, ligatures, punctuation and case. It reports:
- `EXACT` matches, and
- `FUZZY` matches with a score (the share of the quote's words found in order).

Then read the matched page(s) with `--pages <n>` (and the next page if it continues) to get the verbatim original text.

**Paraphrase / claim:**
1. Dump the text to a file: `python scripts/extract_pages.py <pdf> --out <temp>/academic-skills/<name>.txt`
2. Grep it for the claim's key terms, synonyms, numbers, named concepts and likely section names (e.g. results, discussion, conclusion).
3. Read the candidate pages in full and judge whether they support the claim.
4. The abstract and conclusion often restate a claim. Prefer the passage in the body that the claim actually rests on, and mention the others.

## 4. Work out the page number and section

Follow `shared/get-full-text.md` step 4.

## 5. Report

For each match, best first:

```
**Source:** <Author (Year). Title.>, full text from <BibTeX file field | papers/ folder | Mendeley | OpenAlex/Semantic Scholar/arXiv>: <path>
**Match:** <exact | close | supports | partially supports | not found>
**Page:** p. <printed> (PDF page <n>)
**Section:** <section path>
**Original passage:**
> <verbatim text from the source, with enough context to judge it>
```

What the levels mean:
- **exact**: word for word, apart from line breaks, hyphenation, ligatures and quote styles.
- **close**: the same passage, with wording differences. List each difference (thesis wording → original) so the user can fix the quote.
- **supports**: the passage states the claim.
- **partially supports**: related, but the claim overstates, generalizes, changes scope or adds something. Say exactly where it goes beyond the source.
- **not found**: no passage fits. Say which parts or pages you searched, and show the closest candidates with their page numbers, labelled as weak.

Also mention:
- other places where the same passage or claim appears (e.g. abstract, conclusion);
- whether the copy used is a preprint or another edition rather than the version of record.
