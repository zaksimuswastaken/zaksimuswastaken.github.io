#!/usr/bin/env python3
"""Gwern-style link archiving for the bog.

For every external link in the bog's posts (footer profile links, mail links and
links to this site excluded), this script:

  1. looks up the Wayback Machine's latest snapshot of the page
     (https://archive.org/wayback/available?url=...), and
  2. if there is none, asks Save Page Now to capture it
     (https://web.archive.org/save/<url>); the capture shows up on a later run.

For YouTube links it also saves the video's title and channel, since the
Wayback Machine usually keeps the page but not the video itself.

With --check it also requests every link to see whether it still works, so dead
links can be flagged on the page and listed in a report.

Results go to data/linkarchive.json, which linkarchive.js reads on each post to
add an "[archived]" link next to every archived external link.

Standard library only, like the feed scripts.

Usage:
  python3 scripts/linkarchive.py            # archive new links
  python3 scripts/linkarchive.py --check    # archive, then check every link for rot
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POSTS_DIR = os.path.join(ROOT, "bog")
DATA = os.path.join(ROOT, "data", "linkarchive.json")
REPORT = os.path.join(ROOT, "data", "linkrot-report.md")
SITE = "zaksimuswastaken.github.io"
UA = "zaksimuswastaken.github.io link archiver (+https://zaksimuswastaken.github.io)"

# Already archives, or not pages worth archiving.
SKIP_HOSTS = {"web.archive.org", "archive.org", "archive.today", "archive.ph", "archive.is", SITE}
SAVE_PAUSE = 15  # seconds between Save Page Now requests; anonymous captures are rate-limited
CHECK_PAUSE = 1

# Hosts that refuse automated requests even when the page is fine, so a failed
# check there says nothing about whether the link is dead.
BOT_HOSTILE = {"www.reddit.com", "old.reddit.com", "reddit.com", "twitter.com", "www.twitter.com",
               "x.com", "www.x.com", "www.instagram.com", "www.facebook.com", "discord.com"}


class LinkParser(HTMLParser):
    """Collects href values of <a> tags outside <footer>."""

    def __init__(self):
        super().__init__()
        self.links, self.footer_depth = [], 0

    def handle_starttag(self, tag, attrs):
        if tag == "footer":
            self.footer_depth += 1
        elif tag == "a" and not self.footer_depth:
            href = dict(attrs).get("href")
            if href:
                self.links.append(href.strip())

    def handle_endtag(self, tag):
        if tag == "footer" and self.footer_depth:
            self.footer_depth -= 1


def external_links():
    """Map each external URL to the posts that link it."""
    found = {}
    for name in sorted(os.listdir(POSTS_DIR)):
        if not name.endswith(".html"):
            continue
        p = LinkParser()
        with open(os.path.join(POSTS_DIR, name), encoding="utf-8", errors="replace") as f:
            p.feed(f.read())
        for href in p.links:
            u = urllib.parse.urlsplit(href)
            if u.scheme not in ("http", "https") or not u.netloc:
                continue
            if u.netloc.lower() in SKIP_HOSTS:
                continue
            url = urllib.parse.urlunsplit((u.scheme, u.netloc, u.path, u.query, ""))  # drop #fragment
            found.setdefault(url, set()).add(name)
    return found


def get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=timeout)


def snapshot(url):
    """Latest Wayback snapshot of url, or None."""
    q = urllib.parse.urlencode({"url": url})
    try:
        with get(f"https://archive.org/wayback/available?{q}") as r:
            closest = json.load(r).get("archived_snapshots", {}).get("closest") or {}
    except Exception as e:
        print(f"  availability lookup failed: {e}", file=sys.stderr)
        return None
    # A snapshot of an error page is no use as a fallback.
    if closest.get("available") and closest.get("url") and str(closest.get("status", "200"))[:1] in "23":
        return {"url": closest["url"].replace("http://", "https://", 1), "timestamp": closest.get("timestamp")}
    return None


YOUTUBE_HOSTS = {"www.youtube.com", "youtube.com", "m.youtube.com", "youtu.be"}


def video_identity(url):
    """Title and channel of a YouTube video, from YouTube's oEmbed service.

    Saved once, while the video still exists, so a dead link can still be
    identified and searched for: the Wayback Machine usually keeps the page
    but not the video.
    """
    q = urllib.parse.urlencode({"format": "json", "url": url})
    try:
        with get(f"https://www.youtube.com/oembed?{q}") as r:
            j = json.load(r)
        return {"title": j.get("title"), "channel": j.get("author_name"), "channel_url": j.get("author_url")}
    except Exception:
        return None


def request_capture(url):
    try:
        with get(f"https://web.archive.org/save/{url}", timeout=120) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:
        return str(e)


def check(url):
    """HTTP status of url (following redirects), or an error string."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as e:
        if e.code in (403, 405, 501):  # some servers refuse HEAD; retry with GET
            try:
                with get(url) as r:
                    return r.status
            except urllib.error.HTTPError as e2:
                return e2.code
            except Exception as e2:
                return str(e2)
        return e.code
    except Exception as e:
        return str(e)


