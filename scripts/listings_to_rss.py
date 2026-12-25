#!/usr/bin/env python3
"""Build RSS feeds from publication lists that have no working feed.

ISMP Canada          its WordPress API gives titles and dates (English only)
UCalgary SPP         its list links start with a date, e.g. "2026-12-17 Title"
Auditor General      its report links contain year and month, e.g. "-202612-";
                     new items get the day they first appear here, and the
                     backlog is dated to the 1st of the month

If a source fails or yields nothing, its feed is left untouched and the others
still run; the script then exits with an error.

Usage: listings_to_rss.py OUTPUT_DIR
"""
import html, json, os, re, sys, urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin
from xml.etree import ElementTree
from xml.sax.saxutils import escape

SITE = "https://zaksimuswastaken.github.io/feeds/"
ITEMS = 40       # most items to keep in a feed


def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (zaksimuswastaken.github.io feed builder)",
        "Accept": "text/html,application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


class Links(HTMLParser):
    """Collect every link as (href, text)."""
    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        self.href, self.text, self.found = None, [], []
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href, self.text = dict(attrs).get("href"), []

    def handle_data(self, data):
        if self.href:
            self.text.append(data + " ")

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.found.append((self.href, " ".join("".join(self.text).split())))
            self.href = None


def day(y, m, d=1):
    return datetime(int(y), int(m), int(d), 12, tzinfo=timezone.utc)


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


def ismp(url):
    for b in json.loads(fetch(url)):
        if "/fr/" not in b["link"]:
            when = datetime.fromisoformat(b["date_gmt"]).replace(tzinfo=timezone.utc)
            yield when, html.unescape(b["title"]["rendered"]), b["link"]


def ucalgary(url):
    for href, text in Links(fetch(url)).found:
        if m := re.match(r"(20\d\d)-(\d\d)-(\d\d) (.+)", text):
            yield day(*m.groups()[:3]), m[4], urljoin(url, href)


def auditor(url):
    for href, text in Links(fetch(url)).found:
        m = re.search(r"/audit-reports/(?:[^/]*-)?(20\d\d)(0[1-9]|1[0-2])-[^/]+$", href)
        if m and text:
            yield day(m[1], m[2]), text, urljoin(url, href)


SOURCES = {     # file name: (reader, address to read, public page, title, about)
    "ismp-canada": (
        ismp,
        "https://ismpcanada.ca/wp-json/wp/v2/bulletin?per_page=60"
        "&_fields=date_gmt,link,title",
        "https://ismpcanada.ca/safety-bulletins/",
        "ISMP Canada Safety Bulletins (unofficial feed)",
        "Medication-error bulletins from ISMP Canada."),
    "ucalgary-spp": (
        ucalgary, "https://spp.ucalgary.ca/publications",
        "https://spp.ucalgary.ca/publications",
        "UCalgary School of Public Policy (unofficial feed)",
        "Publications from the University of Calgary's School of Public Policy."),
    "auditor-general-canada": (
        auditor,
        "https://www.canada.ca/en/auditor-general/our-work/audit-reports.html",
        "https://www.canada.ca/en/auditor-general/our-work/audit-reports.html",
        "Auditor General of Canada reports (unofficial feed)",
        "Reports from the Auditor General of Canada, dated by when they first appeared here (older ones to the 1st of the month)."),
}


def build(path, name, reader, url, page, title, about):
    seen, items = set(), []
    for item in reader(url):
        if item[2] not in seen:
            seen.add(item[2])
            items.append(item)
    if not items:
        raise ValueError("no items found")
    if reader is auditor:
        old = old_dates(path)
        items = [(settle(w, link, old), t, link) for w, t, link in items]
    items.sort(key=lambda i: i[0], reverse=True)
    del items[ITEMS:]
    parts = [
        "    <item>\n"
        f"      <title>{escape(' '.join(t.split()))}</title>\n"
        f"      <link>{escape(link)}</link>\n"
        f"      <guid isPermaLink=\"true\">{escape(link)}</guid>\n"
        f"      <pubDate>{format_datetime(when, usegmt=True)}</pubDate>\n"
        "    </item>" for when, t, link in items]
    # lastBuildDate = newest item's date, so the file changes only when the
    # list does
    return len(items), (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        f"    <title>{escape(title)}</title>\n"
        f"    <link>{page}</link>\n"
        f"    <description>{escape(about)} Converted to RSS from its website; "
        "not affiliated.</description>\n"
        f'    <atom:link href="{SITE}{name}.xml" rel="self" type="application/rss+xml"/>\n'
        "    <language>en</language>\n"
        f"    <lastBuildDate>{format_datetime(items[0][0], usegmt=True)}</lastBuildDate>\n"
        + "\n".join(parts) + "\n  </channel>\n</rss>\n")


def main(argv):
    failed = []
    for name, source in SOURCES.items():
        path = os.path.join(argv[1], name + ".xml")
        try:
            n, xml = build(path, name, *source)
        except Exception as e:      # one bad source shouldn't stop the rest
            print(f"{name}: {type(e).__name__}: {e}; feed unchanged", file=sys.stderr)
            failed.append(name)
            continue
        with open(path, "w", encoding="utf-8") as f:
            f.write(xml)
        print(f"wrote {n} items to {name}.xml")
    if failed:
        sys.exit("failed: " + ", ".join(failed))


if __name__ == "__main__":
    main(sys.argv)
