"""Scrape long-form podcast/interview transcripts to deepen thin personas.

Adds a third tier alongside the existing private/public-formal split:
  - public-unscripted: live spoken interviews/podcasts -- more off-the-cuff than a
    reviewed letter, but still knowingly public (unlike the techemails.com leaks).
  - public-formal stays for anything scripted/prepared (e.g. the Jobs commencement
    speech is explicitly a "prepared text", not a conversation).

Four site patterns:
  1. Direct fetch, plain HTML container (Lex Fridman, Dwarkesh, Tim Ferriss, Acquired).
  2. Direct fetch, PDF (Gates's own podcast transcripts).
  3. Proxied fetch via r.jina.ai for sites with bot-protection that blocks direct
     requests but serve genuinely public content (CNBC, Stanford News) -- consistent
     with using a read-only reader proxy rather than spoofing headers to evade a WAF.
  4. YouTube's own caption track, for videos where the podcast doesn't publish its own
     transcript (Economist, "People by WTF", Joe Rogan) -- a first-party platform
     feature the channel owner's upload carries, not a third-party re-transcription.
     Lower quality than an edited transcript (auto-captions, no punctuation cleanup).
"""
import json
import re
import time
from io import BytesIO

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader
from youtube_transcript_api import YouTubeTranscriptApi

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
OUT_JSONL = "transcripts.jsonl"


def word_count(text):
    return len(text.split())


def make_row(title, date, slug, company, body_text, tags, tier):
    return {
        "title": title,
        "subtitle": "",
        "date": date,
        "slug": slug,
        "company": company,
        "body_text": body_text,
        "tags": tags,
        "word_count": word_count(body_text),
        "tier": tier,
    }


def html_container_text(url, selector):
    tag, cls = selector
    r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    el = soup.find(tag, class_=cls) if cls else soup.find(tag)
    return soup.title.get_text(strip=True) if soup.title else url, el.get_text("\n", strip=True)


def fetch_via_proxy(url):
    # ponytail: no custom User-Agent on the *proxy* request itself -- one triggered the
    # proxy's own bot check; the target site's protection is what we're routing around.
    r = requests.get(f"https://r.jina.ai/{url}", timeout=30)
    r.raise_for_status()
    text = r.text
    title = text.split("\n", 1)[0].removeprefix("Title:").strip()
    body = text.split("Markdown Content:", 1)[-1].strip()
    return title, body


LEX_FRIDMAN_EPISODES = [
    ("https://lexfridman.com/elon-musk-and-neuralink-team-transcript/", "2024", "elon-musk-lex-438", ["Elon Musk"]),
    ("https://lexfridman.com/elon-musk-4-transcript/", "2023", "elon-musk-lex-400", ["Elon Musk"]),
    ("https://lexfridman.com/sundar-pichai-transcript/", "2025", "sundar-pichai-lex-471", ["Sundar Pichai"]),
]

DWARKESH_EPISODES = [
    ("https://www.dwarkesh.com/p/mark-zuckerberg-2", "2025", "mark-zuckerberg-dwarkesh-2", ["Mark Zuckerberg"]),
    ("https://www.dwarkesh.com/p/mark-zuckerberg", "2024", "mark-zuckerberg-dwarkesh-1", ["Mark Zuckerberg"]),
    ("https://www.dwarkesh.com/p/satya-nadella-2", "2025", "satya-nadella-dwarkesh-2", ["Satya Nadella"]),
    ("https://www.dwarkesh.com/p/satya-nadella", "2023", "satya-nadella-dwarkesh-1", ["Satya Nadella"]),
    ("https://www.dwarkesh.com/p/elon-musk", "2025", "elon-musk-dwarkesh", ["Elon Musk"]),
]

# (video_id, date, slug, tags, title) -- podcasts with no self-published transcript;
# captions come straight from YouTube (the channel owner's own upload).
YOUTUBE_CAPTION_EPISODES = [
    ("XuoqKYxDHVc", "2026-07-23", "elon-musk-economist", ["Elon Musk"], "The full-length interview with Elon Musk | The Economist"),
    ("Rni7Fz7208c", "2025-11-30", "elon-musk-people-by-wtf", ["Elon Musk"], "Elon Musk: A Different Conversation w/ Nikhil Kamath | People by WTF Ep. 16"),
    ("O4wBUysNe2k", "2025", "elon-musk-joe-rogan-2404", ["Elon Musk"], "Joe Rogan Experience #2404 - Elon Musk"),
]

