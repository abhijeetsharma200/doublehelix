"""Scrape files.techemails.com (index metadata) + techemails.substack.com (post bodies).

Reality check vs. the original plan: the index pages don't render plain <a href> links for
most documents -- the list is client-hydrated from a JSON blob in an <astro-island props="...">
tag, and that JSON already carries `people` (persona names) and `companies` per document. The
Substack post API's own `postTags`/`publishedBylines` fields come back empty, so persona tags
come from the index JSON instead, not the API.
"""
import json
import os
import sys
import time
from collections import Counter

import requests
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

COOKIES = {
    "substack.sid": os.environ.get("SUBSTACK_SID", ""),
    "connect.sid": os.environ.get("CONNECT_SID", ""),
}
if not COOKIES["substack.sid"] or not COOKIES["connect.sid"]:
    sys.exit(
        "Set SUBSTACK_SID and CONNECT_SID env vars (your own techemails.substack.com session "
        "cookies) before running this scraper -- see README.md."
    )

INDEX_PAGES = [
    "https://files.techemails.com/openai-emails",
    "https://files.techemails.com/meta-emails",
    "https://files.techemails.com/twitter-emails",
    "https://files.techemails.com/microsoft-emails",
    "https://files.techemails.com/google-emails",
    "https://files.techemails.com/apple-emails",
    "https://files.techemails.com/amazon-emails",
    "https://files.techemails.com/tesla-emails",
    "https://files.techemails.com/uber-emails",
]

POST_API = "https://techemails.substack.com/api/v1/posts/{slug}"
OUT_JSONL = "techemails.jsonl"
OUT_FAILED = "failed_slugs.json"


def untag(node):
    """Decode Astro island props' [type, value] tagged format into plain JSON.

    ponytail: only tag 1 (array) is handled specially; other tags (0=plain, and the
    unused-here 2=regex/3=date/4=map/5=set/6=bigint/7=url) are treated as pass-through,
    since none of those exotic types appear in the `documents` payload we read.
    """
    if isinstance(node, list) and len(node) == 2 and isinstance(node[0], int):
        tag, val = node
        if tag == 1:
            return [untag(v) for v in val]
        return untag(val)
    if isinstance(node, dict):
        return {k: untag(v) for k, v in node.items()}
    if isinstance(node, list):
        return [untag(v) for v in node]
    return node


def slug_from_p_url(url):
    if "/p/" in url:
        return url.split("/p/", 1)[1].split("?")[0].split("#")[0]
    return None


def resolve_api_slug(doc):
    """Prefer newsletterPostSlug (the real fetchable post); else parse a /p/ URL.

    ponytail: /i/-style deep links with no newsletterPostSlug are left unresolved rather
    than following a live redirect per doc. Add redirect-resolution if too many land here.
    """
    return doc.get("newsletterPostSlug") or slug_from_p_url(doc.get("substackUrl", ""))


def person_name(slug):
    return slug.replace("-", " ").title()


def resolve_unresolved(unresolved_docs):
    """Follow the /i/{id}/{slug} redirect to recover the real /p/ slug (one GET each, no auth needed)."""
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    resolved = {}
    items = list(unresolved_docs.items())
    for i, (url, doc) in enumerate(items, 1):
        try:
            resp = session.get(url, allow_redirects=True, timeout=30)
            api_slug = slug_from_p_url(resp.url)
        except requests.RequestException:
            api_slug = None
        if api_slug:
            resolved[url] = api_slug
            print(f"  [{i}/{len(items)}] resolved -> {api_slug}")
        else:
            print(f"  [{i}/{len(items)}] could not resolve {url}")
        time.sleep(1)
    return resolved


