#!/usr/bin/env python3
"""Find new publications and refresh the lists on the website.

Sources: the public ORCID record, plus Crossref records that carry the ORCID iD.
Both are tied to the iD, so papers by other people with the same name stay out.

publications.json is the master list. Existing entries are never changed or
removed (except that a missing DOI is filled in), so it can be edited by hand.
To keep a paper off the site, set "hidden": true on its entry.

Run with --offline to rebuild the pages from publications.json only.
"""
import datetime
import html
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ORCID = "0009-0007-9115-4847"
ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "publications.json"

HEADINGS = [
    ("journal", "Journal Articles"),
    ("conference", "Conference Papers"),
    ("preprint", "Preprints"),
    ("chapter", "Books and Chapters"),
    ("other", "Other Publications"),
]
KINDS = {
    "journal-article": "journal", "article-journal": "journal",
    "proceedings-article": "conference", "paper-conference": "conference",
    "conference-paper": "conference",
    "posted-content": "preprint", "preprint": "preprint",
    "book-chapter": "chapter", "chapter": "chapter", "book": "chapter",
    "dissertation": "other", "dissertation-thesis": "other", "thesis": "other",
    "report": "other",
}
PREPRINT_SERVERS = {
    "10.2139": "SSRN", "10.20944": "Preprints.org", "10.48550": "arXiv",
    "10.26434": "ChemRxiv", "10.21203": "Research Square",
}


def fetch(url, accept="application/json"):
    request = urllib.request.Request(
        url, headers={"Accept": accept, "User-Agent": "publication-list-updater/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                return json.load(response)
        except (OSError, ValueError) as error:
            gone = isinstance(error, urllib.error.HTTPError) and error.code in (404, 406, 410)
            if gone or attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))


def clean(text):
    if isinstance(text, list):
        text = text[0] if text else ""
    text = html.unescape(re.sub(r"<[^>]+>", "", text or ""))
    return " ".join(text.split()).rstrip(".")


def key(title):
    return re.sub(r"[\W_]+", "", clean(title).casefold())


def format_authors(people):
    names = []
    for person in people or []:
        family = clean(person.get("family"))
        if not family:
            names.append(clean(person.get("name") or person.get("literal")))
            continue
        initials = " ".join(
            part[0].upper() + "." for part in re.split(r"[\s.\-]+", person.get("given") or "") if part)
        names.append(f"{family}, {initials}" if initials else family)
    names = [name for name in names if name]
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + ", & " + names[-1]


def value(node, *path):
    for step in path:
        node = (node or {}).get(step)
    return node


def find_works():
    """Return {doi or title key: basic facts} from ORCID and Crossref."""
    record = fetch(f"https://pub.orcid.org/v3.0/{ORCID}/works")
    groups = record.get("group") or []
    if not groups:
        raise RuntimeError("ORCID returned no works, so nothing was changed")
    found = {}
    for group in groups:
        work = group["work-summary"][0]
        ids = value(group, "external-ids", "external-id") or []
        doi = next((i["external-id-value"] for i in ids if i["external-id-type"] == "doi"), "")
        doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi.strip(), flags=re.I).lower()
        title = clean(value(work, "title", "title", "value"))
        found[doi or key(title)] = {
            "doi": doi, "title": title, "type": work.get("type"),
            "year": value(work, "publication-date", "year", "value"),
            "venue": clean(value(work, "journal-title", "value")),
        }
    try:
        reply = fetch(f"https://api.crossref.org/works?filter=orcid:{ORCID}&rows=200")
        for item in reply["message"]["items"]:
            doi = item["DOI"].lower()
            found.setdefault(doi, {"doi": doi, "title": clean(item.get("title")),
                                   "type": item.get("type"), "year": None, "venue": ""})
    except (OSError, ValueError, KeyError) as error:
        print(f"Crossref search skipped this time: {error}")
    return found


