"""Augment techemails.jsonl with additional first-person sources for thin personas.

Same output schema as techemails.jsonl (title, subtitle, date, slug, company, body_text,
tags, word_count) so the two files can be concatenated directly.

Sources, chosen per-persona because techemails.com's own archive is too thin for them:
- Warren Buffett: Berkshire Hathaway shareholder letters, 1977-2024 (berkshirehathaway.com)
- Satya Nadella: Microsoft annual report shareholder letters, FY14-FY25 (microsoft.com)
- Sundar Pichai: congressional testimony transcripts (govinfo.gov) -- Alphabet dropped its
  CEO shareholder-letter tradition in 2018, before he took over, so there's no equivalent
  for him; his own words come from testimony instead.
"""
import json
import re
import time
from collections import Counter
from io import BytesIO

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
OUT_JSONL = "persona_augment.jsonl"


def word_count(text):
    return len(text.split())


def make_row(title, subtitle, date, slug, company, body_text, tags):
    return {
        "title": title,
        "subtitle": subtitle,
        "date": date,
        "slug": slug,
        "company": company,
        "body_text": body_text,
        "tags": tags,
        "word_count": word_count(body_text),
        # letters, testimony, blog posts -- all written for an audience, unlike the
        # techemails.com corpus's leaked/private emails. See scrape_techemails.py.
        "tier": "public-formal",
    }


def scrape_buffett():
    print("Buffett: Berkshire Hathaway shareholder letters")
    rows = []
    resp = requests.get(
        "https://www.berkshirehathaway.com/letters/letters.html",
        headers={"User-Agent": USER_AGENT},
    )
    soup = BeautifulSoup(resp.text, "html.parser")
    hrefs = [a["href"] for a in soup.find_all("a", href=True)]
    time.sleep(1)

    for href in hrefs:
        m = re.match(r"(\d{4})(ltr)?\.(html|pdf)$", href)
        if not m:
            continue
        year, _, ext = m.groups()
        url = f"https://www.berkshirehathaway.com/letters/{href}"
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
            if ext == "pdf":
                reader = PdfReader(BytesIO(r.content))
                body_text = "\n".join(p.extract_text() or "" for p in reader.pages)
            else:
                body_text = BeautifulSoup(r.content, "html.parser").get_text(
                    separator="\n", strip=True
                )
            rows.append(
                make_row(
                    f"Berkshire Hathaway Shareholder Letter {year}",
                    "",
                    year,
                    f"buffett-letter-{year}",
                    "berkshire-hathaway",
                    body_text,
                    ["Warren Buffett"],
                )
            )
            print(f"  ✓ {year} ({word_count(body_text)} words)")
        except Exception as exc:
            print(f"  ✗ {year}: {exc}")
        time.sleep(1)
    return rows


def scrape_nadella():
    print("Nadella: Microsoft annual report shareholder letters")
    rows = []
    for yy in range(14, 26):
        url = f"https://www.microsoft.com/investor/reports/ar{yy}/index.html"
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
            if r.status_code != 200:
                print(f"  ✗ ar{yy}: status {r.status_code}")
                time.sleep(1)
                continue
            soup = BeautifulSoup(r.text, "html.parser")
            sec = soup.find(id="shareholder-letter") or soup.find(id="shareholder")
            if sec is None:
                print(f"  ✗ ar{yy}: no shareholder letter section found")
                time.sleep(1)
                continue
            container = sec.find_parent() if sec.name == "a" else sec
            body_text = container.get_text(separator="\n", strip=True)
            year = f"20{yy}"
            rows.append(
                make_row(
                    f"Microsoft Annual Report Shareholder Letter FY{year}",
                    "",
                    year,
                    f"nadella-shareholder-letter-fy{year}",
                    "microsoft",
                    body_text,
                    ["Satya Nadella"],
                )
            )
            print(f"  ✓ FY{year} ({word_count(body_text)} words)")
        except Exception as exc:
            print(f"  ✗ ar{yy}: {exc}")
        time.sleep(1)
    return rows


# gatesnotes.com blocks scrapers behind an Akamai WAF (Access Denied) -- not attempting to
# get past that. These gatesfoundation.org URLs are what's left after 2015-2021 redirect to
# gatesnotes.com; 2025 doesn't appear to exist under this URL pattern.
GATES_LETTER_URLS = [
    "https://www.gatesfoundation.org/ideas/annual-letters/annual-letter-2009",
    "https://www.gatesfoundation.org/ideas/annual-letters/annual-letter-2010",
    "https://www.gatesfoundation.org/ideas/annual-letters/annual-letter-2011",
    "https://www.gatesfoundation.org/ideas/annual-letters/annual-letter-2012",
    "https://www.gatesfoundation.org/ideas/annual-letters/annual-letter-2013",
    "https://www.gatesfoundation.org/ideas/annual-letters/annual-letter-2014",
    "https://www.gatesfoundation.org/ideas/articles/2022-gates-foundation-annual-letter-trustees",
    "https://www.gatesfoundation.org/ideas/articles/2023-gates-foundation-annual-letter",
    "https://www.gatesfoundation.org/ideas/articles/2024-gates-foundation-annual-letter",
    "https://www.gatesfoundation.org/ideas/articles/2026-gates-foundation-annual-letter",
]


