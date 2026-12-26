#!/usr/bin/env python3
"""Build an RSS feed of new essays in The Yale Review.

The Yale Review has no feed. Its /essays page lists its essays, newest first.
This script reads that page, then opens each essay it hasn't seen before once
to get its publication date and summary from the page's schema.org data.
What it learns is kept in a small state file, so each essay is fetched only
once. If the essays page yields nothing, it exits with an error and leaves
the existing feed untouched.

Usage: yale_review_to_rss.py OUTDIR [--input saved-essays.html]
"""
import html, json, os, re, sys, time, urllib.request
from datetime import datetime, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

PAGE = "https://yalereview.org/essays"
FEED = "yale-review.xml"
SITE = "https://zaksimuswastaken.github.io/feeds/"
UA = {"User-Agent": "zaksimuswastaken.github.io feed builder"}
NEWEST = 20          # essays from the top of the page to keep in the feed


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def essays(page):
    """(url, title) pairs in page order. Each essay is linked twice: once by
    image and once by its title, so keep the first non-empty title."""
    out, titles = [], {}
    for href, text in re.findall(
            r'(?is)<a[^>]+href="(https://yalereview\.org/article/[a-z0-9-]+)"[^>]*>(.*?)</a>', page):
        t = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())
        if href not in titles:
            out.append(href)
            titles[href] = t
        elif t and not titles[href]:
            titles[href] = t
    return [(u, titles[u]) for u in out]


def details(url):
    """datePublished, headline and description from the essay's JSON-LD."""
    page = get(url)
    for block in re.findall(r'(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for node in data.get("@graph", [data]):
            if isinstance(node, dict) and node.get("datePublished"):
                return {"date": node["datePublished"],
                        "headline": html.unescape(node.get("headline") or ""),
                        "description": html.unescape(node.get("description") or "")}
    return None


def main(argv):
    outdir = argv[1]
    page = (open(argv[argv.index("--input") + 1], encoding="utf-8").read()
            if "--input" in argv else get(PAGE))
    found = essays(page)[:NEWEST]
    if not found:
        sys.exit("no essays parsed; leaving existing feed unchanged")
    state_path = os.path.join(outdir, "yale-review-state.json")
    state = json.load(open(state_path)) if os.path.exists(state_path) else {}
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    for url, _ in found:
        if url in state:
            continue
        time.sleep(2)            # go easy on the site
        try:
            d = details(url)
        except Exception as e:   # one bad page shouldn't stop the feed
            print(f"{url}: {type(e).__name__}: {e}", file=sys.stderr)
            d = None
        state[url] = d or {"date": now, "headline": "", "description": ""}
    items = []
    for url, title in found:
        s = state[url]
        when = datetime.fromisoformat(s["date"]).astimezone(timezone.utc)
        items.append((when, url, title or s["headline"], s["description"]))
    items.sort(reverse=True)
    body = "\n".join(
        "    <item>\n"
        f"      <title>{escape(t)}</title>\n"
        f"      <link>{escape(u)}</link>\n"
        f'      <guid isPermaLink="true">{escape(u)}</guid>\n'
        f"      <pubDate>{format_datetime(w, usegmt=True)}</pubDate>\n"
        f"      <description>{escape(d)}</description>\n"
        "    </item>" for w, u, t, d in items)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n  <channel>\n'
           "    <title>The Yale Review: essays (unofficial feed)</title>\n"
           f"    <link>{PAGE}</link>\n"
           "    <description>New essays from The Yale Review's essays page. "
           "Not affiliated with The Yale Review.</description>\n"
           f'    <atom:link href="{SITE}{FEED}" rel="self" type="application/rss+xml"/>\n'
           "    <language>en</language>\n"
           f"    <lastBuildDate>{format_datetime(items[0][0], usegmt=True)}</lastBuildDate>\n"
           + body + "\n  </channel>\n</rss>\n")
    open(os.path.join(outdir, FEED), "w", encoding="utf-8").write(xml)
    json.dump(state, open(state_path, "w"), indent=0, sort_keys=True)
    print(f"wrote {len(items)} items to {FEED}")


if __name__ == "__main__":
    main(sys.argv)
