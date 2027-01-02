#!/usr/bin/env python3
"""Build RSS feeds of new clinical guidelines and policy reviews from PubMed.

PubMed can make its own RSS feeds, but it blocks many automated readers from
opening them. This runs the same searches through NCBI's public E-utilities API
and writes one feed per search. PubMed often leaves the "Practice Guideline"
label off, so the searches match title words too.
Items are dated by when this script first saw them in a search's results,
not by when they entered PubMed. PubMed adds article-type labels (trial,
review, guideline) weeks after an article arrives, so an article can join a
filtered search long after its PubMed date; dating it by that old date would
hide it from a reader that only looks at the last day's items. First-seen
dates are kept in pubmed-state.json. A feed's first run seeds every current
item with its PubMed date, so the backlog doesn't arrive all at once.
If a search fails, that feed is left untouched and the others still run; the
script then exits with an error.

Usage: pubmed_to_rss.py OUTPUT_DIR
"""
import html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

API = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
SITE = "https://zaksimuswastaken.github.io/feeds/"
ITEMS = 50
TRIES = 3
NOISE = "NOT (comment[pt] OR editorial[pt] OR letter[pt])"
PHRASES = ('(practice guideline[pt] OR (("practice guideline"[ti] OR '
           '"practice guidelines"[ti] OR "clinical guideline"[ti]) ' + NOISE + "))")


# The [pt] labels arrive weeks late, so title words catch new articles the
# day they enter PubMed; the labels still catch the rest once added.
EVIDENCE = ("((Randomized Controlled Trial[pt] OR Systematic Review[pt] OR Meta-Analysis[pt] "
            "OR Practice Guideline[pt] OR randomized[ti] OR randomised[ti] OR trial[ti] "
            'OR "systematic review"[ti] OR meta-analysis[ti] OR guideline[ti] OR guidelines[ti]) '
            + NOISE + ' NOT ("published erratum"[pt] OR news[pt]))')


def journals(names):
    return "(" + " OR ".join(f'"{n.strip()}"[jour]' for n in names.split(";")) + ")"


