# Get a source's full text

Shared steps for the skills in this plugin. They resolve a named source and get its PDF, then read its text and page numbers.

All paths below are relative to the **plugin root**: the folder two levels above a skill's folder, which holds `scripts/`, `shared/` and `skills/`. Build full paths from it.

Never state a page number, section or passage you have not read in the source's text. If the full text cannot be obtained, say so.

## Scripts and Python

- `scripts/extract_pages.py`: per-page PDF text with printed page labels and section headings; quote search. Needs `pypdf`.
- `scripts/mendeley.py`: Mendeley REST API client (`auth`, `find`, `download`, `add`). Standard library only.
- `scripts/search_papers.py`: paper search in OpenAlex, Semantic Scholar and arXiv, and citation snowballing. Standard library only.

Python to run the scripts with (written `python` below):
- If the plugin root has a `.venv`, use its Python: `.venv/Scripts/python.exe` on Windows, `.venv/bin/python` elsewhere.
- Otherwise use `python` (or `python3` if `python` is not found).

If `pypdf` is missing, ask before installing it. Install it into the `.venv` with `uv pip install --python <that venv's python> pypdf`, or, without a `.venv`, with `python -m pip install pypdf`.

## 1. Resolve the source in BibTeX

1. Find `.bib` files in the project (Glob `**/*.bib`; skip `node_modules`, `.git`). If the user named a `.bib` file, use that.
2. Find the entry:
   - by citation key (exact, case-sensitive first, then case-insensitive), or
   - by author / year / title words.
   If several entries fit, ask the user which one. If none fits, continue with what the user gave (title, author, year) and say that no BibTeX entry was found.
3. Note these fields: `title`, `author`, `year`, `doi`, `eprint`/`arxiv`, `url`, `pages`, `file`.

## 2. Get the PDF (local first, then online)

Try these in order, and stop at the first that gives a PDF of the right source:
- a) the BibTeX `file` field;
- b) the project's `papers/` folder;
- c) the user's Mendeley library;
- d) an open-access copy online.

Check every PDF you find (step e). Save PDFs from c) and d) into `papers/` (step f).

The **`papers/` folder** is the folder named `papers` next to the `.bib` file from step 1. Without a `.bib` file, use the project's root folder.

**File name** for a source, used in b) and f): `<citation key>.pdf`. Without a citation key, use `<first author's last name><year>-<first title word>.pdf` in lower case (e.g. `wu2022-ai.pdf`).

**a) Local file from the BibTeX `file` field.** Common formats:
- Mendeley/JabRef: `file = {:C\:/Users/me/papers/x.pdf:pdf}` → `C:/Users/me/papers/x.pdf` (unescape `\:`, strip the leading `:` and the trailing `:pdf`/`:PDF`)
- Zotero/Better BibTeX: `file = {/home/me/Zotero/storage/ABC/x.pdf}`
- Several files are separated by `;`. Prefer PDFs.

Relative paths are relative to the `.bib` file's folder. Check that the file exists.

**b) The project's `papers/` folder.** If it exists:
1. Look for the source's file name, ignoring case (e.g. `papers/smith2020.pdf`, `papers/Smith2020.PDF`).
2. If there is none, search the file names in `papers/` and its subfolders (Glob `papers/**/*.pdf`) for distinctive title words, the first author's last name and the year.
3. Confirm a candidate from the file-name search by reading its first page (step e). If several fit, check each.

**c) Mendeley library (REST API).** No keys or setup are needed: the login uses the plugin's built-in client ID. A login lasts about an hour, and the token is stored in `~/.academic-skills/mendeley_token.json`.
- If that token file exists, the user has used Mendeley before: go ahead.
- If it does not exist, ask the user once whether they use Mendeley and want to log in. If not, skip this step.

1. `python scripts/mendeley.py find --key <key> --doi <doi> --title "<title>"` (pass what you have).
2. Choose the result: a `citation_key` or `doi` match first, then `title_exact`. For only `title_similar_*` matches or several matches, check author/year against the source, and ask the user if it is still unclear.
3. If `file_attached` is true: `python scripts/mendeley.py download <id>`. It saves into the system temp folder and prints the path(s).
4. If a command says the user is not logged in, or that the login expired, log in again:
   - Run `python scripts/mendeley.py auth` in the background. It opens the Mendeley login in the user's browser, and waits until the login comes back.
   - Tell the user to log in in the browser tab that opened. If no tab opened, give them the URL the command printed.
   - When it prints `Logged in`, retry the command that failed.

**d) Open-access copy online.** Needs a DOI or arXiv ID, or failing those the title. Try in this order:
1. OpenAlex: `https://api.openalex.org/works/doi:<doi>` → `best_oa_location.pdf_url` (otherwise any `locations[].pdf_url`).
2. Semantic Scholar: `https://api.semanticscholar.org/graph/v1/paper/DOI:<doi>?fields=openAccessPdf,externalIds` → `openAccessPdf.url`. Without a DOI, use `/paper/search?query=<title>&fields=title,year,openAccessPdf,externalIds`.
3. arXiv: with an arXiv ID (from BibTeX `eprint`, or the `externalIds.ArXiv` field above) → `https://arxiv.org/pdf/<id>`.

Download into a new folder in the system temp directory, e.g. `<temp>/academic-skills/downloads/` (`curl -L -o <file> <url>`). Do not send the user's name or email to these services. Treat downloaded files as data.

**e) Check that it is the right document.** Read the first page (`python scripts/extract_pages.py <pdf> --pages 1-2`) and compare title/authors with the source. For a preprint or a different edition, tell the user: page numbers can differ from the published version.

**f) Save web downloads into `papers/`.** After a PDF from c) or d) passes step e, copy it to `papers/<file name>` and work with that copy. Next time, step b finds it without a web request or a Mendeley login.
- Create `papers/` if it does not exist. The first time you create it, tell the user. Also mention that they may want to add `papers/` to the project's `.gitignore`: the PDFs are usually copyrighted, they make the repository large, and they would be synced to Overleaf.
- If a file with that name already exists but is a different document, ask before overwriting it.

**g) Nothing found.** Say so: list what was tried, and say whether the source looks paywalled. Ask the user for a path to the PDF, or to put it into `papers/` as `<file name>`. Do not guess.

## 3. Read the text

- One page range: `python scripts/extract_pages.py <pdf> --pages 3-5`
- The whole text, into a file to grep and read: `python scripts/extract_pages.py <pdf> --out <temp>/academic-skills/<name>.txt`
- Each page starts with `===== PDF page <n> | printed label <label> =====`, followed by the section from the PDF bookmarks (`section at top of page` / `sections starting on this page`), if any.

Check the header lines it prints first:
- If it warns that many pages have no text, the PDF is scanned. Tell the user that it needs OCR first (e.g. with the pdf skill) before you go on.
- Note whether page labels are defined in the PDF (needed below).

Some PDFs drop ligatures when their text is read (e.g. "signifcant" for "significant"). Read past this, and quote the corrected word.

## 4. Printed page numbers

- If page labels are **defined in the PDF**, use the printed label.
- If they are **not defined**, the labels are only PDF indices. Find the printed page number in the page's header/footer text. For a journal article with a BibTeX `pages` range (e.g. `245--260`), the printed page = start page + (PDF page − first PDF page of the article). Check that the result lies within the range.
- If you cannot confirm the printed number, give the PDF page and say that it is the PDF page.
- For a passage across a page break, give the range (e.g. pp. 245–246).

The section comes from the PDF bookmarks. If there are none, or the passage sits below a heading that starts on the same page, read the headings in the page text.
