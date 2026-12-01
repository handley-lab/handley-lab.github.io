"""Build _data/summary_chapters.yml from the group summary, for the research
carousel at the top of /science/ (_includes/theme_explorer.html).

One entry per chapter of handley-lab-summary.tex, with:
  key, label, theme, about   hand-written (CHAPTERS below); edits made to these
                             fields in the YAML are kept when re-run
  recipes, include, exclude  optional, hand-written and kept: AI Cookbook recipe
                             ids to lead the results with; arXiv ids to add to
                             the chapter; arXiv ids to leave out
  orbit, orbit_url,          optional, kept: show all current members circling a
  hide_cards                 central label (linking to orbit_url) instead of the
                             current/past rows; leave the cards out of the faces
  figures                    kept: [{image, paper, caption, width, height}], one
                             to three figures from group papers (WebP, ~900px, in
                             assets/images/science/), shown side by side in a
                             bar of fixed height above the reading list
  start_here                 kept: three {arxiv, why} or {title, url, why}
                             entries a new student should read first
  next                       kept: ongoing and future work, {text, people,
                             status}, drafted from the summary for review;
                             not shown on the page yet
  title                      the chapter title in the summary
  papers                     arXiv ids the summary catalogues under the chapter
                             ("Papers by chapter"), plus map papers it doesn't
                             catalogue (placed by theme and shared authors); the
                             page draws its people from these papers' authors.
                             Fails if a published group member is on no page.
  representative             the group papers the chapter text cites most often
                             (ties: more citations, then newer)
  cards                      _data/science.yml cards (by `theme`) whose linked
                             paper this chapter cites most (or by CARD_CHAPTER)
  software                   _data/software.yml packages placed the same way
                             (or by SOFTWARE_CHAPTER for repository links)

No network access.

    python script/chapters.py [path/to/handley-lab-summary.tex]
"""
import collections
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SUMMARY = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "handley-lab-summary.tex"
PAPERS = ROOT / "assets" / "papers" / "papers.json"
SCIENCE = ROOT / "_data" / "science.yml"
SOFTWARE = ROOT / "_data" / "software.yml"
OUT = ROOT / "_data" / "summary_chapters.yml"
REPRESENTATIVE = 6
ARXIV = re.compile(r"arxiv\.org/abs/(\d{4}\.\d{4,5})")

# Display order, short label, colour theme (_data/research_areas.yml key), blurb.
# `match` is the start of the chapter title in the summary.
CHAPTERS = [
    ("ambient", "The Ambient AI Lab", "methods", "The Ambient AI Lab",
     "How AI agents are changing the way research is done: agentic workflows, research infrastructure, and what verification means when the code writes itself."),
    ("foundations", "Nested sampling & Bayesian foundations", "methods", "Foundations of Bayesian Inference",
     "The mathematics and software of nested sampling, from PolyChord on CPU clusters to vectorised samplers on GPUs, with the diagnostics to trust the results."),
    ("sbi", "Simulation-based inference & emulation", "methods", "Simulation-Based Inference",
     "Inference when the likelihood is a simulator: neural ratio estimation, PolySwyft, linear SBI, neural emulators and marginal statistics with normalising flows."),
    ("primordial", "Primordial universe & inflation", "cosmo", "The Primordial Universe",
     "What happened before the hot Big Bang: curved and kinetically dominated inflation, primordial power spectra, and fast solvers for oscillatory equations."),
    ("tensions", "Tensions & dark energy", "cosmo", "Cosmological Tensions",
     "When datasets disagree: Bayesian tension statistics, the unimpeded grid of nested-sampling runs, and reconstructions of evolving dark energy."),
    ("supernovae", "Supernovae, lensing & time domain", "cosmo", "Supernova Cosmology",
     "Type Ia supernova cosmology on GPUs, strongly lensed time delays, and simulation-based inference under realistic selection effects."),
    ("21cm", "21-cm cosmology & REACH", "21cm", "21-cm Cosmology",
     "Detecting the 21-cm signal from cosmic dawn with REACH: antenna and receiver calibration, foreground modelling, and what the signal says about the first stars."),
    ("galaxies", "Galaxy formation & clusters", "21cm", "Galaxy Formation",
     "How galaxies form and grow: hydrodynamical simulations, synthetic observations with Synthesizer, JWST and Euclid galaxies, and cluster cosmology."),
    ("gw", "Gravitational waves & exoplanets", "astro", "Gravitational-Wave Inference",
     "Real-time gravitational-wave parameter estimation on GPUs, exoplanet searches, and model selection for astronomical time series."),
    ("gravity", "Modified gravity & particle physics", "other", "Modified Gravity",
     "Testing gravity and new physics: Poincaré gauge theories, automated constraint analysis, and global fits of particle-physics models with GAMBIT."),
]

