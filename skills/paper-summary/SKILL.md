---
name: paper-summary
description: Summarize a paper (or other source) from its full text into a Markdown file, with a TL;DR, research question, method, key findings, contributions, limitations and relevance to the user's thesis, and a page reference for every finding. Use when the user wants a paper summarized, condensed or explained, given by BibTeX citation key or by author/year/title, e.g. "summarize smith2020", "what is Miller (2019) about", "write a summary of the AI Chains paper".
argument-hint: <source: citation key or author/year/title>
---

# paper-summary

Write a summary of a named source, based on its full text, to `summaries/<name>.md` in the user's project.

First read `shared/get-full-text.md` in the plugin root (two levels above this skill's folder). It covers the scripts, which Python to use, how to resolve the source and get its PDF, how to read the text and how to work out printed page numbers. Script paths below are relative to the plugin root.

Write the summary in **English**. Quotes stay in the source's original language.

## 1. Understand the request

Pull out the **source**: a citation key (e.g. `smith2020`), or author / year / title. If it is missing, ask with `AskUserQuestion`.

## 2. Get the source's full text

Follow `shared/get-full-text.md` steps 1–2: resolve the source in BibTeX, then get the PDF.

If only the abstract or metadata can be found, do not write a summary from that alone. Say so, and ask the user for the PDF.

## 3. Read the whole text

1. Dump the text to a file: `python scripts/extract_pages.py <pdf> --out <temp>/academic-skills/<name>.txt`. Check the header lines as described in `shared/get-full-text.md` step 3.
2. Read all of it: abstract, introduction, method, results, discussion, conclusion, and the appendix where it matters for the findings. Do not summarize from the abstract and conclusion alone.
3. For a long source (a book or thesis, roughly over 60 pages), ask the user whether to summarize all of it or only certain chapters.
4. While reading, note the page and section of every finding, number and claim you will use. Work out printed page numbers as in `shared/get-full-text.md` step 4.

## 4. Work out the thesis topic

The "Relevance to the thesis" section needs to know what the thesis is about.
- Look in the user's project: the thesis title, abstract or introduction (e.g. the main `.tex` file or its chapters, a `README`), or earlier summaries in `summaries/`.
- If the topic is still unclear, ask the user once with `AskUserQuestion`.

## 5. Write the file

**File:** `summaries/<citation key>.md` in the project's root folder. Without a citation key, name it `<first author's last name><year>-<first title word>.md` in lower case (e.g. `wu2022-ai.md`). Create `summaries/` if it does not exist. If the file already exists, ask before overwriting it.

**Page references:**
- Every finding, number and claim in the summary gets one, e.g. `(p. 5, §4.2 Results)`.
- Use the printed page. If it cannot be confirmed, write `(PDF p. 5)`.
- Put quotes in quotation marks, word for word, with their page.
- Keep the authors' claims apart from your own assessment, and label the latter as such.

**Template:**

```markdown
# <Title>

**Authors:** <all authors> · **Year:** <year> · **Venue:** <journal / conference / publisher>
**DOI:** <doi or "–"> · **Citation key:** `<key or "–">`
**Full text used:** <BibTeX file field | papers/ folder | Mendeley | OpenAlex | Semantic Scholar | arXiv>, <version of record | preprint (version) | other edition>
**Summarized:** <YYYY-MM-DD>

## TL;DR

<2–3 sentences: what the paper does, how, and what it finds.>

## Research question

<What problem the paper addresses, and its research question(s) or aims, with page references.>

## Method

<Approach, study design, data or participants, materials, analysis: enough to judge how strong the findings are. With page references.>

## Key findings

- <Finding, with numbers where the paper gives them> (p. <n>, §<section>)
- ...

## Contributions

- <What the paper itself claims to contribute: e.g. a system, a dataset, a theory, empirical results> (p. <n>)

## Limitations

- <Limitations the authors state> (p. <n>)
- *Own assessment:* <limitations you notice that the authors do not mention, if any>

## Relevance to the thesis

**Thesis topic (as understood):** <one line; say where it was taken from, or that the user gave it>

- <How the paper relates to the thesis: which findings, methods or concepts can be used, and for what (e.g. as related work, as a baseline or method, as evidence for a claim), with page references>
- <Where it disagrees with the thesis or does not apply to it, if anywhere>
```

## 6. Report in chat

Keep it short:
- the TL;DR;
- the path of the written file;
- anything the user should know, e.g. that a preprint was used (page numbers can differ from the published version), that the PDF had no page labels, or that the thesis topic was assumed.
