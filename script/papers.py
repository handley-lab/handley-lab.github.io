"""Find the group's papers on arXiv and build assets/papers/papers.json for the
paper map on /papers/.

A paper is a group paper when Will Handley, or a PhD student or postdoc listed
in assets/group/group.yaml, wrote it while in the group (plus a year's grace
after leaving, for papers that land late). Large collaboration papers only
count when a group member is first author. _data/paper_overrides.yml can force
papers in or out and fix themes; everything else is automatic.

Papers that are not on arXiv (a Zenodo preprint, a journal-only paper) go in
`external` in _data/paper_overrides.yml, by DOI or URL. They are always shown,
like `include`, and keep a "doi" and "url" in place of an "arxiv" ID.

Each paper gets citation counts (INSPIRE-HEP, then NASA ADS for papers INSPIRE
lacks, if an ADS token is in ADS_TOKEN or ~/.ads/dev_key), group-author photos
and a broad theme. No API keys needed; without an ADS token, papers INSPIRE
lacks keep their previous count.

    python script/papers.py                    # full live run (~5 min, arXiv is slow)
    python script/papers.py --summary out.md   # also write a change summary for a PR
    python script/papers.py --feed feed.atom   # reuse a downloaded copy of Will's feed
    python script/papers.py --days 10          # add new group papers from the last
                                               # 10 days to the existing list; removes nothing
    python script/papers.py --citations        # only refresh citation counts
"""
import argparse
import datetime as dt
import json
import os
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "papers" / "papers.json"
GROUP = ROOT / "assets" / "group" / "group.yaml"
OVERRIDES = ROOT / "_data" / "paper_overrides.yml"

PI = "Will Handley"
PI_FEED = "https://arxiv.org/a/handley_w_1.atom"
ARXIV_API = "https://export.arxiv.org/api/query"
INSPIRE_API = "https://inspirehep.net/api/literature"
DOI_RESOLVER = "https://doi.org/"
ADS_API = "https://api.adsabs.harvard.edu/v1/search/query"
SEARCHED_ROLES = ("pi", "postdoc", "phd")
GRACE = dt.timedelta(days=365)
COLLABORATION_SIZE = 15
NICKNAMES = {"mike": ["michael"], "artyom": ["artem"]}  # group.yaml name -> names used on papers
ARXIV_DEADLINE = 90  # seconds per request, however slowly the data trickles in
CATEGORIES = ("astro-ph", "gr-qc", "hep-", "physics.", "stat.", "cs.LG", "cs.AI", "math.ST", "quant-ph")
NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

# Display order. Classification order is RULES below.
THEMES = [
    ("methods", "Bayesian inference & AI"),
    ("cosmo", "Early universe & dark energy"),
    ("21cm", "Cosmic dawn & galaxies"),
    ("astro", "Gravitational waves & exoplanets"),
    ("other", "Gravity & particle physics"),
]
OTHER = "other"

# (theme, patterns). Tried against the title first, then the abstract; first
# match wins. Methods sit after the application areas but before the broad
# cosmology terms, so "PolyChord: nested sampling for cosmology" is a methods
# paper while "Bayesian evidence for evolving dark energy" is cosmology.
METHODS = [r"nested sampl", r"sampler", r"sampling algorithm", r"simulation[- ]based", r"emulat",
           r"neural", r"machine learning", r"autoregressive flow", r"gaussian process",
           r"oscillatory", r"numerical", r"anomaly detection", r"data curation", r"foundation model"]
RULES = [
    ("cosmo", [r"^Planck (19|20)\d\d", r"^Planck intermediate", r"Exploring Cosmic Origins with CORE"]),
    ("21cm", [r"21[- ]?cm", r"\bREACH\b", r"\bSARAS", r"global signal", r"radiometer", r"antenna",
              r"cosmic dawn", r"reioni[sz]ation", r"\bEoR\b", r"global sky model",
              r"galax", r"hydrodynamic", r"\bFLARES\b", r"\bCAMELS\b", r"spectral energy distribution"]),
    ("astro", [r"gravitational[- ]wave", r"\bLIGO\b", r"\bLISA\b", r"black[- ]hole", r"neutron star",
               r"transient", r"quasar", r"exoplanet", r"time[- ]series", r"satellite"]),
    ("other", [r"dark matter", r"\bWIMP", r"Higgs", r"neutrino", r"axion", r"\bGAMBIT\b", r"global fit",
               r"new physics", r"physical theories", r"materials", r"torsion"]),
    ("methods", METHODS),
    ("cosmo", [r"dark energy", r"inflat", r"curvature", r"primordial", r"\bCMB\b", r"tension",
               r"Hubble", r"H_0", r"\bDESI\b", r"recombination", r"universe", r"large[- ]scale structure",
               r"lensing", r"cluster", r"cosmolog", r"conformal boundary"]),
]
ABSTRACT_FALLBACK = [("methods", [r"bayesian", r"inference", r"evidence", r"likelihood"])]


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z ]", "", s.lower()).split()


