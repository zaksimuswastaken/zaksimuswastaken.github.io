#!/usr/bin/env python3
"""Build an RSS feed of WHO Disease Outbreak News (DONs).

WHO publishes DONs only as a JSON API, not as RSS. This script turns the
newest items into RSS 2.0. If the fetch fails or returns no items, it exits
with an error and leaves the existing feed file untouched.

Usage: who_don_to_rss.py OUTPUT.xml [--input saved.json]
"""
import json, sys, urllib.request
from datetime import datetime, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

API = ("https://www.who.int/api/news/diseaseoutbreaknews"
       "?$orderby=PublicationDate%20desc&$top=30")
ITEM_URL = "https://www.who.int/emergencies/disease-outbreak-news/item/{}"
SELF_URL = "https://zaksimuswastaken.github.io/feeds/who-outbreaks.xml"


def load(argv):
    if "--input" in argv:
        with open(argv[argv.index("--input") + 1], encoding="utf-8") as f:
            return json.load(f)
    req = urllib.request.Request(API, headers={
        "User-Agent": "zaksimuswastaken.github.io feed builder",
        "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def rfc822(iso):
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return format_datetime(dt.astimezone(timezone.utc), usegmt=True)


def main(argv):
    out = argv[1]
    items = load(argv).get("value", [])
    items = [i for i in items if i.get("PublicationDate") and i.get("UrlName")]
    if not items:
        sys.exit("no items returned; leaving existing feed unchanged")
    items.sort(key=lambda i: i["PublicationDate"], reverse=True)

    parts = []
    for i in items:
        title = i.get("OverrideTitle") if i.get("UseOverrideTitle") else i.get("Title")
        body = i.get("Summary") or i.get("Overview") or ""
        if len(body) > 6000:
            body = body[:6000] + " …"
        link = ITEM_URL.format(i["UrlName"])
        parts.append(
            "    <item>\n"
            f"      <title>{escape(title or i['UrlName'])}</title>\n"
            f"      <link>{escape(link)}</link>\n"
            f"      <guid isPermaLink=\"false\">{escape(i.get('DonId') or i['UrlName'])}</guid>\n"
            f"      <pubDate>{rfc822(i['PublicationDate'])}</pubDate>\n"
            f"      <description>{escape(body)}</description>\n"
            "    </item>")

    # lastBuildDate = newest item's date, so the file only changes when
    # WHO publishes something (no empty commits every run)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        "    <title>WHO Disease Outbreak News (unofficial feed)</title>\n"
        "    <link>https://www.who.int/emergencies/disease-outbreak-news</link>\n"
        "    <description>WHO Disease Outbreak News, converted to RSS from WHO's "
        "public API. Not affiliated with WHO.</description>\n"
        f'    <atom:link href="{SELF_URL}" rel="self" type="application/rss+xml"/>\n'
        "    <language>en</language>\n"
        f"    <lastBuildDate>{rfc822(items[0]['PublicationDate'])}</lastBuildDate>\n"
        + "\n".join(parts) +
        "\n  </channel>\n</rss>\n")
    with open(out, "w", encoding="utf-8") as f:
        f.write(xml)
    print(f"wrote {len(items)} items to {out}")


if __name__ == "__main__":
    main(sys.argv)