FEEDS = {
    "guidelines-infectious-disease": (
        "Guidelines: infectious disease (PubMed)",
        "(practice guideline[pt] OR ((guideline[ti] OR guidelines[ti] OR guidance[ti]) "
        + NOISE + ")) AND " + journals(
            "Clin Infect Dis; Infect Control Hosp Epidemiol; Clin Microbiol Infect")),
    "guidelines-canadian": (
        "Guidelines: Canadian (PubMed)",
        '((practice guideline[pt] OR "practice guideline"[ti] OR "practice guidelines"[ti] '
        'OR "Canadian guideline"[ti] OR "Canadian guidelines"[ti]) AND '
        "(Canada[ti] OR Canadian[ti] OR " + journals(
            "CMAJ; Can Commun Dis Rep; Can J Cardiol; Can J Diabetes; "
            "J Obstet Gynaecol Can; Can J Psychiatry; Can Fam Physician; "
            "Can J Hosp Pharm; J Assoc Med Microbiol Infect Dis Can") + ")) "
        'OR ("Can Commun Dis Rep"[jour] AND (NACI[ti] OR "National Advisory Committee on '
        'Immunization"[ti] OR guideline[ti] OR guidance[ti] OR recommendations[ti])) '
        "OR (" + journals("Can Pharm J (Ott); Paediatr Child Health")
        + " AND (practice guideline[pt] OR guideline[ti] OR guidelines[ti] OR guidance[ti]))"),
    "guidelines-us-societies": (
        "Guidelines: major US societies (PubMed)",
        "(" + PHRASES + " AND " + journals(
            "Diabetes Care; Circulation; J Am Coll Cardiol; Chest; J Am Geriatr Soc; "
            "JAMA; Stroke; Hypertension; Hepatology") + ") "
        'OR ("Beers Criteria"[ti] AND "J Am Geriatr Soc"[jour]) '
        'OR ("Standards of Care"[ti] AND "Diabetes Care"[jour])'),
    "guidelines-other-specialties": (
        "Guidelines: other specialties (PubMed)",
        "(" + PHRASES + " AND " + journals(
            "Kidney Int; Blood Adv; Am J Respir Crit Care Med; Crit Care Med; "
            "Gastroenterology; Am J Gastroenterol; J Clin Endocrinol Metab; "
            "Arthritis Rheumatol; Neurology; Am J Psychiatry; Pediatrics; "
            "Obstet Gynecol; Ann Intern Med; Am J Health Syst Pharm; J Clin Oncol") + ") "
        "OR ((guideline[ti] AND " + journals("J Clin Oncol; Blood Adv; Crit Care Med") + ") "
        + NOISE + ') OR ((guidelines[ti] AND "Crit Care Med"[jour]) ' + NOISE + ")"),
    "guidelines-european": (
        "Guidelines: European societies (PubMed)",
        "((practice guideline[pt] OR ((guideline[ti] OR guidelines[ti]) " + NOISE + ")) AND "
        + journals("BMJ; Eur Heart J; Eur Respir J; Diabetologia; J Hepatol; "
                   "Intensive Care Med; J Antimicrob Chemother; Ann Rheum Dis; Gut") + ") "
        'OR ("Ann Rheum Dis"[jour] AND EULAR[ti] AND recommendations[ti])'),
    "campbell-reviews": (
        "Campbell Systematic Reviews (PubMed)",
        '"Campbell Syst Rev"[jour] NOT protocol[ti]'),
    "australian-prescriber": (
        "Australian Prescriber (PubMed)",
        '"Aust Prescr"[jour]'),
    "trials-nejm": (
        "NEJM: trials, reviews and guidelines (PubMed)",
        '"N Engl J Med"[jour] AND ' + EVIDENCE),
    "trials-lancet": (
        "The Lancet: trials, reviews and guidelines (PubMed)",
        '"Lancet"[jour] AND ' + EVIDENCE),
    "trials-jama": (
        "JAMA: trials, reviews and guidelines (PubMed)",
        '"JAMA"[jour] AND ' + EVIDENCE),
    "trials-bmj": (
        "BMJ: trials, reviews and guidelines (PubMed)",
        '"BMJ"[jour] AND ' + EVIDENCE),
    "trials-annals": (
        "Annals of Internal Medicine: trials, reviews and guidelines (PubMed)",
        '"Ann Intern Med"[jour] AND ' + EVIDENCE),
}


def call(tool, **params):
    data = urllib.parse.urlencode(
        {"db": "pubmed", "retmode": "json", "tool": "zaksimuswastaken_feeds", **params})
    req = urllib.request.Request(API + tool + ".fcgi", data=data.encode(), headers={
        "User-Agent": "zaksimuswastaken.github.io feed builder"})
    for attempt in range(1, TRIES + 1):
        time.sleep(1)       # NCBI allows 3 requests a second; stay well under
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            if attempt == TRIES:
                raise
            time.sleep(10 * attempt)


def clean(s):
    return " ".join(re.sub(r"</?[a-z]+>", "", html.unescape(s)).split())


def added(rec):
    """When the article entered PubMed."""
    dates = {h["pubstatus"]: h["date"] for h in rec["history"]}
    when = dates.get("entrez") or dates["pubmed"]
    return datetime.strptime(when, "%Y/%m/%d %H:%M").replace(tzinfo=timezone.utc)


