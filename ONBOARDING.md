# Onboarding: contributing to Double Helix

Welcome. This doc assumes zero prior coding experience and gets you to your
first real contribution. Every command and snippet below is explained as
it comes up — don't skip pieces because they look like magic, they aren't.

## 0. What this project actually does

Double Helix is a chat app that answers "in the voice of" a tech/finance
exec (Buffett, Musk, Zuckerberg, etc.), grounded in real documents — leaked
internal emails plus public shareholder letters and testimony. When you ask
it a question, it searches a local document archive for the closest
matching passages, then has an LLM answer *from* those passages instead of
guessing. See `README.md` for the full picture.

## 1. Get set up (30 min)

1. Clone the repo (downloads a copy to your computer), then from inside
   the folder run:
   ```
   ./install.sh
   ```
   What this does: it's a script (a saved list of commands) that installs
   `uv` (a Python package manager — handles installing Python itself and
   all the libraries this project needs, so you don't install anything by
   hand), then downloads the small local search model. Read it yourself —
   it's ~25 lines, plain top-to-bottom commands, nothing clever:
   [`install.sh`](./install.sh).
2. Add a Claude API key (or OpenRouter free key) to `.env` — see
   `README.md` for links. `.env` is just a text file of `NAME=value`
   settings that the code reads at startup — it's in `.gitignore` so your
   personal key never gets committed to git.
3. Run it:
   ```
   ./run.sh
   ```
   This starts the web server on your machine and opens your browser to
   it. Try asking Buffett something. This is the thing you're contributing
   to — use it for a few minutes first so the rest of this doc has context.