def key(name):
    parts = norm(name)
    return (parts[-1], parts[0][0]) if len(parts) > 1 else None


def find(members, author):
    """The group member this author is, if any. Surname and initial alone match
    strangers (Junpeng Hou for Jiamin Hou), so a spelled-out first name must agree."""
    member = members.get(key(author))
    if not member:
        return None
    given, first = norm(author)[0], norm(member["name"])[0]
    names = [first] + NICKNAMES.get(first, [])
    if len(given) > 1 and not any(given.startswith(n) or n.startswith(given) for n in names):
        return None
    return member


def to_date(value):
    return value if isinstance(value, dt.date) else None


def pid(paper):
    """A paper's ID: its arXiv ID, else its DOI, else its URL."""
    return paper.get("arxiv") or paper.get("doi") or paper["url"]


def load_group():
    """Members keyed by (surname, first initial), with their searchable tenures."""
    group = yaml.safe_load(GROUP.read_text())
    members = {}
    for name, data in group.items():
        data = data or {}
        image = data.get("image")
        if image and image.startswith("images/"):
            image = "/assets/group/" + image
        tenures = []
        for role in SEARCHED_ROLES:
            if isinstance(data.get(role), dict) and to_date(data[role].get("start")):
                end = to_date(data[role].get("end"))
                tenures.append((to_date(data[role]["start"]), end + GRACE if end else None))
        if key(name):
            members[key(name)] = {"name": name, "image": image, "tenures": tenures}
    return members


def group_start(members):
    """The group began when the PI's first student or postdoc arrived."""
    return min(s for m in members.values() if m["name"] != PI for s, _ in m["tenures"])


def in_tenure(member, date, start):
    if member["name"] == PI:
        return date >= start
    return any(s <= date and (e is None or date <= e) for s, e in member["tenures"])


def arxiv_get(params):
    for attempt in range(4):
        try:
            deadline = time.monotonic() + ARXIV_DEADLINE
            content = b""
            with requests.get(ARXIV_API, params=params, timeout=60, stream=True) as r:
                r.raise_for_status()
                for chunk in r.iter_content(65536):
                    content += chunk
                    if time.monotonic() > deadline:
                        raise requests.Timeout("arXiv download took too long")
            return content
        except requests.RequestException:
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"arXiv request failed: {params}")


def arxiv_query(name, start, end):
    """arXiv search for one surname over a date range, following pagination.

    arXiv's au:Surname_I form silently misses many papers (it finds 74 of
    Will's ~170), so search on surname alone and match initials locally.
    """
    surname = " ".join(name.split()[1:])
    au = f'"{surname}"' if " " in surname else surname
    window = f"{start:%Y%m%d}0000 TO {(end or dt.date.today()):%Y%m%d}2359"
    papers, offset = [], 0
    while True:
        batch = parse_feed(arxiv_get({"search_query": f"au:{au} AND submittedDate:[{window}]",
                                      "start": offset, "max_results": 200}))
        papers += batch
        time.sleep(3)  # arXiv asks for at most one request every three seconds
        if len(batch) < 200:
            return papers
        offset += 200


def arxiv_ids(ids):
    """Fetch named arXiv papers, 50 per request so arXiv doesn't throttle us."""
    ids, papers = sorted(ids), []
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        papers += parse_feed(arxiv_get({"id_list": ",".join(chunk), "max_results": len(chunk)}))
        time.sleep(3)  # arXiv asks for at most one request every three seconds
    return papers


def parse_feed(xml):
    root = ET.fromstring(xml)
    papers = []
    for e in root.findall("a:entry", NS):
        arxiv = re.sub(r"v\d+$", "", e.findtext("a:id", "", NS).rsplit("/abs/", 1)[-1])
        if not e.findtext("a:published", "", NS):
            continue
        primary = e.find("arxiv:primary_category", NS)
        papers.append({
            "arxiv": arxiv,
            "title": " ".join(e.findtext("a:title", "", NS).split()),
            "abstract": " ".join(e.findtext("a:summary", "", NS).split()),
            "date": e.findtext("a:published", "", NS)[:10],
            "authors": [a.findtext("a:name", "", NS) for a in e.findall("a:author", NS)],
            "category": primary.get("term") if primary is not None else "",
            "categories": [c.get("term") for c in e.findall("a:category", NS)],
        })
    return papers