def scrape_gates():
    print("Gates: Gates Foundation annual letters")
    rows = []
    for url in GATES_LETTER_URLS:
        year = re.search(r"20\d\d", url).group()
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
            if r.status_code != 200:
                print(f"  ✗ {year}: status {r.status_code}")
                time.sleep(1)
                continue
            soup = BeautifulSoup(r.text, "html.parser")
            main = soup.find("main")
            body_text = main.get_text(separator="\n", strip=True) if main else ""
            rows.append(
                make_row(
                    f"Gates Foundation Annual Letter {year}",
                    "",
                    year,
                    f"gates-annual-letter-{year}",
                    "gates-foundation",
                    body_text,
                    ["Bill Gates"],
                )
            )
            print(f"  ✓ {year} ({word_count(body_text)} words)")
        except Exception as exc:
            print(f"  ✗ {year}: {exc}")
        time.sleep(1)
    return rows


# Confirmed against govinfo's own search API (api.govinfo.gov/search, collection:CHRG) --
# of 17 hearings mentioning "Pichai", these 3 are the ones where he actually has "Mr.
# Pichai." speaking turns in the transcript (the other 14 just reference him in passing).
# The Dec 2018 House Judiciary hearing everyone remembers was never printed as an official
# CHRG transcript at all (absent from govinfo's index), so it can't be added this way.
PICHAI_HEARINGS = [
    (
        "CHRG-116hhrg41317",
        "2020-07-29",
        "Online Platforms and Market Power, Part 6 (House Judiciary Antitrust Subcommittee)",
    ),
    (
        "CHRG-116shrg54131",
        "2020-10-28",
        "Does Section 230's Sweeping Immunity Enable Big Tech Bad Behavior? (Senate Commerce Committee)",
    ),
    (
        "CHRG-117hhrg46925",
        "2021-03-25",
        "Disinformation Nation: Social Media's Role in Promoting Extremism and Misinformation (House Energy and Commerce Committee)",
    ),
]

# GPO hearing transcripts mark each speaking turn with an indented "Mr./Ms./Chairman X."
# line. Splitting on that pattern (rather than hardcoding this hearing's roster) lets the
# same extractor work on any similarly-formatted CHRG transcript.
SPEAKER_RE = re.compile(r"\n\s{2,6}((?:Mr|Ms|Mrs|Dr|Chairman|Chairwoman)\.?\s+[A-Z][a-zA-Z]+)\.\s+")


def extract_speaker_turns(text, surname):
    parts = SPEAKER_RE.split(text)
    turns = []
    for i in range(1, len(parts) - 1, 2):
        marker, chunk = parts[i], parts[i + 1]
        if marker.endswith(surname):
            turns.append(chunk.strip())
    return turns


def scrape_pichai():
    print("Pichai: congressional testimony transcripts")
    rows = []
    for pkg, date, title in PICHAI_HEARINGS:
        url = f"https://www.govinfo.gov/content/pkg/{pkg}/html/{pkg}.htm"
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
            turns = extract_speaker_turns(r.text, "Pichai")
            body_text = "\n\n".join(turns)
            rows.append(
                make_row(
                    title,
                    "",
                    date,
                    f"pichai-testimony-{pkg.lower()}",
                    "google",
                    body_text,
                    ["Sundar Pichai"],
                )
            )
            print(f"  ✓ {pkg} ({len(turns)} turns, {word_count(body_text)} words)")
        except Exception as exc:
            print(f"  ✗ {pkg}: {exc}")
        time.sleep(2)
    return rows


def main():
    rows = scrape_buffett() + scrape_nadella() + scrape_pichai() + scrape_gates()

    with open(OUT_JSONL, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"\nWrote {len(rows)} rows to {OUT_JSONL}")

    person_docs = Counter()
    person_words = Counter()
    for r in rows:
        for t in r["tags"]:
            person_docs[t] += 1
            person_words[t] += r["word_count"]
    print("\nPer-person totals:")
    for p in person_docs:
        print(f"  {p}: {person_docs[p]} docs, {person_words[p]} words")


if __name__ == "__main__":
    main()
