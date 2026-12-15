# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Handley Research Group website — a Jekyll (4.4, minima theme) GitHub Pages site for the University of Cambridge research group. Content (blog posts, homepage, images) is generated using Google Gemini API. Group member data is managed as structured YAML.

**Domain:** handley-lab.co.uk | **Deploy:** push to `main` runs `.github/workflows/pages.yml`, which builds with `Gemfile.lock`, runs `script/check` and publishes to GitHub Pages.

## Essential Commands

```bash
script/bootstrap          # Install Ruby dependencies (bundler + gems)
script/server             # Start local dev server (bundle exec jekyll serve)
script/build              # Build site to _site/
script/cibuild            # Build + validate _site/index.html exists
script/calculate          # Regenerate group timeline.py + html_table.py
```

### Content Generation (requires `GEMINI_API_KEY`)

```bash
python script/posts/arxiv.py <arxiv_id>   # Generate blog post from arXiv paper
python script/index.py                      # Regenerate homepage content
python script/background.py                 # Regenerate landing page background image
```

### Paper map (no API key needed)

```bash
python script/papers.py                     # Find group papers on arXiv → assets/papers/papers.json
python script/people.py                     # Group faces for the map → assets/papers/people.json (offline)
```

Not scheduled: run it by hand (`--days 10` adds new papers from the last 10 days and refreshes citations) and open a PR for review. Corrections go in `_data/paper_overrides.yml`; papers that are not on arXiv (e.g. Zenodo preprints) go in its `external` list by DOI or URL. See `skills/website/SKILL.md` § Paper map.

## Architecture

### Content Generation Pipeline

`script/posts/arxiv.py` is the primary content pipeline:
1. Fetches paper metadata from arXiv API (feedparser) and LaTeX source from arxiv.org/src/
2. Cross-references authors against `assets/group/group.yaml` using surname matching
3. Calls Gemini (`gemini-2.5-pro`) to generate blog post narrative
4. Calls Imagen (`imagen-4.0-generate-001`) to generate accompanying image
5. Outputs: post in `_posts/YYYY-MM-DD-<arxiv_id>.md`, image in `assets/images/posts/`, prompts saved to `prompts/content/` and `prompts/images/` for reproducibility

Posts are generated on demand (not automated) and require human review before committing.

### Group Data System

**Single source of truth:** `assets/group/group.yaml`

```yaml
Person Name:
  role_type:                    # pi, coi, postdoc, phd, mphil, partiii, summer
    start: YYYY-MM-DD
    end: YYYY-MM-DD            # null = current member
    supervisors: [list]
    thesis: "Title"
  image: path/to/image.jpg
  links:
    Description: URL
  destination:
    YYYY-MM-DD: Position       # Post-group career tracking
```

**Processing pipeline:**
- `assets/group/group.py` — Python classes (`Student`, `Level`) that load YAML, sort by seniority then date, and re-serialize. Seniority: PI/Co-I (-1) > PostDoc (0) > PhD (1) > MPhil (2) > PartIII (3) > Summer (4)
- `assets/group/html_table.py` — Generates `assets/group/group.html` (responsive grid via yattag), separating current vs past members
- `assets/group/timeline.py` — Generates `assets/group/group.png` (matplotlib Gantt chart)

**Workflow to add a member:** edit `group.yaml` → add photo to `assets/group/images/originals/` → run `script/calculate`

### Jekyll Layouts

| Layout | Purpose |
|--------|---------|
| `base.html` | Root HTML shell (all others inherit from this) |
| `landing.html` | Homepage — hero section + panel grid, reads from `_data/*.yml` |
| `home.html` | Blog listing with pagination |
| `post.html` | Individual post with MathJax support |
| `recipe.html` | Long-form companion page for an AI Cookbook recipe (collection `_recipes/`, MathJax v3) |
| `group.html` | Embeds generated `assets/group/group.html` via `include_relative` |
| `page.html` | Generic page |

### Data Files (`_data/`)

