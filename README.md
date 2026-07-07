# Double Helix

Chat with a persona built from a real tech executive's documented voice — private
emails/texts surfaced in court filings, plus public letters, shareholder letters, and
congressional testimony. Every answer is grounded in retrieved source material, tagged by
how "unfiltered" that source is (private correspondence vs. public statement) — the two
strands the name refers to.

## Quick start (Mac)

```
git clone <your-repo-url>
cd helix
./install.sh
```

`install.sh` installs everything you need (Python package manager, dependencies, the
local search model) — you don't need anything pre-installed.

Then open `.env` in any text editor and add ONE of these (see `.env.example` for both):

- **Best quality**: a Claude API key from https://console.anthropic.com/settings/keys
  (`ANTHROPIC_API_KEY=sk-ant-...`) — small usage costs a few cents, not free.
- **Free, no cost at all**: an OpenRouter key from https://openrouter.ai/settings/keys
  (`OPENROUTER_API_KEY=sk-or-v1-...`) — uses a free-tier model, genuinely $0.

Then start it:

```
./run.sh
```

Your browser opens automatically to the chat. Leave the terminal window open while
using it; press Ctrl+C there to stop.

Set neither? It still runs — it'll fall back to a local [Ollama](https://ollama.com) model
if one is installed and running, otherwise it'll tell you to add a key.

## What's in here

- `static/` — the chat frontend (plain HTML/CSS/JS, no build step)
- `server.py` — Flask API the frontend talks to
- `persona_chat.py` — builds the grounded prompt and calls Claude (or the local fallback)
- `retrieve.py` / `index.npz` / `index_meta.jsonl` — the prebuilt local search index
- `techemails.jsonl`, `persona_augment.jsonl` — the underlying document corpus (already
  scraped and included, so nothing needs to be re-fetched to run the app)
- `scrape_techemails.py`, `scrape_persona_sources.py`, `build_index.py` — the scrapers and
  index builder that produced the data above; only needed if you want to refresh or extend
  the corpus, not to run the chat itself

## Rebuilding the data (optional)

`scrape_techemails.py` needs your own `techemails.substack.com` session cookies, passed as
`SUBSTACK_SID` and `CONNECT_SID` environment variables — never hardcode these in the file.
After changing any source data, rebuild the search index with `uv run build_index.py`.