def scrape_index_pages():
    """Phase 1: pull the document-library island props off each company page (no auth)."""
    records = {}
    unresolved_docs = {}  # substackUrl -> doc, for a redirect-follow resolution pass
    for page_url in INDEX_PAGES:
        company = page_url.rsplit("/", 1)[-1].replace("-emails", "")
        resp = requests.get(page_url, headers={"User-Agent": USER_AGENT}, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        island = next(
            (t for t in soup.find_all("astro-island") if '"documents"' in t.get("props", "")),
            None,
        )
        if island is None:
            print(f"  ! no document data found on {page_url}", file=sys.stderr)
            time.sleep(1)
            continue
        docs = untag(json.loads(island["props"])).get("documents", [])
        print(f"{company}: {len(docs)} documents")
        unresolved = 0
        for doc in docs:
            api_slug = resolve_api_slug(doc)
            if not api_slug:
                unresolved += 1
                url = doc.get("substackUrl", "")
                if url:
                    unresolved_docs[url] = doc
                continue
            rec = records.setdefault(
                api_slug,
                {"slug": api_slug, "title": doc.get("title", ""), "companies": set(), "people": set()},
            )
            rec["companies"].update(doc.get("companies", []))
            rec["people"].update(doc.get("people", []))
        if unresolved:
            print(f"  ({unresolved} documents had no resolvable post slug, will retry via redirect)")
        time.sleep(1)

    if unresolved_docs:
        print(f"\nResolving {len(unresolved_docs)} unique /i/ links via redirect follow...")
        resolved = resolve_unresolved(unresolved_docs)
        for url, api_slug in resolved.items():
            doc = unresolved_docs[url]
            rec = records.setdefault(
                api_slug,
                {"slug": api_slug, "title": doc.get("title", ""), "companies": set(), "people": set()},
            )
            rec["companies"].update(doc.get("companies", []))
            rec["people"].update(doc.get("people", []))
    return records


def fetch_post(session, slug):
    url = POST_API.format(slug=slug)
    resp = session.get(url, timeout=30)
    if resp.status_code != 200:
        time.sleep(5)
        resp = session.get(url, timeout=30)
    return resp


def scrape_content(records):
    """Phase 2: fetch each unique post's body from the authenticated Substack API."""
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    session.cookies.update(COOKIES)

    out = []
    failed = []
    items = list(records.values())
    total = len(items)
    with open(OUT_JSONL, "w") as f:
        for i, rec in enumerate(items, 1):
            slug = rec["slug"]
            try:
                resp = fetch_post(session, slug)
                if resp.status_code != 200:
                    failed.append({"slug": slug, "status_code": resp.status_code})
                    print(f"[{i}/{total}] ✗ {slug} ({resp.status_code})")
                else:
                    data = resp.json()
                    body_text = BeautifulSoup(
                        data.get("body_html") or "", "html.parser"
                    ).get_text(separator="\n", strip=True)
                    tags = sorted(person_name(p) for p in rec["people"])
                    if not tags:
                        tags = [
                            t.get("name")
                            for t in (data.get("postTags") or [])
                            if isinstance(t, dict) and t.get("name")
                        ]
                    title = data.get("title") or rec["title"]
                    row = {
                        "title": title,
                        "subtitle": data.get("subtitle") or "",
                        "date": data.get("post_date") or "",
                        "slug": slug,
                        "company": ", ".join(sorted(rec["companies"])),
                        "body_text": body_text,
                        "tags": tags,
                        "word_count": len(body_text.split()),
                        "tier": "private",
                    }
                    f.write(json.dumps(row) + "\n")
                    f.flush()
                    out.append(row)
                    print(f"[{i}/{total}] ✓ {title}")
            except Exception as exc:
                failed.append({"slug": slug, "status_code": str(exc)})
                print(f"[{i}/{total}] ✗ {slug} (error: {exc})")
            time.sleep(2)

    with open(OUT_FAILED, "w") as f:
        json.dump(failed, f, indent=2)
    return out, failed


def analyze(records):
    total = len(records)
    print(f"\nTotal records scraped: {total}")

    print("\nPer-company record counts:")
    company_counts = Counter()
    for r in records:
        for c in (x.strip() for x in r["company"].split(",") if x.strip()):
            company_counts[c] += 1
    for company, count in company_counts.most_common():
        print(f"  {company:20s} {count}")

    person_docs = Counter()
    person_words = Counter()
    for r in records:
        for tag in r["tags"]:
            person_docs[tag] += 1
            person_words[tag] += r["word_count"]

    print("\nPer-person tag counts (all, sorted desc):")
    for person, count in person_docs.most_common():
        print(f"  {person:25s} {count}")

    print("\nPer-person total word count (top 15):")
    for person, words in person_words.most_common(15):
        print(f"  {person:25s} {words}")

    print("\nPer-person average word count per doc (top 15 by total words):")
    for person, words in person_words.most_common(15):
        print(f"  {person:25s} {words / person_docs[person]:.0f}")

    print("\nViability summary:")
    header = f"{'Person':25s} {'Docs':>6s} {'Words':>8s} {'Avg':>6s}  Verdict"
    print(header)
    print("-" * len(header))
    for person, words in person_words.most_common():
        docs = person_docs[person]
        avg = words / docs
        if docs < 10 or words < 5000:
            verdict = "INSUFFICIENT FOR RAG"
        elif docs <= 20:
            verdict = "MARGINAL - consider augmenting"
        else:
            verdict = "VIABLE"
        print(f"{person:25s} {docs:6d} {words:8d} {avg:6.0f}  {verdict}")


def main():
    print("Phase 1: scraping index pages...")
    records = scrape_index_pages()
    print(f"\nFound {len(records)} unique resolvable posts across all index pages.\n")

    print("Phase 2: fetching post content...")
    out, failed = scrape_content(records)
    print(f"\nDone. {len(out)} succeeded, {len(failed)} failed. See {OUT_FAILED}.")

    print("\nPhase 3: data sufficiency analysis")
    analyze(out)


if __name__ == "__main__":
    main()