def classify(title, abstract):
    for text, rules in ((title, RULES), (abstract, RULES + ABSTRACT_FALLBACK)):
        for theme, patterns in rules:
            if any(re.search(p, text, re.IGNORECASE) for p in patterns):
                return theme
    return OTHER


def fetch(method, url, **kwargs):
    """An API request, waiting out rate limits (HTTP 429)."""
    for attempt in range(6):
        r = requests.request(method, url, timeout=60, **kwargs)
        if r.status_code != 429:
            r.raise_for_status()
            return r.json()
        time.sleep(10 * (attempt + 1))
    r.raise_for_status()


def inspire_citations(ids):
    """Citation counts from INSPIRE-HEP: open, no key, 50 papers per request."""
    counts = {}
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        data = fetch("GET", INSPIRE_API, params={
            "q": " or ".join(f"arxiv:{a}" for a in chunk), "size": 2 * len(chunk),
            "fields": "arxiv_eprints,citation_count"})
        for hit in data["hits"]["hits"]:
            m = hit["metadata"]
            for e in m.get("arxiv_eprints", []):
                if e["value"] in chunk:
                    counts[e["value"]] = m.get("citation_count") or 0
        time.sleep(1)
    return counts


def ads_citations(ids, token):
    """Citation counts from NASA ADS, which covers astrophysics INSPIRE misses.
    Needs a personal API token (ADS_TOKEN), so it only runs here, never in the page."""
    counts = {}
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        data = fetch("GET", ADS_API, headers={"Authorization": f"Bearer {token}"}, params={
            "q": "identifier:(" + " OR ".join(f'"arXiv:{a}"' for a in chunk) + ")",
            "fl": "identifier,citation_count", "rows": 2 * len(chunk)})
        for doc in data["response"]["docs"]:
            for ident in doc.get("identifier", []):
                if ident.startswith("arXiv:") and ident[6:] in chunk:
                    counts[ident[6:]] = doc.get("citation_count") or 0
    return counts


def ads_token():
    """The ADS API token: ADS_TOKEN, or ~/.ads/dev_key (where the ads package
    keeps it). Never stored in this repository."""
    key = Path.home() / ".ads" / "dev_key"
    return os.environ.get("ADS_TOKEN") or (key.read_text().strip() if key.exists() else None)


def citations(ids):
    """Citation counts by arXiv ID, from INSPIRE then ADS. Papers neither knows
    are left out, so callers can keep a previous count."""
    counts = inspire_citations(ids)
    missing = [a for a in ids if a not in counts]
    token = ads_token()
    if missing and token:
        counts.update(ads_citations(missing, token))
    elif missing:
        print(f"{len(missing)} papers not on INSPIRE; set ADS_TOKEN or ~/.ads/dev_key to look them up on ADS")
    return counts


def doi_metadata(doi):
    """Title, authors, date and abstract for a DOI, from doi.org (works for
    DataCite DOIs such as Zenodo's and for Crossref DOIs of journal papers)."""
    data = fetch("GET", DOI_RESOLVER + doi, headers={"Accept": "application/vnd.citationstyles.csl+json"})
    parts = (data.get("issued") or data.get("published") or {}).get("date-parts", [[None]])[0]
    date = "-".join(f"{n:02d}" for n in parts if n) if parts and parts[0] else ""
    return {
        "title": " ".join(str(data.get("title", "")).split()),
        "abstract": " ".join(re.sub(r"<[^>]+>", " ", data.get("abstract", "")).split()),
        "date": date if len(date) == 10 else "",
        "authors": [" ".join(filter(None, (a.get("given"), a.get("family")))) or a.get("literal", "")
                    for a in data.get("author", [])],
        "source": data.get("publisher") or data.get("container-title") or "",
        "url": data.get("URL") or DOI_RESOLVER + doi,
    }