# Roles shown on the carousel (the main group)
MAIN_ROLES = {"PI", "Postdoc", "PhD student", "Part III student", "Summer student"}

# Packages linked to a repository rather than a paper
SOFTWARE_CHAPTER = {"lsbi": "sbi", "flexknot": "tensions", "CosmoChord": "foundations", "jaxwavelets": "ambient"}
# Science cards whose linked paper no chapter cites (or with no link)
CARD_CHAPTER = {"21cm Cosmology": "21cm", "Instrumentation": "galaxies", "Galaxies": "galaxies", "AI for Scientists": "ambient"}


def split_chapters(tex):
    """[(title, text)] for each \\subsection of the summary."""
    lines = tex.split("\n")
    starts = [i for i, l in enumerate(lines) if l.startswith("\\subsection{")] + [len(lines)]
    out = []
    for a, b in zip(starts, starts[1:]):
        head = re.sub(r"\\label.*", "", " ".join(lines[a:a + 4])).replace("\\subsection{", "")
        out.append((" ".join(head.split()).rstrip("}").strip(), "\n".join(lines[a:b])))
    return out


def catalogue(tex):
    """{chapter title start: [arXiv ids]} from the "Papers by chapter" list."""
    block = tex[tex.index("Papers by chapter"):]
    block = block[:block.index("\\subsubsection", 10)]
    out = {}
    for part in re.split(r"\\paragraph\{", block)[1:]:
        title = " ".join(part.split("}\\label")[0].split())
        out[title] = re.findall(r"\{arXiv:(\d{4}\.\d{4,5})\}", part)
    return out


