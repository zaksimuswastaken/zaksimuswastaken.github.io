#!/usr/bin/env python3
"""Build RSS feeds from Gwern.net's "newest" page.

Gwern stopped cross-posting his newsletter to Substack in 2021, and his site
has no feed. Its /doc/newest/ page lists his newest writings ("Gwern"
section) and newest annotated links ("Links" section). This script turns
each section into its own feed.

Undated items get the date this script first saw them, kept in a small state
file, so items don't re-sort or re-appear. If parsing finds nothing, it exits
with an error and leaves existing feeds untouched.

The newest page also relists old essays whenever Gwern revises them, each
with a fresh first-seen date. The writings feed keeps only items whose byline
year ("Gwern 2014") is the year they were first seen, or the year before when
first seen in January; older revisions are left out and logged.

Usage: gwern_newest_to_rss.py OUTDIR [--input saved.html] [--debug]
"""
import json, os, re, sys, html, urllib.request
from datetime import datetime, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

PAGE = "https://gwern.net/doc/newest/index"
SITE = "https://zaksimuswastaken.github.io/feeds/"
FEEDS = {
    "gwern": ("gwern-writings.xml", "Gwern.net: newest writings (unofficial feed)",
              "New and updated essays on Gwern.net, from its newest-links page."),
    "links": ("gwern-links.xml", "Gwern.net: newest annotated links (unofficial feed)",
              "Papers and pages Gwern has newly annotated, from Gwern.net's newest-links page."),
}


def load(argv):
    if "--input" in argv:
        return open(argv[argv.index("--input") + 1], encoding="utf-8").read()
    req = urllib.request.Request(PAGE, headers={"User-Agent": "zaksimuswastaken.github.io feed builder"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def section(page, name):
    """Return the HTML of the section whose id or heading is `name`."""
    m = re.search(r'<section[^>]*\bid="%s"[^>]*>' % name, page, re.I)
    if not m:
        m = re.search(r"<h[1-3][^>]*>\s*(?:<a[^>]*>)?\s*%s\s*(?:</a>)?\s*</h[1-3]>" % name, page, re.I)
    if not m:
        return ""
    start = m.end()
    others = [n for n in ("see-also", "gwern", "links", "miscellaneous", "link-bibliography", "backlinks", "similars") if n != name]
    nxt = re.search(r'<section[^>]*\bid="(?:%s)"' % "|".join(others), page[start:], re.I)
    if not nxt:
        nxt = re.search(r"<h[1-3][^>]*>\s*(?:<a[^>]*>)?\s*(?:%s)\s*(?:</a>)?\s*</h[1-3]>"
                        % "|".join(o.replace("-", " ") for o in others), page[start:], re.I)
    return page[start: start + nxt.start()] if nxt else page[start:]


def items(sec):
    """Each item is a level-2 <section> headed by: “Title”, Author(s) Year."""
    out, seen = [], set()
    for body in re.findall(r'(?is)<section[^>]*class="level2"[^>]*>(.*?)</section>', sec):
        h2 = re.search(r"(?is)<h2[^>]*>(.*?)</h2>", body)
        if not h2:
            continue
        head = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", h2.group(1)))).strip()
        m = re.match(r"[“\"](.+?)[”\"]\s*,\s*(.*\b(1[89]\d\d|20\d\d)\w?)\s*$", head)
        if not m:          # no “Title”, Author Year byline: author homepages etc.
            continue
        title, byline = m.group(1).strip(), m.group(2).strip()
        rest = body[h2.end():]
        a = re.search(r'(?is)<a[^>]+href="([^"]+)"', rest)
        if not a:
            continue
        href = a.group(1)
        if href in ("/todo",) or href.startswith("#"):
            continue
        if href.startswith("/"):
            href = "https://gwern.net" + href
        if href in seen:
            continue
        seen.add(href)
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", rest))).strip()
        if text.startswith(title):
            text = text[len(title):].strip()
        desc = byline + (". " + text[:400] if text else "")
        d = re.search(r"(20\d\d)-(\d\d)-(\d\d)", href)
        out.append(dict(href=href, title=title, extra=desc, year=int(m.group(3)),
                        date=datetime(int(d[1]), int(d[2]), int(d[3]), tzinfo=timezone.utc) if d else None))
    return out


def is_new(item, state):
    """True if the byline year fits the date this item was first seen."""
    seen = datetime.fromisoformat(state[item["href"]])
    return item["year"] >= seen.year - (1 if seen.month == 1 else 0)


def main(argv):
    outdir = argv[1]
    page = load(argv)
    if "--structure" in argv:
        print("page length", len(page))
        print("sections:", re.findall(r'<section[^>]*\bid="([^"]+)"', page)[:40])
        print("headings:", [re.sub("<[^>]+>", "", h)[:40] for h in re.findall(r"(?is)<h[1-3][^>]*>.*?</h[1-3]>", page)][:40])
        i = page.find("Gwern", page.find("<body"))
        for key in ("id=\"gwern\"", ">Gwern<", "id=\"links\"", ">Links<"):
            j = page.find(key); print(key, j)
            if j > 0: print(repr(page[j-200:j+1200]))
        return
    state_path = os.path.join(outdir, "gwern-state.json")
    state = json.load(open(state_path)) if os.path.exists(state_path) else {}
    now = datetime.now(timezone.utc).replace(microsecond=0)
    total = 0
    for key, (fname, title, desc) in FEEDS.items():
        its = items(section(page, key))
        if "--debug" in argv:
            print(key, len(its))
            for i in its[:5]:
                print("  ", i["title"][:70], "|", i["href"][:70], "|", i["date"], "|", i["extra"][:60])
        if not its:
            print(f"warning: no items in section {key}")
            continue
        total += len(its)
        for i in its:
            if i["date"] is None:
                i["date"] = datetime.fromisoformat(state.setdefault(i["href"], now.isoformat()))
            else:
                state.setdefault(i["href"], i["date"].isoformat())
        if key == "gwern":
            new = [i for i in its if is_new(i, state)]
            for i in its:
                if i not in new:
                    print(f"skipped old essay: {i['title'][:60]} ({i['year']}, relisted {state[i['href']][:10]})")
            its = new
        its.sort(key=lambda i: i["date"], reverse=True)
        built = its[0]["date"] if its else now
        body = "\n".join(
            "    <item>\n"
            f"      <title>{escape(i['title'])}</title>\n"
            f"      <link>{escape(i['href'])}</link>\n"
            f"      <guid isPermaLink=\"true\">{escape(i['href'])}</guid>\n"
            f"      <pubDate>{format_datetime(i['date'], usegmt=True)}</pubDate>\n"
            f"      <description>{escape(i['extra'])}</description>\n"
            "    </item>" for i in its)
        xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n  <channel>\n'
               f"    <title>{escape(title)}</title>\n    <link>{PAGE}</link>\n"
               f"    <description>{escape(desc)} Not affiliated with Gwern.net.</description>\n"
               f'    <atom:link href="{SITE}{fname}" rel="self" type="application/rss+xml"/>\n'
               f"    <language>en</language>\n    <lastBuildDate>{format_datetime(built, usegmt=True)}</lastBuildDate>\n"
               + (body + "\n" if body else "") + "  </channel>\n</rss>\n")
        open(os.path.join(outdir, fname), "w", encoding="utf-8").write(xml)
        print(f"wrote {len(its)} items to {fname}")
    if not total:
        sys.exit("no items parsed; leaving existing feeds unchanged")
    json.dump(state, open(state_path, "w"), indent=0, sort_keys=True)


if __name__ == "__main__":
    main(sys.argv)
