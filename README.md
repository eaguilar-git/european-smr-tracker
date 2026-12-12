# European SMR Pipeline Tracker

A sourced tracker of small modular reactor (SMR) projects, signals and designs in Europe, built for the Clean Air Task Force (Phase 2). Every figure on the dashboard traces back to a dated source.

- **Dashboard:** `SMR_Pipeline_Tracker.html` (self-contained, opens in any browser). A copy at `docs/index.html` is served by GitHub Pages.
- **Data:** `SMR_Pipeline_Tracker_data.xlsx` is the single source of truth. See its *Read me* sheet for definitions.
- **Build:** `tracker_build/` holds the page template, the build script and map data.
- **Tests:** `tests/` holds browser checks for the dashboard.
- **Daily update pipeline:** specified in [`docs/PIPELINE.md`](docs/PIPELINE.md); code in `pipeline/`, schedule in `.github/workflows/daily.yml`. Each run writes `runs/YYYY-MM-DD.json` (every item and its decision) and `runs/YYYY-MM-DD.md` (the digest).

## Pipeline status

| Step | Status |
| --- | --- |
| 1 to 3: collect, deduplicate, screen (`collect.py`, `screen.py`, sources in `sources.yaml`) | Built |
| 4 to 6: match, classify, extract with Claude (`extract.py`; rules read from `docs/PIPELINE.md`) | Built; runs once the `ANTHROPIC_API_KEY` secret is set |
| 7 to 8: validate and write, with Change log and Coverage check rows (`apply.py`) | Built |
| 9 to 10: build, browser checks, publish (`.github/workflows/daily.yml`) | Built; a failed build discards that day's data changes |
| Weekly digest email (`weekly_digest.py`, `.github/workflows/weekly-digest.yml`) | Built; needs the SMTP and `DIGEST_TO` secrets |

**Repository secrets.** `ANTHROPIC_API_KEY` (Claude, for the extraction step). For the weekly email: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `DIGEST_TO`. The recipient is a secret because the repository is public.

Run it by hand: `python pipeline/run.py --mode write|log-only [--weekly]`. Screening tests: `python -m pytest pipeline/tests -q`.

## Rebuild the dashboard

```bash
pip install -r requirements.txt
python3 tracker_build/build_tracker.py      # reads the workbook, writes SMR_Pipeline_Tracker.html
cp SMR_Pipeline_Tracker.html docs/index.html
```

Never edit `SMR_Pipeline_Tracker.html` by hand. Change the workbook (data) or `tracker_build/template.html` (layout), then rebuild.

## Run the checks

```bash
npm install && npx playwright install chromium
./tests/run_all.sh
```

Each check opens the built page, exercises one feature and fails on any page error. `CHROME_PATH` can point to an installed Chrome instead of the Playwright browser.

## Workbook at a glance

| Sheet | Holds |
| --- | --- |
| Projects | One row per project or signal (a signal has no named developer at a specific site) |
| Milestones | Met project milestones only, each with date, note and source |
| Updates | Dated developments, graded Binding, Formal step, Intent or Setback |
| Designs, Design milestones | Reactor designs and their sourced maturity steps (levels 1 to 5) |
| Design reviews, Approval processes | Where each regulator stands on each design, and each country's approval route |
| Sources | Every source cited: organisation, title, URL, date |
| Verification | Phase 1 audit of inherited records (Dec 2026, all closed) |
| Coverage check | Check against ENSREG, EU SMR Alliance, OECD NEA, UK pipeline and WNA lists |

Data as of 12 December 2026.
