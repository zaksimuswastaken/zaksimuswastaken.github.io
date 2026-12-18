#!/usr/bin/env python3
"""Build an RSS feed of FDA Drug Safety Communications.

The FDA lists Drug Safety Communications as an HTML table (date, title, link)
and offers them by email only; its old podcast feed stopped in January 2025.
This script turns the table into RSS 2.0. If the fetch fails or the table
yields no rows, it exits with an error and leaves the existing feed untouched.

Usage: fda_dsc_to_rss.py OUTPUT.xml [--input saved.html]
"""
import html, re, sys, time, urllib.error, urllib.request
from datetime import datetime, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

PAGE = "https://www.fda.gov/drugs/drug-safety-and-availability/drug-safety-communications"
SELF_URL = "https://zaksimuswastaken.github.io/feeds/fda-drug-safety.xml"
ROW = re.compile(
    r"<tr>\s*<td>\s*(\d{1,2})-(\d{1,2})-(\d{4}|\d{2})\s*</td>\s*<td>\s*"
    r'<a href="([^"]+)"([^>]*)>(.*?)</a>', re.S)
TITLE = re.compile(r'title="([^"]*)"')
TRIES = 3        # attempts before giving up
PAUSE = 60       # seconds between attempts


def load(argv):
    if "--input" in argv:
        with open(argv[argv.index("--input") + 1], encoding="utf-8") as f:
            return f.read()
    req = urllib.request.Request(PAGE, headers={
        "User-Agent": "Mozilla/5.0 (zaksimuswastaken.github.io feed builder)",
        "Accept": "text/html"})
    # fda.gov sometimes redirects briefly to a page that 404s; retry so a blip
    # passes, but still fail (with the redirect target) if the page has moved
    for attempt in range(1, TRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8", "replace")
        except (urllib.error.URLError, TimeoutError) as e:
            where = getattr(e, "url", None) or getattr(e, "filename", None)
            print(f"attempt {attempt}/{TRIES} failed: {e}"
                  + (f" (final URL: {where})" if where and where != PAGE else ""),
                  file=sys.stderr)
            if attempt == TRIES:
                raise
            time.sleep(PAUSE)


def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s)).split())


def main(argv):
    out = argv[1]
    items = []
    for m, d, y, href, attrs, text in ROW.findall(load(argv)):
        t = TITLE.search(attrs)
        title = clean(t.group(1) if t else text)
        link = href if href.startswith("http") else "https://www.fda.gov" + href
        year = int(y) + (2000 if len(y) == 2 else 0)
        dt = datetime(year, int(m), int(d), 12, tzinfo=timezone.utc)
        items.append((dt, title, link))
    if not items:
        sys.exit("no rows parsed; leaving existing feed unchanged")
    items.sort(key=lambda i: i[0], reverse=True)

    parts = []
    for dt, title, link in items:
        parts.append(
            "    <item>\n"
            f"      <title>{escape(title)}</title>\n"
            f"      <link>{escape(link)}</link>\n"
            f"      <guid isPermaLink=\"true\">{escape(link)}</guid>\n"
            f"      <pubDate>{format_datetime(dt, usegmt=True)}</pubDate>\n"
            f"      <description>{escape(title)}</description>\n"
            "    </item>")

    # lastBuildDate = newest item's date, so the file changes only when FDA
    # posts something new
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        "    <title>FDA Drug Safety Communications (unofficial feed)</title>\n"
        f"    <link>{PAGE}</link>\n"
        "    <description>FDA Drug Safety Communications, converted to RSS from "
        "the FDA's listing page. Not affiliated with the FDA.</description>\n"
        f'    <atom:link href="{SELF_URL}" rel="self" type="application/rss+xml"/>\n'
        "    <language>en</language>\n"
        f"    <lastBuildDate>{format_datetime(items[0][0], usegmt=True)}</lastBuildDate>\n"
        + "\n".join(parts) +
        "\n  </channel>\n</rss>\n")
    with open(out, "w", encoding="utf-8") as f:
        f.write(xml)
    print(f"wrote {len(items)} items to {out}")


if __name__ == "__main__":
    main(sys.argv)
