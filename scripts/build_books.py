#!/usr/bin/env python3
"""Builds the "everything written" book pages from data/books.csv.

Each row of the CSV is one book on one page, so a book on two pages has two rows.
The "page" column is the page's title. Each page goes in
archivedstuff/everythingwritten/, with its books sorted by author, then title.

The "index" column says which list the page belongs to: "question" pages are listed
on booksbyquestion.html and "tradition" pages on booksbytradition.html, in the order
they first appear.

The "route" column says where a book's link goes:
  hosted   a copy in archivedstuff/everythingwritten/texts/
  linked   a free edition on another site
  library  a library search, for books that aren't free anywhere

A hosted book must be public domain in the US, where GitHub is: its edition_year
(the year that edition or translation was first published) must be more than 95
years ago. The build stops if a hosted book fails that test or its file is missing.

edition_year and note are for keeping track and never show on the page.

Standard library only, like the other scripts.

Usage:
  python3 scripts/build_books.py
"""

import csv
import os
import re
import sys
import unicodedata
from datetime import date
from html import escape as escape_html

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "books.csv")
OUT = os.path.join(ROOT, "archivedstuff", "everythingwritten")

PAGE = """<!DOCTYPE html>
<html>





<head>
	<!-- Google tag (gtag.js) -->
	<script async src="https://www.googletagmanager.com/gtag/js?id=G-DT09DF93J5"></script>
	<script>
		window.dataLayer = window.dataLayer || [];
		function gtag(){{dataLayer.push(arguments);}}
		gtag('js', new Date());
		
		gtag('config', 'G-DT09DF93J5');
	</script>

    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
	<!-- embed metadata -->
	<meta property="og:type" content="website">
	<meta property="og:title" content="{title}">
	
	<link rel="stylesheet" href="../00000OldBone.css">

	<title>{title}</title>
</head>





<!-- built by scripts/build_books.py from data/books.csv: edit those, not this page -->
<body>
	<header>
		<p><a href="../../index.html"><i>back to home</i></a></p>
		<p style="margin-left: 5px;"><a href="../archivehub.html"><i>back to archive hub</i></a></p>
{back}		<h1>{title}</h1>
	</header>
	
	<br>
{intro}		<ul>
{items}
		</ul>
</body>
	
	
	
	
	
<footer>
	<hr>
	<a href="https://www.youtube.com/@ZAKS1MUS">YouTube</a>
	<br><a href="https://www.twitter.com/ZAKS1MUS">X (Twitter)</a> | <a href="https://old.reddit.com/user/zaks1mus">Reddit</a>
	<br><a href="mailto:z4ksimus@gmail.com">z4ksimus@gmail.com</a> | <a href="https://discord.com/users/138312860722790400">Discord</a>
</footer>





</html>
"""


INDEXES = {
    "question": ("booksbyquestion.html", "Books by Question"),
    "tradition": ("booksbytradition.html", "Books by Tradition"),
}
BACK = '\t\t<p style="margin-left: 10px;"><a href="{}"><i>back to {}</i></a></p>\n'
INTRO = "\t<p>Sorted alphabetically by author last name, first name, then book title.</p>\n"


def escape(text):
    return escape_html(text, quote=False)


def problem(row):
    """What is wrong with a row, or None."""
    if row["index"] not in INDEXES:
        return f"index is {row['index']!r}, not {' or '.join(INDEXES)}"
    if row["route"] not in ("hosted", "linked", "library"):
        return f"route is {row['route']!r}, not hosted, linked or library"
    if not row["link"]:
        return "no link"
    if row["route"] == "hosted":
        if not row["edition_year"].isdigit():
            return "a hosted book needs an edition_year"
        if date.today().year - int(row["edition_year"]) <= 95:
            return f"this edition is from {row['edition_year']}, so it may still be under US copyright"
        if not os.path.isfile(os.path.join(OUT, row["link"].split("#")[0])):
            return f"{row['link']} is missing"
    return None


def item(row):
    if row["route"] == "library" and "no free copy" in row["note"]:
        details = "no free copy found: find it in a library"
    elif row["route"] == "library":
        details = "still under copyright: find it in a library"
    elif row["translator"]:
        details = f"{row['translator']}'s translation, {row['source']}"
    else:
        details = row["source"]
    author = f"<b>{escape(row['author'])}</b> - " if row["author"] else ""
    return (f'\t\t\t<li><a href="{escape_html(row["link"])}">{author}<i>{escape(row["title"])}</i></a> '
            f'({escape(details)})</li>')


def sort_key(row):
    """Author, then title, ignoring case and accents, with "Books 9" before "Books 27".
    Books without an author come first."""
    text = unicodedata.normalize("NFD", f"{row['author']}\n{row['title']}")
    plain = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"\d+", lambda number: number.group().zfill(6), plain)


def write(name, title, items, back="", intro=""):
    with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
        f.write(PAGE.format(title=escape(title), back=back, intro=intro, items="\n".join(items)))


def main():
    with open(DATA, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    problems = [f"{r['author']}, {r['title']}: {p}" for r in rows if (p := problem(r))]
    if problems:
        sys.exit("Nothing built.\n" + "\n".join(problems))

    pages = {}
    for r in rows:
        pages.setdefault((r["index"], r["page"]), []).append(r)
    links = {index: [] for index in INDEXES}
    for (index, page), books in pages.items():
        name = re.sub(r"[^a-z0-9]", "", page.lower()) + ".html"
        index_name, index_title = INDEXES[index]
        back = BACK.format(index_name, index_title.lower())
        write(name, page, map(item, sorted(books, key=sort_key)), back, INTRO)
        links[index].append(f'\t\t\t<li><a href="{name}">{escape(page)}</a></li>')
        print(f"{name}: {len(books)} books")
    for index, (name, title) in INDEXES.items():
        write(name, title, links[index])


if __name__ == "__main__":
    main()
