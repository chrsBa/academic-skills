---
name: find-papers
description: Search scientific papers on a topic (OpenAlex, Semantic Scholar, arXiv, web search, plus citation snowballing), present the most relevant ones as a numbered list with a short summary each, and save the ones the user picks as PDF into the project's papers/ folder or into their Mendeley library. Use when the user wants to find, discover or look up literature or related work on a topic, e.g. "find papers on sensemaking tools", "what research exists about ...", "search literature for ...", "show me papers that cite paper 3".
argument-hint: <topic>
---

# find-papers

Search papers on a topic in paper catalogs and on the web, show the relevant ones with a short summary each, and save the ones the user picks.

First read `shared/get-full-text.md` in the plugin root (two levels above this skill's folder). It covers which Python to use, the `papers/` folder, its file names and how to save PDFs into it, and the Mendeley login. Script paths below are relative to the plugin root.

Scripts:
- `scripts/search_papers.py`: keyword search across OpenAlex, Semantic Scholar and arXiv (`search`), citation snowballing (`references`, `citations`), and metadata for one paper found elsewhere (`lookup`). Prints JSON.
- `scripts/mendeley.py add`: adds a paper to the user's Mendeley library, with its PDF if given.

## 1. Understand the topic

Take the topic from the request. Only if it is too vague to search (e.g. "AI"), ask what aspect the user means.

Do not limit the number of results or the years, unless the user asks for that (e.g. "since 2020", "only open access").

## 2. Search

1. Write 2–4 search queries: the topic in the user's words, plus variants with the field's established terms, synonyms and related concepts.
2. Run each:
   ```
   python scripts/search_papers.py search "<query>"
   ```
   Add `--from-year`, `--to-year` or `--oa-only` only if the user asked for it.
3. The output has `errors` per service. Semantic Scholar is often rate-limited (`HTTP 429`). If it failed, say so in one line, and go on with the other results.

**Web search, always as well.** It finds work the catalogs miss, e.g. very recent preprints, workshop papers and project pages.
1. Run 2–3 searches with the web search tool: the main queries, with words such as "paper", "study" or "arXiv" added.
2. Sort the results:
   - **Papers**: pages of a scientific paper, e.g. doi.org, arxiv.org, dl.acm.org, ieeexplore.ieee.org, link.springer.com, sciencedirect.com, openreview.net, aclanthology.org, semanticscholar.org, a PDF of a paper.
   - **Other sources**: everything else, e.g. blog posts, news, documentation, company or project pages.
3. Turn each paper into a full record with
   ```
   python scripts/search_papers.py lookup "<URL>"
   ```
   This works for any URL that contains a DOI or arXiv ID. If the URL has none (e.g. IEEE, ScienceDirect), use `lookup --title "<paper title>"` and pick the candidate with the same title. If no catalog knows the paper, list it under other sources and say that it looks like a paper.
4. If the web search tool is not available, say so in one line, and go on without it.

**Combine** all results from the catalogs and the web. Papers with the same DOI, arXiv ID or title are the same paper. Note which ones only the web search found.

## 3. Pick the relevant papers

Judge each paper's relevance to the topic from its title, abstract and TL;DR.
- Show every paper that clearly fits, and none that doesn't. There is no fixed number.
- Put the most relevant first. Highly cited, foundational papers go near the top if they fit.
- If many more relevant papers exist than you show, say so, and offer to show more or to narrow the topic.

## 4. Present them

A numbered list. Continue the numbering in later rounds (more results, snowballing), so each number stays unique in the conversation.

```
**1. <Title>**
<First 3 authors, "et al." if more> · <year> · <venue> · cited <n>× · PDF: <free | not free> · <DOI or arXiv link>
<2–3 sentences: what the paper does and finds, from its abstract / TL;DR.>
*Why relevant:* <one line on how it relates to the topic>
```

- If a paper has no abstract or TL;DR, write "No abstract available". Do not make up a summary from the title.
- After the list, add an **Other sources** section with the relevant non-paper results from the web search, if there are any. Show them without numbers, because they cannot be saved:
  ```
  - [<Page title>](<URL>) · <site> · <one line: what it is and why it is relevant>
  ```
  Leave out results that are not relevant to the topic.
- At the end, add the Google Scholar link from the output (`google_scholar`): "More on Google Scholar: <link>".

Then ask what to do, for example:

> Which papers should I save, and where? E.g. "2, 5 to papers/; 3 to Mendeley". You can also say "snowball 4" to see the papers that paper 4 cites and that cite it.

Wait for the user's answer.

## 5. Save the picked papers

**To `papers/`:**
- Only possible with a free PDF (`pdf_url`). For a paper without one, say that it is not freely available, and give its DOI link.
- Download it into a temp folder, check it, and save it into `papers/`, as described in `shared/get-full-text.md` step 2 e–f.
- These papers usually have no citation key yet, so use the file name without a key (e.g. `wu2022-ai.pdf`).

**To Mendeley:**
1. Check the login as in `shared/get-full-text.md` step 2 c.
2. Write the paper's result object from the search output to a JSON file in the temp folder.
3. If it has a free PDF, download and check it as above. If it is also going to `papers/`, use the saved copy.
4. Run:
   ```
   python scripts/mendeley.py add --meta <paper.json> [--pdf <file.pdf>]
   ```
   - `already_in_library`: the paper was already there, and nothing was changed. Tell the user.
   - `added`: report the title. If no PDF was attached, say that the entry has metadata only.

Afterwards, list what was saved where, and what could not be saved and why.

## 6. Snowballing

When the user asks for it (e.g. "snowball 4", "what cites paper 2", "what does it build on"):
```
python scripts/search_papers.py references <doi | arXiv:ID | OpenAlex ID>   # papers it cites
python scripts/search_papers.py citations <doi | arXiv:ID | OpenAlex ID>    # papers citing it
```
Without a direction given, run both. Pick the relevant ones for the user's topic as in step 3, and present them as in step 4, continuing the numbering. Say which paper they came from, and whether they are references or citing papers.
