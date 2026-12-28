#!/usr/bin/env python3
"""Build an RSS feed of The Motte's monthly Quality Contributions Reports.

The Motte's own feed (/rss) carries every new post, mostly the weekly
megathreads, and holds only about three weeks of them. The reports are
ordinary text posts by the moderator naraburns, so this script reads that
user's post list (titles, links and posting times are all on the page),
plus the site feed in case another moderator posts one, and keeps only
posts titled "Quality Contributions Report". If neither page yields a
report, it exits with an error and leaves the existing feed untouched.

Usage: motte_qc_to_rss.py OUTDIR [--input saved-user-posts.html]
"""
import html, os, re, sys, urllib.request
from datetime import datetime, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

USER_PAGE = "https://www.themotte.org/@naraburns/posts"
SITE_FEED = "https://www.themotte.org/rss"
FEED = "motte-quality-contributions.xml"
SITE = "https://zaksimuswastaken.github.io/feeds/"
UA = {"User-Agent": "zaksimuswastaken.github.io feed builder"}
MATCH = re.compile(r"quality contributions report", re.I)


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def from_user_page(page):
    """{post id: (url, title, datetime)} from a user's post list."""
    out = {}
    for pid, url, text in re.findall(
            r'(?is)<a\s+id="(\d+)-title"\s+href="(https://www\.themotte\.org/post/\d+/[^"]*)"[^>]*>(.*?)</a>', page):
        m = re.search(r"timestamp\('timestamp-%s','(\d+)'\)" % pid, page)
        if m:
            out[pid] = (url, clean(text), datetime.fromtimestamp(int(m.group(1)), timezone.utc))
    return out


def from_site_feed(xml):
    """Same shape, from the site's Atom feed."""
    out = {}
    for entry in re.findall(r"(?is)<entry\b.*?</entry>", xml):
        link = re.search(r'<link href="(https://www\.themotte\.org/post/(\d+)/[^"]*)"', entry)
        title = re.search(r"(?is)<title[^>]*>(.*?)</title>", entry)
        pub = re.search(r"<published>([^<]+)</published>", entry)
        if link and title and pub:
            when = datetime.fromisoformat(pub.group(1).replace("Z", "+00:00"))
            out[link.group(2)] = (link.group(1), clean(title.group(1)), when)
    return out


def main(argv):
    outdir = argv[1]
    posts = {}
    if "--input" in argv:
        posts.update(from_user_page(open(argv[argv.index("--input") + 1], encoding="utf-8").read()))
    else:
        for url, parse in ((USER_PAGE, from_user_page), (SITE_FEED, from_site_feed)):
            try:
                posts.update(parse(get(url)))
            except Exception as e:   # one source failing shouldn't stop the other
                print(f"{url}: {type(e).__name__}: {e}", file=sys.stderr)
    items = sorted(((w, u, t) for u, t, w in posts.values() if MATCH.search(t)), reverse=True)
    if not items:
        sys.exit("no reports parsed; leaving existing feed unchanged")
    body = "\n".join(
        "    <item>\n"
        f"      <title>{escape(t)}</title>\n"
        f"      <link>{escape(u)}</link>\n"
        f'      <guid isPermaLink="true">{escape(u)}</guid>\n'
        f"      <pubDate>{format_datetime(w, usegmt=True)}</pubDate>\n"
        "      <description>The Motte's monthly roundup of comments its users and "
        "moderators flagged as quality contributions.</description>\n"
        "    </item>" for w, u, t in items)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n  <channel>\n'
           "    <title>The Motte: Quality Contributions Reports (unofficial feed)</title>\n"
           f"    <link>{USER_PAGE}</link>\n"
           "    <description>Only the monthly Quality Contributions Report posts from "
           "The Motte. Not affiliated with The Motte.</description>\n"
           f'    <atom:link href="{SITE}{FEED}" rel="self" type="application/rss+xml"/>\n'
           "    <language>en</language>\n"
           f"    <lastBuildDate>{format_datetime(items[0][0], usegmt=True)}</lastBuildDate>\n"
           + body + "\n  </channel>\n</rss>\n")
    open(os.path.join(outdir, FEED), "w", encoding="utf-8").write(xml)
    print(f"wrote {len(items)} items to {FEED}")


if __name__ == "__main__":
    main(sys.argv)