def main():
    do_check = "--check" in sys.argv
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        with open(DATA, encoding="utf-8") as f:
            db = json.load(f)
    except FileNotFoundError:
        db = {}

    links = external_links()
    print(f"{len(links)} external links in {POSTS_DIR}")

    for url, posts in links.items():
        entry = db.setdefault(url, {})
        entry["posts"] = sorted(posts)
        if urllib.parse.urlsplit(url).netloc.lower() in YOUTUBE_HOSTS and not entry.get("title"):
            ident = video_identity(url)
            if ident and ident.get("title"):
                entry.update(ident)
                print(f"  video: {ident['title']} ({ident['channel']})")
        if not entry.get("snapshot"):
            snap = snapshot(url)
            if snap:
                entry["snapshot"], entry["snapshot_date"] = snap["url"], snap["timestamp"]
                print(f"  have snapshot: {url}")
            elif entry.get("capture_requested") != now:
                status = request_capture(url)
                entry["capture_requested"] = now
                print(f"  capture requested ({status}): {url}")
                time.sleep(SAVE_PAUSE)

    if do_check:
        for url in links:
            entry = db[url]
            status = check(url)
            host = urllib.parse.urlsplit(url).netloc.lower()
            entry["last_check"], entry["last_status"] = now, status
            entry["dead"] = (isinstance(status, int) and status in (404, 410)) or (
                not isinstance(status, int) and host not in BOT_HOSTILE)
            time.sleep(CHECK_PAUSE)

    # Forget links no post uses any more.
    for url in list(db):
        if url not in links:
            del db[url]

    os.makedirs(os.path.dirname(DATA), exist_ok=True)
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=1, sort_keys=True)
        f.write("\n")

    if do_check:
        rows = []
        for url, e in sorted(db.items()):
            st = e.get("last_status")
            ok = isinstance(st, int) and st < 400
            if not ok:
                note = "dead" if e.get("dead") else "check by hand (site may block automated checks)"
                what = f"{url} ({e['title']}, {e.get('channel')})" if e.get("title") else url
                rows.append(f"| {what} | {st} | {note} | {', '.join(e['posts'])} | {e.get('snapshot') or 'none yet'} |")
        with open(REPORT, "w", encoding="utf-8") as f:
            f.write(f"# Link rot report ({now})\n\n")
            f.write(f"{len(db)} external links checked; {len(rows)} did not answer normally.\n\n")
            if rows:
                f.write("| Link | Status | Verdict | Posts | Archived copy |\n|---|---|---|---|---|\n")
                f.write("\n".join(rows) + "\n")

    missing = sum(1 for e in db.values() if not e.get("snapshot"))
    print(f"done: {len(db) - missing} archived, {missing} waiting for a snapshot")


if __name__ == "__main__":
    main()