def main():
    tex = SUMMARY.read_text()
    texts = split_chapters(tex)
    cat = catalogue(tex)
    papers = {p["arxiv"]: p for p in json.loads(PAPERS.read_text())["papers"]}
    science = yaml.safe_load(SCIENCE.read_text())
    software = yaml.safe_load(SOFTWARE.read_text())
    kept = {c["key"]: c for c in (yaml.safe_load(OUT.read_text()) or [])} if OUT.exists() else {}

    def find(match, titles):
        hits = [t for t in titles if t.startswith(match)]
        if len(hits) != 1:
            raise SystemExit(f"Chapter '{match}' matched {len(hits)} titles in the summary")
        return hits[0]

    cited = {}
    for key, _, _, match, _ in CHAPTERS:
        title = find(match, [t for t, _ in texts])
        cited[key] = collections.Counter(ARXIV.findall(dict(texts)[title]))

    def home(arxiv_id):
        """The chapter that cites a paper most (first in display order on ties)."""
        best = max(CHAPTERS, key=lambda c: cited[c[0]][arxiv_id])
        return best[0] if cited[best[0]][arxiv_id] else None

    cards = collections.defaultdict(list)
    for c in science:
        ids = ARXIV.findall(c.get("link") or "")
        ch = CARD_CHAPTER.get(c["theme"]) or (home(ids[0]) if ids else None)
        if ch:
            cards[ch].append(c["theme"])
        else:
            print(f"  card not cited in any chapter: {c['theme']}")
    tools = collections.defaultdict(list)
    for s in software:
        ids = ARXIV.findall(s["url"])
        ch = SOFTWARE_CHAPTER.get(s["name"]) or (home(ids[0]) if ids else None)
        if ch:
            tools[ch].append(s["name"])
        else:
            print(f"  software not placed: {s['name']}")

    # Papers each chapter catalogues, less any excluded by hand
    exclude = {key: set(kept.get(key, {}).get("exclude") or []) for key, *_ in CHAPTERS}
    include = {key: [a for a in kept.get(key, {}).get("include") or [] if a in papers] for key, *_ in CHAPTERS}
    chapter_papers = {}
    for key, _, _, match, _ in CHAPTERS:
        listed = [a for a in cat[find(match, list(cat))] if a in papers and a not in exclude[key]]
        chapter_papers[key] = listed + [a for a in include[key] if a not in listed]

    # Map papers the summary doesn't catalogue go to the chapter of the same theme
    # that shares the most group authors with them, so their authors still appear
    placed = {a for ps in chapter_papers.values() for a in ps} | {a for ex in exclude.values() for a in ex}
    for a, p in papers.items():
        if a in placed:
            continue
        names = {g["name"] for g in p["group"]}
        options = [c for c in CHAPTERS if c[2] == p["theme"]] or CHAPTERS
        best = max(options, key=lambda c: sum(1 for b in chapter_papers[c[0]] for g in papers[b]["group"] if g["name"] in names))
        chapter_papers[best[0]].append(a)
        print(f"  uncatalogued {a} -> {best[0]}: {p['title'][:60]}")

    result = []
    for key, label, theme, match, about in CHAPTERS:
        title = find(match, [t for t, _ in texts])
        ranked = sorted((a for a in cited[key] if a in papers and a not in exclude[key]),
                        key=lambda a: (-cited[key][a], -int(papers[a]["citations"] or 0), papers[a]["date"]))
        old = kept.get(key, {})
        entry = {
            "key": key,
            "label": old.get("label", label),
            "theme": old.get("theme", theme),
            "about": old.get("about", about),
        }
        # Optional hand-kept fields: cookbook recipes to lead the results with,
        # and papers to leave out of this chapter altogether
        for field in ("recipes", "include", "exclude", "orbit", "orbit_url", "hide_cards", "figures", "start_here", "next"):
            if old.get(field):
                entry[field] = old[field]
        entry.update({
            "title": title,
            "representative": ranked[:REPRESENTATIVE],
            "cards": cards[key],
            "software": tools[key],
            "papers": chapter_papers[key],
        })
        result.append(entry)

    # Everyone in the main group with a paper must appear on at least one page
    people = json.loads((ROOT / "assets" / "papers" / "people.json").read_text())["people"]
    main = {p["name"] for p in people if any(r["role"] in MAIN_ROLES for r in p["roles"])}
    authors = {g["name"] for p in papers.values() for g in p["group"]} & main
    shown = {g["name"] for c in result for a in c["papers"] for g in papers[a]["group"]}
    missing = sorted(authors - shown)
    if missing:
        raise SystemExit(f"Published group members on no page: {', '.join(missing)}")
    print(f"All {len(authors)} published group members appear on at least one page")

    header = (
        "# The ten chapters of handley-lab-summary.tex, for the research carousel on\n"
        "# /science/. Generated by script/chapters.py: label, theme, about, recipes,\n"
        "# include, exclude, figures, start_here and next are hand-written and kept;\n"
        "# the rest is rebuilt. `next` (ongoing work) is kept but not shown yet.\n"
    )
    OUT.write_text(header + yaml.safe_dump(result, sort_keys=False, allow_unicode=True, width=200))
    for c in result:
        print(f"{c['key']:12} {len(c['papers']):3} papers  rep {len(c['representative'])}  cards {c['cards']}  software {c['software']}")


if __name__ == "__main__":
    main()