def build(name, title, query, seen):
    """seen: {pmid: ISO first-seen time} for this feed, updated in place."""
    found = call("esearch", term=query, retmax=ITEMS)["esearchresult"]
    problems = found.get("errorlist") or {}
    if any(problems.values()) or not found.get("idlist"):
        raise ValueError(f"search problem: {problems or 'no results'}")
    result = call("esummary", id=",".join(found["idlist"]))["result"]
    recs = [result[i] for i in result["uids"] if "error" not in result[i]]
    if not recs:
        raise ValueError("no usable records")
    first_run = not seen
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    for r in recs:
        if r["uid"] not in seen:
            seen[r["uid"]] = (added(r) if first_run else max(now, added(r))).isoformat()
    for k in set(seen) - {r["uid"] for r in recs}:
        del seen[k]                 # keep state to what the feed holds
    when = lambda r: datetime.fromisoformat(seen[r["uid"]])
    recs.sort(key=lambda r: (when(r), added(r)), reverse=True)

    parts = []
    for r in recs:
        link = f"https://pubmed.ncbi.nlm.nih.gov/{r['uid']}/"
        who = [a["name"] for a in r["authors"]]
        by = who[0] + (" et al." if len(who) > 1 else "") + " " if who else ""
        desc = f"{escape(by)}<i>{escape(html.unescape(r['source']))}</i>, {r['pubdate']}."
        doi = next((a["value"] for a in r["articleids"] if a["idtype"] == "doi"), None)
        if doi:
            desc += f' <a href="https://doi.org/{escape(doi)}">Full article</a>'
        pmc = next((a["value"] for a in r["articleids"] if a["idtype"] == "pmc"), None)
        if pmc:
            desc += f' · {escape(pmc)}: <a href="https://pmc.ncbi.nlm.nih.gov/articles/{escape(pmc)}/">free full text</a>'
        # an expression of concern, correction or retraction of this article
        for ref in r["references"]:
            if re.search(r"concern|erratum|retract|correct", ref["reftype"], re.I):
                desc += f"<br><b>{escape(ref['reftype'])}:</b> {escape(ref['refsource'])}"
        parts.append(
            "    <item>\n"
            f"      <title>{escape(clean(r['title'] or r['vernaculartitle']))}</title>\n"
            f"      <link>{link}</link>\n"
            f"      <guid isPermaLink=\"true\">{link}</guid>\n"
            f"      <pubDate>{format_datetime(when(r), usegmt=True)}</pubDate>\n"
            f"      <description>{escape(desc)}</description>\n"
            "    </item>")
    page = "https://pubmed.ncbi.nlm.nih.gov/?" + urllib.parse.urlencode(
        {"term": query, "sort": "date"})
    return len(recs), (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        f"    <title>{escape(title)}</title>\n"
        f"    <link>{escape(page)}</link>\n"
        "    <description>Newest results of a saved PubMed search, dated by when each "
        "first appeared in the search. Unofficial; not affiliated with NCBI.</description>\n"
        f'    <atom:link href="{SITE}{name}.xml" rel="self" type="application/rss+xml"/>\n'
        "    <language>en</language>\n"
        f"    <lastBuildDate>{format_datetime(when(recs[0]), usegmt=True)}</lastBuildDate>\n"
        + "\n".join(parts) + "\n  </channel>\n</rss>\n")


def main(argv):
    failed = []
    state_path = os.path.join(argv[1], "pubmed-state.json")
    state = json.load(open(state_path)) if os.path.exists(state_path) else {}
    for name, (title, query) in FEEDS.items():
        seen = dict(state.get(name, {}))
        try:
            n, xml = build(name, title, query, seen)
        except Exception as e:      # one bad search shouldn't stop the rest
            print(f"{name}: {type(e).__name__}: {e}; feed unchanged", file=sys.stderr)
            failed.append(name)
            continue
        with open(os.path.join(argv[1], name + ".xml"), "w", encoding="utf-8") as f:
            f.write(xml)
        print(f"wrote {n} items to {name}.xml")
        state[name] = seen
    with open(state_path, "w") as f:
        json.dump(state, f, indent=0, sort_keys=True)
    if failed:
        sys.exit("failed: " + ", ".join(failed))


if __name__ == "__main__":
    main(sys.argv)