4. Editor: install [VS Code](https://code.visualstudio.com/) if you don't
   have one — it's the standard free code editor, has a built-in terminal,
   and highlights Python syntax so typos are easier to spot.

## 2. Learn just enough Python (10–15 hrs, spread over a week is fine)

You need: variables, `if`/`for`, functions, lists, dicts, and reading a
file. That covers most of this codebase — there's very little "clever"
code here on purpose (see `README.md`'s mention of avoiding
over-engineering).

Resources, cheapest first:
- [Python for Everybody](https://www.py4e.com/) — free, video + text,
  built for people with zero background. Best starting point.
- [Official Python tutorial](https://docs.python.org/3/tutorial/) —
  chapters 1–5 only for now (through data structures). Denser, good as a
  reference once you've done Py4E.
- [W3Schools Python](https://www.w3schools.com/python/) — good for
  looking up "what does `.split()` do" type questions as you read code.

Don't try to finish these before touching code. Read enough to recognize
the shapes, then come back here — section 4 below has you reading real
files line by line, which teaches the rest faster than tutorials do.

## 3. Learn just enough git (30 min)

Git tracks changes to code over time; GitHub hosts the shared copy. You'll
use these commands, in this order, for every change:

```
git checkout -b your-branch-name
```
Creates your own private line of work (a "branch") off the main code, so
you can't break anything anyone else is using.

```
# ... make your changes in VS Code ...
git add scrape_persona_sources.py
```
Tells git "include this file's changes in my next commit." You name files
explicitly (not `git add .`) so you don't accidentally include stray files.

```
git commit -m "Add Ray Dalio scraper"
```
Saves a snapshot of your staged changes with a message describing *why*.

```
git push -u origin your-branch-name
```
Uploads your branch to GitHub.

Then open a pull request (a request to merge your branch into the shared
main code) on GitHub's website. Ask before using any git command not
listed here — some (`git reset --hard`, force-push) can permanently
discard work.

Resource: [GitHub's own git handbook](https://docs.github.com/en/get-started/using-git/about-git) —
short, and matches this exact workflow.

## 4. Read the repo in this order

Don't read files top to bottom — read them in this order, easiest to
hardest, and actually open each one in VS Code as you go.

### a) `techemails.jsonl`, `persona_augment.jsonl` — the data
Open one, look at a few lines. Each line is one JSON object (a dict — a
set of `"key": value` pairs, like a spreadsheet row with named columns):
`title`, `date`, `body_text` (the actual text), `tags` (which persona this
belongs to — a document can tag multiple people), `tier` (`"private"` —
leaked material — vs `"public-formal"` — letters/testimony written for an
audience). This shape is what every other file either produces or
consumes. If you understand this file, everything else is "how do we get
data into this shape" or "what do we do with data in this shape."

Resource if JSON is new: [JSON in 5 minutes](https://www.w3schools.com/js/js_json_intro.asp)
(it's a JS page but JSON itself is language-agnostic).

### b) `scrape_persona_sources.py` — turning a webpage into that shape
This is where your finance background is an actual advantage — you'll
recognize shareholder letters and filings faster than a CS grad would.
Open `scrape_buffett()` in this file and read it as: "download a page →
find the links to each year's letter → download each one → strip out the
HTML tags to get plain text → save it as a row." Every line maps to one of
those five steps. Key library calls you'll see repeated everywhere in this
file:
- `requests.get(url)` — downloads a webpage, like typing a URL into a
  browser but from code. [requests docs](https://requests.readthedocs.io/en/latest/user/quickstart/).
- `BeautifulSoup(html, "html.parser")` — turns raw HTML into something you
  can search ("find me the text inside this tag"). [BeautifulSoup docs](https://www.crummy.com/software/BeautifulSoup/bs4/doc/).
- `make_row(...)` — a small helper defined at the top of this same file
  that packages everything into the same shape as section (a) above.

### c) `build_index.py` — chunking documents for search
Splits each document into ~350-word pieces (so search can point at a
specific paragraph, not a 40-page letter) and turns each piece into a list
of numbers (an "embedding" — a way of representing meaning as coordinates,
so similar meanings end up as nearby numbers). The chunking logic
(`chunk_text`) is plain loops and list-slicing, no ML knowledge required
to follow it — the ML part is one line (`model.encode(...)`) that calls a
pre-trained model to do the number-conversion.

Resource if "embedding" is a new concept:
[a short, non-technical explainer](https://www.pinecone.io/learn/vector-embeddings/)
(just read the intro, skip anything that gets mathy).

### d) `retrieve.py` — the actual search
Given a question, does the same number-conversion, then finds which
stored chunks are numerically closest (`cosine similarity` — a way of
measuring "how similar are these two lists of numbers," implemented here
as one line using `numpy`, a library for fast math on arrays of numbers).
There's a small boost multiplier for `private`-tier chunks so leaked
material ranks slightly higher than public material at similar relevance
— that's the one part of this file worth reading twice.

### e) `persona_chat.py` / `server.py` — save for last
This is where the retrieved chunks get stuffed into instructions for the
AI model, and where the web server (Flask — a small Python library for
handling web requests) wires the frontend to all of the above. More moving
parts, easier to follow once (a)-(d) are second nature.

Resource: [Flask quickstart](https://flask.palletsprojects.com/en/stable/quickstart/)
if `@app.get(...)` syntax looks unfamiliar — those `@`-lines are
"decorators," a way of saying "run this function when a request comes in
for this URL."

## 5. Your first contribution: add a new persona

Follow the exact pattern in `scrape_persona_sources.py`. Pick someone with
a solid public paper trail — good candidates:

- **Ray Dalio** — Bridgewater "Principles" essays / annual letters
- **Jamie Dimon** — JPMorgan shareholder letters (extremely well archived)
- **Howard Marks** — Oaktree memos (full text, easy to scrape)
- **Charlie Munger** — speeches/letters, thinner but doable

Steps:
1. Write one function, e.g. `scrape_dimon()`, copying the structure of
   `scrape_buffett()`: fetch the page(s) with `requests`, pull text out
   with `BeautifulSoup`, build each row with the existing `make_row(...)`
   helper.
2. Add your function's output to the list built in `main()` at the bottom
   of that file.
3. Run it (this executes the file directly instead of importing it):
   ```
   uv run scrape_persona_sources.py
   ```
   Check `persona_augment.jsonl` for your new rows afterward.
4. Rebuild the search index so your new documents are searchable:
   ```
   uv run build_index.py
   ```
5. Add the persona's name to the `FEATURED_PERSONAS` list near the top of
   `server.py` so they show up in the app's dropdown.
6. Run `./run.sh`, pick your persona, ask it something. If it answers from
   real material (check the source tags shown under the answer), you're
   done — open a pull request per section 3.

This is low-risk: it's one new, isolated function. If something's wrong
with it, the scrape just doesn't produce data — it can't break the rest of
the app.

## 6. Ground rules — ask before touching these

- `retrieve.py`'s `PRIVATE_TIER_BOOST` value
- the prompt-building logic in `persona_chat.py`'s `build_prompt()`

Both subtly affect answer quality in ways that are hard to notice went
wrong — get a second pair of eyes before changing them.

## 7. When you're stuck

Every file in this repo ends with a `_selfcheck()` or `demo()` function,
run automatically when you execute the file directly. Run any file this
way to see it exercise itself and confirm your understanding of what it's
supposed to do:
```
uv run retrieve.py
uv run build_index.py
```
If a file's self-check passes, you've understood its contract correctly.
If it fails after you change something, that's your bug, not the
project's — read the assertion message, it names exactly what broke.