- `science.yml` — Research themes displayed on science page and landing panels
- `summary_chapters.yml` — The ten chapters of the group summary for the research carousel at the top of /science/ (`_includes/theme_explorer.html`). Built by `python script/chapters.py` from `handley-lab-summary.tex`: `label`, `theme`, `about`, `recipes` (AI Cookbook ids shown under "GPUs and AI at work", with the chapter's GPU cards), `figures` (one to three paper figures as ~900px WebP in `assets/images/science/`, with `width`/`height`, shown side by side in a fixed-height bar above "Start here"; add plots until the bar looks full), `start_here` (three papers for a new student) and `next` (ongoing work, drafted for review, not shown yet) are hand-written and kept on re-runs; papers, representative papers, cards and software are regenerated. Current members without papers are placed on a page by `chapters:` in `assets/group/focus.yaml` (then run `python script/people.py`).
- `software.yml` — Group packages shown as floating bubbles under "Scientific Software" on /science/ (`name`, `url`, `about`, `topic` = a research-area key that sets the colour)
- `recipes.yml` — AI Cookbook recipes. When a card's `id` matches a file in `_recipes/<id>.md`, the include adds a "Read full recipe" link to /cookbook/<id>/.

### AI Cookbook and Papers

The site has two long-form content channels:

- **AI Cookbook** at `/cookbook/` — recipes for doing science with AI assistance. Each recipe is an entry in `_data/recipes.yml`. Some recipes have a fuller companion page at `_recipes/<id>.md`, rendered at `/cookbook/<id>/`; cards without a companion page render only the card.
- **Papers** at `/papers/` — short summaries of group papers, with the AI-assisted context that produced them. Each entry links prominently to the published paper. Posts are now reviewed via PR before publishing; the existing `_posts/` backlog is being audited and re-introduced piecemeal rather than staying live unreviewed.

The cookbook include matches companion pages to cards by collection `slug` (Jekyll auto-derives `slug` from filename), so the **filename, the card's `id` field, and the companion page's frontmatter `id` must all agree**.

Recipe card schema: `id`, `title`, `category`, `timebox`, `status`, `summary`, `outcome`, `evidence`; optional: `proposer`, `first_recorded`, `image`, `image_alt`, `demo_url`, `repo_url`.

`first_recorded` is a quoted `"YYYY-MM"` or `"YYYY-MM-DD"` giving the earliest evidence found of the workflow being used. It shows as "First recorded" on the card and in the companion page's header (read from the card, so it need not be repeated in the page frontmatter). `/cookbook/` sorts newest first within the Complete and in-development groups; recipes without it go last.

`image` is a site-root-relative path to an image file (e.g. `assets/images/recipes/my-recipe.jpg`). Images are manually chosen — open-source photos, paper figures, or other existing artefacts. No auto-generation. `image_alt` provides the alt text; falls back to the recipe title if omitted. Images are displayed as a bleed header on the archive card; the compact landing card does not show them. Store image files in `assets/images/recipes/`.

`status` may be `Stub`, `Draft`, `In progress`, or `Complete`. On `/cookbook/`, `Complete` recipes are listed first; every other status follows, dimmed and labelled "In development…". **`outcome` and `evidence` must be non-empty**; for stubs, lead the field with `Stub: ...` rather than leaving it blank.

Companion pages should use a clean modern MathJax v3 block (already in `_layouts/recipe.html`). **Do not write a leading body H1** — the layout renders `{{ page.title }}` as the H1. The body should start with `## Section`.

Workflow for adding a recipe: see [`skills/website/SKILL.md`](skills/website/SKILL.md). Reference companion page: [`_recipes/jaxwavelets.md`](_recipes/jaxwavelets.md).

### Styling

Customized minima theme (classic skin) with light and dark modes. Key overrides in `_sass/minima/custom-styles.scss`.

**Colour card — use tokens, never hex values.** Every colour comes from a CSS token so pages stay consistent in both themes; the live swatches are at `/colours/` (`colours.md`, not in the nav).
- Neutrals and brand (`--canvas`, `--panel`, `--ink`, `--ink-soft`, `--line`, `--accent`, `--accent-2`, `--accent-3`, `--tint`, …): the `theme-light` / `theme-dark` mixins at the top of `custom-styles.scss`.
- Feature (`--feature-bg`, `--feature-ink`, …): the homepage statement block, same in both themes, in `:root`.
- Topics (`--topic-<key>` for text/borders, `--topic-<key>-mark` for dots/bars/bubbles): one family per research theme, generated from `_data/research_areas.yml` in `_includes/custom-head.html`. Change a topic colour in that YAML file and it updates the homepage diagram, the papers map and recipe accents together.

If a new colour is genuinely needed, add a token rather than writing a hex value into a page, include or rule.

### Key Excluded Files

`_config.yml` excludes from build: `CLAUDE.md`, `script/`, `venv/`, `vendor/`, `requirements.txt`, `.git/`, `.gitignore`, `README.md`, `skills/`.

The `skills/` directory holds in-repo Claude skills (see `skills/README.md`). It is **not** published — anyone cloning the repo can point Claude Code at it locally.