def external_papers(entries, members, theme_fix):
    """Papers from `external` in the overrides, looked up by DOI where one is
    given. Fields written in the overrides win over the lookup; an entry with
    only a URL must give title, authors, date and abstract itself."""
    papers = []
    for entry in entries or []:
        entry = {"doi": entry} if isinstance(entry, str) else dict(entry)
        if entry.get("doi"):
            entry["doi"] = str(entry["doi"]).lower()
        found = doi_metadata(entry["doi"]) if entry.get("doi") else {}
        paper = {**found, **{k: v for k, v in entry.items() if v not in (None, "")}}
        if isinstance(paper.get("date"), dt.date):
            paper["date"] = paper["date"].isoformat()
        missing = [f for f in ("title", "authors", "date", "abstract", "url") if not paper.get(f)]
        if missing:
            raise ValueError(f"external paper {entry}: no {', '.join(missing)}; add them in {OVERRIDES.name}")
        paper.setdefault("category", "")
        paper.setdefault("source", "")
        enrich(paper, members, theme_fix)
        papers.append(paper)
    return papers


def doi_citations(dois):
    """Citation counts from INSPIRE for papers known only by DOI."""
    counts = {}
    for i in range(0, len(dois), 50):
        chunk = dois[i:i + 50]
        data = fetch("GET", INSPIRE_API, params={
            "q": " or ".join(f'doi:"{d}"' for d in chunk), "size": 2 * len(chunk),
            "fields": "dois,citation_count"})
        for hit in data["hits"]["hits"]:
            m = hit["metadata"]
            for d in m.get("dois", []):
                if d["value"].lower() in chunk:
                    counts[d["value"].lower()] = m.get("citation_count") or 0
        time.sleep(1)
    return counts


def refresh_citations(papers, default=None):
    """Update each paper's citation count in place, keeping its previous count
    (or `default`) when the sources are down or don't know it. Returns how
    many were found and how many changed."""
    arxiv = [p["arxiv"] for p in papers if p.get("arxiv")]
    dois = [p["doi"] for p in papers if not p.get("arxiv") and p.get("doi")]
    try:
        counts = citations(arxiv) if arxiv else {}
        counts.update(doi_citations(dois) if dois else {})
    except requests.RequestException as e:
        print(f"Citation lookup failed, keeping old counts: {e}")
        counts = {}
    changed = 0
    for p in papers:
        old = p.get("citations", default)
        p["citations"] = counts.get(pid(p), old if old is not None else 0)
        changed += p["citations"] != old
    return len(counts), changed


def is_group_paper(paper, members, start):
    """Return the group authors who make this a group paper, or [] if it isn't."""
    date = dt.date.fromisoformat(paper["date"])
    if not any(c.startswith(CATEGORIES) for c in paper["categories"]):
        return []
    authors = [find(members, a) for a in paper["authors"]]
    active = [m for m in authors if m and m["tenures"] and in_tenure(m, date, start)]
    if not active:
        return []
    # Surname search pulls in strangers who share a surname and initial, so
    # require a second link to the group: Will, or another group member.
    if not any(m["name"] == PI for m in active) and len({m["name"] for m in authors if m}) < 2:
        return []
    # Collaboration author lists are often alphabetical, so only first
    # authorship says anything about who led the work.
    if len(paper["authors"]) > COLLABORATION_SIZE and authors[0] not in active:
        return []
    return active


def search_window(member, start):
    """The dates to search for one member, from their first role to their last."""
    first = min(s for s, _ in member["tenures"])
    if member["name"] == PI:
        return start, None
    ends = [e for _, e in member["tenures"]]
    return first, None if None in ends else max(ends)


def enrich(paper, members, theme_fix):
    everyone = [find(members, a) for a in paper["authors"]]
    paper["group"] = [{"name": m["name"], "image": m["image"]} for m in everyone if m]
    paper["theme"] = (paper.get("theme") or theme_fix.get(pid(paper))
                      or classify(paper["title"], paper["abstract"]))


