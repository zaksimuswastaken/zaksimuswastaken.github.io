#!/usr/bin/env python3
"""Build an RSS feed of new and revised Stanford Encyclopedia of Philosophy entries.

The SEP has no feed; its "What's New" page lists the last three months of
new and revised entries. This script parses that page. If it finds no
entries (fetch failed, or the page layout changed), it exits with an error
and leaves the existing feed untouched.

Usage: sep_new_to_rss.py OUTPUT.xml [--input saved.html]
"""
import re, sys, html, urllib.request
from datetime import datetime, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

PAGE = "https://plato.stanford.edu/new.html"
BASE = "https://plato.stanford.edu/"
SELF_URL = "https://zaksimuswastaken.github.io/feeds/sep-new.xml"


def load(argv):
    if "--input" in argv:
        return open(argv[argv.index("--input") + 1], encoding="utf-8").read()
    req = urllib.request.Request(PAGE, headers={"User-Agent": "zaksimuswastaken.github.io feed builder"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def parse(page):
    # flatten to text, keeping entry links as markers
    page = re.sub(r"(?is)<(script|style).*?</\1>", " ", page)
    page = re.sub(r'(?is)<a[^>]+href="([^"]*entries/[^"#]+)"[^>]*>(.*?)</a>',
                  lambda m: "\x01%s\x02%s\x03" % (m.group(1), re.sub("<[^>]+>", "", m.group(2))), page)
    text = html.unescape(re.sub(r"(?s)<[^>]+>", " ", page))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    out, seen = [], set()
    pat = re.compile(r"\x01([^\x02]+)\x02([^\x03]+)\x03(.{0,400}?)\[\s*(NEW|REVISED)\s*:\s*([A-Z][a-z]+\.? \d{1,2},? \d{4})\s*\]"
                     r"([^\x01]{0,300})", re.S)
    for m in pat.finditer(text):
        href, title, between, kind, date, after = m.groups()
        slug = re.search(r"entries/([^/]+)", href).group(1)
        d = None
        for fmt in ("%B %d, %Y", "%b %d, %Y", "%b. %d, %Y", "%B %d %Y"):
            try:
                d = datetime.strptime(date.replace(",", ", ").replace(",  ", ", "), fmt); break
            except ValueError:
                pass
        if d is None or (slug, kind, date) in seen:
            continue
        seen.add((slug, kind, date))
        authors = between.strip().strip("()").strip()
        changes = ""
        cm = re.search(r"Changes to:\s*([^\n]{0,200})", after)
        if cm:
            changes = cm.group(1).strip()
        out.append(dict(slug=slug, title=title.strip(), kind=kind, date=d.replace(tzinfo=timezone.utc),
                        authors=authors, changes=changes))
    return out


def main(argv):
    entries = parse(load(argv))
    if not entries:
        sys.exit("no entries parsed; leaving existing feed unchanged")
    entries.sort(key=lambda e: e["date"], reverse=True)
    items = []
    for e in entries:
        label = "New" if e["kind"] == "NEW" else "Revised"
        desc = f"{label} entry"
        if e["authors"]:
            desc += f" by {e['authors']}"
        if e["changes"]:
            desc += f". Changes to: {e['changes']}"
        link = f"{BASE}entries/{e['slug']}/"
        items.append(
            "    <item>\n"
            f"      <title>{escape(label + ': ' + e['title'])}</title>\n"
            f"      <link>{escape(link)}</link>\n"
            f"      <guid isPermaLink=\"false\">sep-{escape(e['slug'])}-{e['kind'].lower()}-{e['date']:%Y%m%d}</guid>\n"
            f"      <pubDate>{format_datetime(e['date'], usegmt=True)}</pubDate>\n"
            f"      <description>{escape(desc)}</description>\n"
            "    </item>")
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n  <channel>\n'
           "    <title>Stanford Encyclopedia of Philosophy: new and revised entries (unofficial feed)</title>\n"
           f"    <link>{PAGE}</link>\n"
           "    <description>New and revised SEP entries, converted to RSS from the SEP's What's New page. Not affiliated with the SEP.</description>\n"
           f'    <atom:link href="{SELF_URL}" rel="self" type="application/rss+xml"/>\n'
           "    <language>en</language>\n"
           f"    <lastBuildDate>{format_datetime(entries[0]['date'], usegmt=True)}</lastBuildDate>\n"
           + "\n".join(items) + "\n  </channel>\n</rss>\n")
    open(argv[1], "w", encoding="utf-8").write(xml)
    print(f"wrote {len(entries)} entries to {argv[1]}")


if __name__ == "__main__":
    main(sys.argv)
