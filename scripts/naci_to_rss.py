#!/usr/bin/env python3
"""Build an RSS feed of NACI statements (Canada's vaccine advisory committee).

NACI's page lists "Publications from past 6 months" as nested bullets: a month,
then a PDF, then its web summary. It offers email updates but no feed. The page
gives months only, so new items get the day they first appear here, and the
ones listed when the feed began are dated to the 1st of the month.
If the fetch fails or that section is missing, this exits with an error. If the
section is there but empty (a quiet half-year), it says so and exits cleanly.
Either way the existing feed is left untouched.

Usage: naci_to_rss.py OUTPUT.xml [--input saved.html]
"""
import re, sys, urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin
from xml.etree import ElementTree
from xml.sax.saxutils import escape

PAGE = ("https://www.canada.ca/en/public-health/services/immunization/"
        "national-advisory-committee-on-immunization-naci.html")
SELF_URL = "https://zaksimuswastaken.github.io/feeds/naci.xml"
SECTION = "publications from past 6 months"
MONTHS = ("January February March April May June July August September "
          "October November December").split()
MONTH = re.compile(rf"^({'|'.join(MONTHS)}) (\d{{4}})$")


def settle(when, link, old):
    """Date for an item whose source gives only a month.

    Keep the date an earlier run gave it. If it is new since the last run, use
    today, so readers and digests that go by date don't miss it. Otherwise (the
    first run, or an old item) use the 1st of the month.
    """
    now = datetime.now(timezone.utc).replace(microsecond=0)
    if link in old:
        return old[link]
    return now if old and now - when < timedelta(days=62) else when


def old_dates(path):
    """Dates in the feed as it stands, by item id."""
    try:
        items = ElementTree.parse(path).iter("item")
    except (OSError, ElementTree.ParseError):
        return {}
    return {i.findtext("guid"): parsedate_to_datetime(i.findtext("pubDate"))
            for i in items}


def squash(s):
    return " ".join(s.split())


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.heading = self.link = self.when = None
        self.inside = self.found = False
        self.items = []     # [date, month text, title, main link, summary link]

    def handle_starttag(self, tag, attrs):
        if re.fullmatch(r"h[1-6]", tag):
            self.heading = []
        elif tag == "a" and self.inside:
            self.link = [dict(attrs).get("href") or "", []]

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)
        elif self.link:
            self.link[1].append(data)
        elif self.inside and (m := MONTH.match(squash(data))):
            self.when = (datetime(int(m[2]), MONTHS.index(m[1]) + 1, 1, 12,
                                  tzinfo=timezone.utc), m[0])

    def handle_endtag(self, tag):
        if re.fullmatch(r"h[1-6]", tag) and self.heading is not None:
            self.inside = SECTION in squash("".join(self.heading)).lower()
            self.found |= self.inside
            self.heading = None
        elif tag == "a" and self.link:
            href, text = self.link[0], squash("".join(self.link[1]))
            self.link = None
            if not (href and text and self.when):
                return
            href = urljoin(PAGE, href)
            if text.lower().startswith("summary") and self.items \
                    and not self.items[-1][4]:
                self.items[-1][4] = href
            else:
                title = re.sub(r"\s*\(PDF[^)]*\)$", "", text)
                self.items.append([*self.when, title, href, None])


def load(argv):
    if "--input" in argv:
        with open(argv[argv.index("--input") + 1], encoding="utf-8") as f:
            return f.read()
    req = urllib.request.Request(PAGE, headers={
        "User-Agent": "zaksimuswastaken.github.io feed builder",
        "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def main(argv):
    out = argv[1]
    page = Page()
    page.feed(load(argv))
    if not page.found:
        sys.exit("section not found; leaving existing feed unchanged")
    if not page.items:
        print("nothing published in the past 6 months; feed unchanged")
        return
    old = old_dates(out)
    items = [[settle(i[0], i[3], old), *i[1:]] for i in page.items]
    items.sort(key=lambda i: i[0], reverse=True)

    parts = []
    for when, month, title, link, summary in items:
        desc = f"Published {month}."
        if summary:
            desc += f' <a href="{escape(summary)}">Summary</a> | <a href="{escape(link)}">Full PDF</a>'
        parts.append(
            "    <item>\n"
            f"      <title>{escape(title)}</title>\n"
            f"      <link>{escape(summary or link)}</link>\n"
            f"      <guid isPermaLink=\"true\">{escape(link)}</guid>\n"
            f"      <pubDate>{format_datetime(when, usegmt=True)}</pubDate>\n"
            f"      <description>{escape(desc)}</description>\n"
            "    </item>")
    # lastBuildDate = newest item's date, so the file changes only when the
    # list does
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        "    <title>NACI vaccine statements, Canada (unofficial feed)</title>\n"
        f"    <link>{PAGE}</link>\n"
        "    <description>Statements from Canada's National Advisory Committee on "
        "Immunization, converted to RSS from its publications page. Not affiliated "
        "with NACI or the Government of Canada.</description>\n"
        f'    <atom:link href="{SELF_URL}" rel="self" type="application/rss+xml"/>\n'
        "    <language>en</language>\n"
        f"    <lastBuildDate>{format_datetime(items[0][0], usegmt=True)}</lastBuildDate>\n"
        + "\n".join(parts) + "\n  </channel>\n</rss>\n")
    with open(out, "w", encoding="utf-8") as f:
        f.write(xml)
    print(f"wrote {len(items)} items to {out}")


if __name__ == "__main__":
    main(sys.argv)