def build_entry(work):
    """Turn a found work into a list entry, using the DOI record for full details."""
    doi, record = work["doi"], {}
    if doi:
        record = fetch("https://doi.org/" + urllib.parse.quote(doi, safe="/"),
                       "application/vnd.citationstyles.csl+json")
    kind = KINDS.get(record.get("type")) or KINDS.get(work["type"])
    if record.get("subtype") == "preprint" or doi.split("/")[0] in PREPRINT_SERVERS:
        kind = "preprint"
    if not kind:
        return None  # datasets, peer reviews, corrections and similar
    dates = [value(record, name, "date-parts") for name in ("published-print", "issued")]
    printed, issued = [d[0][0] if d and d[0] and d[0][0] else None for d in dates]
    year = printed or work["year"] or issued
    if not year:
        return None
    venue = clean(record.get("container-title")) or work["venue"]
    if kind == "preprint":
        venue = PREPRINT_SERVERS.get(doi.split("/")[0]) or venue or clean(record.get("publisher"))
    volume, issue = clean(str(record.get("volume") or "")), clean(str(record.get("issue") or ""))
    pages = clean(str(record.get("page") or record.get("article-number") or "")).replace("-", "–")
    details = ", ".join(p for p in (volume + (f"({issue})" if issue else ""), pages) if p)
    return {"kind": kind, "year": int(year), "authors": format_authors(record.get("author")),
            "title": clean(record.get("title")) or work["title"], "venue": venue,
            "details": details, "doi": doi}


def add_new(entries):
    added = []
    for work in find_works().values():
        if work["doi"] and any(e["doi"].lower() == work["doi"] for e in entries):
            continue
        try:
            entry = build_entry(work)
        except (OSError, ValueError) as error:
            print(f"Will retry next month: {work['title']} ({error})")
            continue
        if not entry:
            continue
        is_preprint = entry["kind"] == "preprint"
        twin = next((e for e in entries if key(e["title"]) == key(entry["title"])
                     and (e["kind"] == "preprint") == is_preprint), None)
        if twin:
            if entry["doi"] and not twin["doi"]:
                twin["doi"] = entry["doi"]
            continue
        entries.append(entry)
        added.append(entry)
        print(f"Added: {entry['title']}")
    return added


def render(entries):
    items = []
    for e in entries:
        esc = {k: html.escape(str(v)) for k, v in e.items()}
        title = esc["title"]
        if e["doi"]:
            url = html.escape("https://doi.org/" + urllib.parse.quote(e["doi"], safe="/()"))
            title = f'<a href="{url}" target="_blank" rel="noopener">{title}</a>'
        source = ", ".join(p for p in (f"<em>{esc['venue']}</em>" if e["venue"] else "", esc["details"]) if p)
        lines = "<br>".join(p for p in (esc["authors"], source) if p)
        items.append(f'<li>\n<span class="when">{esc["year"]}</span>\n<h3>{title}</h3>\n<p>{lines}</p>\n</li>')
    return '<ol class="rows">\n' + "\n".join(items) + "\n</ol>"


def replace_block(filename, name, content):
    path = ROOT / filename
    page = path.read_text(encoding="utf-8")
    page, count = re.subn(rf"(<!-- {name}:START.*?-->\n).*?(<!-- {name}:END -->)",
                          lambda m: m[1] + content + "\n" + m[2], page, flags=re.S)
    if count != 1:
        raise RuntimeError(f"{filename} should contain the {name} markers exactly once")
    path.write_text(page, encoding="utf-8")


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    entries = data["publications"]
    if "--offline" not in sys.argv:
        added = add_new(entries)
        data["last_checked"] = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        print(f"{len(added)} new publication(s)")
    entries.sort(key=lambda e: -e["year"])

    published = {key(e["title"]) for e in entries if e["kind"] != "preprint" and not e.get("hidden")}
    shown = [e for e in entries if not e.get("hidden")
             and not (e["kind"] == "preprint" and key(e["title"]) in published)]
    sections = []
    for kind, heading in HEADINGS:
        group = [e for e in shown if e["kind"] == kind]
        if group:
            sections.append(f'<section class="section">\n<h2>{heading}</h2>\n<div class="body">\n'
                            f'{render(group)}\n</div>\n</section>\n')
    if data["last_checked"]:
        day = datetime.date.fromisoformat(data["last_checked"])
        sections.append('<section class="section">\n<div class="body">\n<p class="note">List last checked against '
                        f'ORCID and Crossref on {day.day} {day:%B %Y}.</p>\n</div>\n</section>\n')
    replace_block("publications.html", "PUBS", "\n".join(sections))
    replace_block("index.html", "LATEST", render([e for e in shown if e["kind"] == "journal"][:3]))
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