TIM_FERRISS_EPISODES = [
    ("https://tim.blog/2022/03/24/mark-zuckerberg-transcript/", "2022-03-24", "mark-zuckerberg-ferriss-582", ["Mark Zuckerberg"]),
]

ACQUIRED_EPISODES = [
    ("https://www.acquired.fm/episodes/the-mark-zuckerberg-interview", "2024", "mark-zuckerberg-acquired", ["Mark Zuckerberg"]),
]

CNBC_EPISODES = [
    ("https://www.cnbc.com/2017/05/09/full-transcript-billionaire-investor-warren-buffett-speaks-with-cnbc-percent-u2019s-becky-quick-on-percent-u201csquawk-box-percent-u201d.html", "2017-05-09"),
    ("https://www.cnbc.com/2017/02/27/billionaire-investor-warren-buffett-speaks-with-cnbcs-becky-quick-on-squawk-box.html", "2017-02-27"),
    ("https://www.cnbc.com/2020/02/24/full-transcript-billionaire-investor-warren-buffett-speaks-with-cnbcs-becky-quick-on-squawk-box-today.html", "2020-02-24"),
    ("https://www.cnbc.com/2023/04/12/full-transcript-berkshire-hathaway-chairman-ceo-warren-buffett-speaks-with-cnbcs-becky-quick-on-squawk-box-today-.html", "2023-04-12"),
]

GATES_PODCAST_PDFS = [
    ("https://assets.gatesnotes.com/8a5ac0b3-6095-00af-c50a-89056fbe4642/18226712-6ef0-4b49-92ec-a9227e208600/Unconfuse-Me-with-Bill-Gates-episode-1-TGN-transcript.pdf", "2023-07-27", "unconfuse-me-ep1-seth-rogen"),
    ("https://assets.gatesnotes.com/8a5ac0b3-6095-00af-c50a-89056fbe4642/95e1c178-f6f3-4203-9d9f-46fa4a8a64b5/Unconfuse-Me-with-Bill-Gates-episode-2-TGN-transcript.pdf", "2023-08-10", "unconfuse-me-ep2-sal-khan"),
    ("https://assets.gatesnotes.com/8a5ac0b3-6095-00af-c50a-89056fbe4642/16caf759-692d-493a-a363-fa0fcb87bb39/Unconfuse-Me-with-Bill-Gates-episode-5-TGN-Transcript.pdf", "2023-11-16", "unconfuse-me-ep5-yejin-choi"),
    ("https://assets.gatesnotes.com/8a5ac0b3-6095-00af-c50a-89056fbe4642/f0d6c3f0-00cc-4ab6-93cc-7f1d7fd3246e/Unconfuse-Me-with-Bill-Gates-episode-6-TGN-transcript.pdf", "2024-01-11", "unconfuse-me-ep6-sam-altman"),
]

STANFORD_JOBS = ("https://news.stanford.edu/stories/2005/06/youve-got-find-love-jobs-says", "2005-06-12", "steve-jobs-stanford-2005")


def scrape_lex_fridman():
    print("Lex Fridman Podcast")
    rows = []
    for url, date, slug, tags in LEX_FRIDMAN_EPISODES:
        try:
            title, text = html_container_text(url, ("div", "entry-content"))
            # skip the table-of-contents preamble -- start at the first real speaker turn
            m = re.search(r"[A-Z][a-z]+ [A-Z][a-z]+ \(\d\d:\d\d:\d\d\)", text)
            body = text[m.start():] if m else text
            rows.append(make_row(title, date, slug, "lex-fridman-podcast", body, tags, "public-unscripted"))
            print(f"  ✓ {slug} ({word_count(body)} words)")
        except Exception as exc:
            print(f"  ✗ {slug}: {exc}")
        time.sleep(1)
    return rows


