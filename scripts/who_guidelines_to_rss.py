#!/usr/bin/env python3
"""Build an RSS feed of WHO guidelines, vaccine papers and medicine lists.

WHO's guidelines page has no feed and leaves many guidelines out, so this reads
WHO's public publications API instead. It asks for titles that mention a
guideline, recommendation or position paper, or name the essential medicines,
antibiotic (AWaRe) or priority pathogen lists. It keeps what WHO tags as
guidance plus a few named types, and drops side documents (annexes, summaries,
implementation guides, toolkits).
If the fetch fails or nothing is left, it exits with an error and leaves the
existing feed untouched.

Usage: who_guidelines_to_rss.py OUTPUT.xml [--input saved.json]
"""
import json, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

API = "https://www.who.int/api/hubs/publications?" + urllib.parse.urlencode({
    # case matters here, so some words are matched without their first letter
    "$filter": " or ".join(f"contains(Title,'{w}')" for w in (
        "uideline", "ecommendation", "position paper", "Model List of Essential",
        "AWaRe", "priority pathogens list")),
    "$orderby": "PublicationDateAndTime desc",
    "$top": "100",
    "$select": "Title,UrlName,PublicationDateAndTime,Tag,Summary",
}, quote_via=urllib.parse.quote, safe="$,()'")
ITEM_URL = "https://www.who.int/publications/i/item/{}"
SELF_URL = "https://zaksimuswastaken.github.io/feeds/who-guidelines.xml"
KEEP_TAGS = {"guideline", "guidance (normative)"}
SIDE = re.compile(r"\bannex\b|executive summary|summary of recommendations"
                  r"|implementation guide|derivative product|adaptation kit"
                  r"|toolkit|^overview of", re.I)
KEEP_TITLES = re.compile(
    r"position paper|living guideline|^WHO (consolidated )?guidelines?\b"
    r"|^WHO (updated )?recommendations?\b|model list of essential"
    r"|AWaRe .*classification|priority pathogens list"
    r"|strategic advisory group of experts on immunization", re.I)


def load(argv):
    if "--input" in argv:
        with open(argv[argv.index("--input") + 1], encoding="utf-8") as f:
            return json.load(f)
    req = urllib.request.Request(API, headers={
        "User-Agent": "zaksimuswastaken.github.io feed builder",
        "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def wanted(i):
    title, tag = " ".join((i.get("Title") or "").split()), (i.get("Tag") or "").lower()
    if not (title and i.get("UrlName") and i.get("PublicationDateAndTime")):
        return False
    if SIDE.search(title):
        return False
    # some real guidance carries other tags, such as "Technical document"
    return tag in KEEP_TAGS or bool(KEEP_TITLES.search(title))


def rfc822(iso):
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return format_datetime(dt.astimezone(timezone.utc), usegmt=True)


def main(argv):
    out = argv[1]
    items = [i for i in load(argv).get("value", []) if wanted(i)]
    if not items:
        sys.exit("no guidelines returned; leaving existing feed unchanged")
    items.sort(key=lambda i: i["PublicationDateAndTime"], reverse=True)

    parts = []
    for i in items:
        link = ITEM_URL.format(i["UrlName"])
        # updated guidelines (such as malaria) can keep the same address, so
        # the date is part of the id: a new date shows up as a new item
        guid = f"{link}#{i['PublicationDateAndTime'][:10]}"
        parts.append(
            "    <item>\n"
            f"      <title>{escape(' '.join(i['Title'].split()))}</title>\n"
            f"      <link>{escape(link)}</link>\n"
            f"      <guid isPermaLink=\"false\">{escape(guid)}</guid>\n"
            f"      <pubDate>{rfc822(i['PublicationDateAndTime'])}</pubDate>\n"
            f"      <description>{escape(i.get('Summary') or '')}</description>\n"
            "    </item>")
    # lastBuildDate = newest item's date, so the file changes only when WHO
    # publishes something new
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        "    <title>WHO guidelines (unofficial feed)</title>\n"
        "    <link>https://www.who.int/publications/who-guidelines</link>\n"
        "    <description>New WHO guidelines, vaccine position papers and medicine lists, "
        "converted to RSS from WHO's public API. Not affiliated with WHO."
        "</description>\n"
        f'    <atom:link href="{SELF_URL}" rel="self" type="application/rss+xml"/>\n'
        "    <language>en</language>\n"
        f"    <lastBuildDate>{rfc822(items[0]['PublicationDateAndTime'])}</lastBuildDate>\n"
        + "\n".join(parts) + "\n  </channel>\n</rss>\n")
    with open(out, "w", encoding="utf-8") as f:
        f.write(xml)
    print(f"wrote {len(items)} items to {out}")


if __name__ == "__main__":
    main(sys.argv)