def recent_papers(members, start, days, known, include, theme_fix):
    """New group papers from the last few days, searching only people who can
    still count: anyone in the group, or within a year of leaving, in that window."""
    since = dt.date.today() - dt.timedelta(days=days)
    searched = [m for m in members.values()
                if any(e is None or e >= since for _, e in m["tenures"])
                and any(s <= dt.date.today() for s, _ in m["tenures"])]
    found, failed = {}, []
    for i, m in enumerate(searched, 1):
        print(f"[{i}/{len(searched)}] {m['name']}...", flush=True)
        try:
            hits = arxiv_query(m["name"], since, None)
        except RuntimeError as e:
            print(f"  failed: {e}", flush=True)
            failed.append(m["name"])
            continue
        for p in hits:
            if p["arxiv"] not in known and is_group_paper(p, members, start):
                found[p["arxiv"]] = p
    found.update({p["arxiv"]: p for p in arxiv_ids(include - known)})
    for p in found.values():
        enrich(p, members, theme_fix)
        del p["categories"]
    return list(found.values()), failed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, help="only add new group papers from the last DAYS days")
    parser.add_argument("--summary", help="write a markdown summary of changes to this path")
    parser.add_argument("--feed", help="reuse a downloaded copy of the PI's arXiv feed")
    parser.add_argument("--citations", action="store_true", help="only refresh citation counts")
    args = parser.parse_args()

    if args.citations:
        current = json.loads(OUT.read_text())["papers"]
        found, changed = refresh_citations(current)
        write_output(current, args, [])
        print(f"Citation counts: {found} of {len(current)} found, {changed} changed")
        return

    members = load_group()
    start = group_start(members)
    overrides = yaml.safe_load(OVERRIDES.read_text()) if OVERRIDES.exists() else {}
    overrides = overrides or {}
    include = {str(i) for i in overrides.get("include") or []}
    exclude = {str(i) for i in overrides.get("exclude") or []}
    theme_fix = {str(k).lower() if "/" in str(k) else str(k): v
                 for k, v in (overrides.get("theme") or {}).items()}
    external = overrides.get("external") or []

    failed = []
    if args.days:
        current = [p for p in json.loads(OUT.read_text())["papers"] if pid(p) not in exclude]
        for p in current:
            p["theme"] = theme_fix.get(pid(p), p["theme"])
        known = {pid(p) for p in current} | exclude
        new, failed = recent_papers(members, start, args.days, known, include, theme_fix)
        new += [p for p in external_papers(external, members, theme_fix) if pid(p) not in known]
        # New papers start at 0; listed ones keep their count if the sources don't know them
        refresh_citations(current + new, default=0)
        write_output(current + new, args, failed)
        return

    # Will's claimed-papers feed is the most complete record of his work.
    feed = Path(args.feed).read_bytes() if args.feed else requests.get(PI_FEED, timeout=900).content
    candidates = {p["arxiv"]: p for p in parse_feed(feed)}
    print(f"{PI} arXiv feed: {len(candidates)} papers")
    searched = [m for m in members.values() if m["tenures"]]
    for i, m in enumerate(searched, 1):
        found = arxiv_query(m["name"], *search_window(m, start))
        print(f"[{i}/{len(searched)}] {m['name']}: {len(found)} arXiv hits")
        for p in found:
            candidates[p["arxiv"]] = p
    candidates.update({p["arxiv"]: p for p in arxiv_ids(include - candidates.keys())})

    papers = []
    for arxiv, p in candidates.items():
        if arxiv in exclude:
            continue
        active = is_group_paper(p, members, start)
        if not active and arxiv not in include:
            continue
        enrich(p, members, theme_fix)
        papers.append(p)

    for p in papers:
        del p["categories"]
    papers += [p for p in external_papers(external, members, theme_fix) if pid(p) not in exclude]
    refresh_citations(papers, default=0)
    write_output(papers, args, failed)


def write_output(papers, args, failed):
    papers.sort(key=lambda p: p["date"], reverse=True)

    previous = set()
    if OUT.exists():
        previous = {pid(p) for p in json.loads(OUT.read_text())["papers"]}
    themes = [{"key": k, "label": l} for k, l in THEMES]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"themes": themes, "papers": papers}, indent=1, ensure_ascii=False))

    added = [p for p in papers if pid(p) not in previous]
    removed = previous - {pid(p) for p in papers}
    print(f"Wrote {len(papers)} group papers to {OUT.relative_to(ROOT)} "
          f"(+{len(added)} / -{len(removed)} since last run)")
    for t in themes:
        print(f"  {t['label']}: {sum(p['theme'] == t['key'] for p in papers)}")

    if failed:
        print(f"Search failed for: {', '.join(failed)}")

    if args.summary:
        lines = [f"Paper map refresh: {len(papers)} group papers, {len(added)} added, {len(removed)} removed.", ""]
        if added:
            lines += ["## Added", "", "Check each is really a group paper; add false matches to "
                      "`exclude` in `_data/paper_overrides.yml`.", ""]
            lines += [f"- [{p['title']}]({link(p)}) ({p['date']}), "
                      f"group authors: {', '.join(m['name'] for m in p['group'])}" for p in added]
        if removed:
            lines += ["", "## Removed", ""] + [f"- {a}" for a in sorted(removed)]
        if failed:
            lines += ["", "## Search failed, rerun to pick these up", ""] + [f"- {n}" for n in failed]
        Path(args.summary).write_text("\n".join(lines) + "\n")


def link(paper):
    return f"https://arxiv.org/abs/{paper['arxiv']}" if paper.get("arxiv") else paper["url"]


if __name__ == "__main__":
    main()