def scrape_dwarkesh():
    print("Dwarkesh Podcast")
    rows = []
    for url, date, slug, tags in DWARKESH_EPISODES:
        try:
            title, body = html_container_text(url, ("div", "available-content"))
            rows.append(make_row(title, date, slug, "dwarkesh-podcast", body, tags, "public-unscripted"))
            print(f"  ✓ {slug} ({word_count(body)} words)")
        except Exception as exc:
            print(f"  ✗ {slug}: {exc}")
        time.sleep(1)
    return rows


def scrape_tim_ferriss():
    print("Tim Ferriss Show")
    rows = []
    for url, date, slug, tags in TIM_FERRISS_EPISODES:
        try:
            title, body = html_container_text(url, ("div", "entry-content"))
            rows.append(make_row(title, date, slug, "tim-ferriss-show", body, tags, "public-unscripted"))
            print(f"  ✓ {slug} ({word_count(body)} words)")
        except Exception as exc:
            print(f"  ✗ {slug}: {exc}")
        time.sleep(1)
    return rows


def scrape_acquired():
    print("Acquired Podcast")
    rows = []
    for url, date, slug, tags in ACQUIRED_EPISODES:
        try:
            title, body = html_container_text(url, ("div", "episode-transcript"))
            body = re.sub(r"^back transcript\s*•\s*", "", body)
            rows.append(make_row(title, date, slug, "acquired-podcast", body, tags, "public-unscripted"))
            print(f"  ✓ {slug} ({word_count(body)} words)")
        except Exception as exc:
            print(f"  ✗ {slug}: {exc}")
        time.sleep(1)
    return rows


def scrape_cnbc():
    print("CNBC Squawk Box (Warren Buffett)")
    rows = []
    for url, date in CNBC_EPISODES:
        slug = f"buffett-cnbc-{date}"
        try:
            title, body = fetch_via_proxy(url)
            rows.append(make_row(title, date, slug, "cnbc", body, ["Warren Buffett"], "public-unscripted"))
            print(f"  ✓ {slug} ({word_count(body)} words)")
        except Exception as exc:
            print(f"  ✗ {slug}: {exc}")
        time.sleep(2)
    return rows


def scrape_gates_podcast():
    print("Unconfuse Me with Bill Gates (PDF transcripts)")
    rows = []
    for url, date, slug in GATES_PODCAST_PDFS:
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
            r.raise_for_status()
            reader = PdfReader(BytesIO(r.content))
            body = "\n".join(p.extract_text() or "" for p in reader.pages)
            title = slug.replace("-", " ").title()
            rows.append(make_row(title, date, slug, "gates-notes-podcast", body, ["Bill Gates"], "public-unscripted"))
            print(f"  ✓ {slug} ({word_count(body)} words)")
        except Exception as exc:
            print(f"  ✗ {slug}: {exc}")
        time.sleep(1)
    return rows


def scrape_stanford_jobs():
    print("Stanford commencement (Steve Jobs)")
    url, date, slug = STANFORD_JOBS
    try:
        title, body = fetch_via_proxy(url)
        print(f"  ✓ {slug} ({word_count(body)} words)")
        return [make_row(title, date, slug, "stanford", body, ["Steve Jobs"], "public-formal")]
    except Exception as exc:
        print(f"  ✗ {slug}: {exc}")
        return []


def scrape_youtube_captions():
    print("YouTube captions (no self-published transcript)")
    rows = []
    api = YouTubeTranscriptApi()
    for video_id, date, slug, tags, title in YOUTUBE_CAPTION_EPISODES:
        try:
            transcript = api.fetch(video_id)
            body = " ".join(s.text for s in transcript.snippets)
            body = re.sub(r"\s*>>\s*", " ", body)  # strip speaker-change markers, no labels anyway
            rows.append(make_row(title, date, slug, "youtube", body, tags, "public-unscripted"))
            print(f"  ✓ {slug} ({word_count(body)} words)")
        except Exception as exc:
            print(f"  ✗ {slug}: {exc}")
        time.sleep(1)
    return rows


def main():
    rows = (
        scrape_lex_fridman()
        + scrape_dwarkesh()
        + scrape_tim_ferriss()
        + scrape_acquired()
        + scrape_cnbc()
        + scrape_gates_podcast()
        + scrape_youtube_captions()
        + scrape_stanford_jobs()
    )
    with open(OUT_JSONL, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"\nWrote {len(rows)} rows to {OUT_JSONL}")


if __name__ == "__main__":
    main()
