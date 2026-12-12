> Source of truth for this spec: the shared doc https://claude.ai/artifact/KQCyK7nt2Ni5y2YD6ManYM (exported 12 Dec 2026). Update both together.

# SMR Tracker daily update pipeline: sources, capture rules and data flow

12 Dec 2026

## Purpose and principles

The tracker updates itself once a day. A scheduled job reads a fixed list of trusted sources, keeps only news that passes the relevance filter, turns each item into workbook changes under the capture rules below, rebuilds the dashboard and publishes it. Changes are applied directly, not queued for approval. Every change is logged so it can be checked and reverted.

Six principles carry over from the Phase 1 clean-up (Dec 2026):

1. **The workbook is the single source of truth.** The pipeline writes only to `SMR_Pipeline_Tracker_data.xlsx`. The dashboard is always rebuilt from it by `build_tracker.py`, never edited by hand.
2. **No source, no change.** Every row the pipeline writes carries a `source_id` that points to a row in the Sources sheet with organisation, title, URL and document date.
3. **Facts, not forecasts.** The pipeline records what happened (filed, granted, signed, started, ended). Announced targets go only in the target fields, with their own source.
4. **Event date, not article date.** A milestone takes the date the step happened. If only the month is known, it is stored as YYYY-MM.
5. **Projects, signals and designs follow the sorting rule.** A named developer at a specific site is a project. An agreement with no site is a signal. Evidence about the reactor itself belongs to the design.
6. **Ask answers come only from the tracker's own data.** The Ask box and the Summarise buttons never call a model or the web. They assemble answers from the records already in the dashboard.

## Daily flow from source to dashboard

One run a day, at 06:00 UK time (01:00 New York), takes ten steps. Each step writes to the run log, so a reader can trace any dashboard figure back to the article that changed it.

1. **Collect.** Pull new items from every Tier 1 to 3 source since the last run, using RSS feeds where they exist and page checks where they don't (regulator project pages, reference lists). A page check keeps the last copy of the page as lines of text; when the page changes, only the lines that are new are sent on, so the model reads what changed and not the whole page. A change that only removes lines raises no item.
2. **Deduplicate.** Drop items already seen (same URL), and group stories about the same event from different outlets. Keep the highest-tier source as the citation.
3. **Screen for relevance.** A keyword pass, then a model pass, apply the relevance filter. Items that fail are logged as "Out of scope" with the reason. A feed summary can leave out the key words, so an item that fails on headline and summary but looks like nuclear news gets a second look: the article is fetched and screened again on its body text (paragraph-length lines only, so menus and "related stories" boxes don't count). At most 40 articles a run get a second look; items failed for an out-of-scope topic (fusion, uranium mining) never do. Items caught this way are marked "Full text" in the run log.
4. **Match.** Link each item to existing records (project id, design id, country) using names, aliases, developers and sites already in the workbook. An item that matches nothing becomes a candidate new record.
5. **Classify.** Decide which capture rule applies: new record, project milestone, financing step, vendor commitment, design milestone, design review, update, setback or correction.
6. **Extract.** Fill the exact fields the rule needs (date, value, note, source details). Each field must be stated in the source text. Nothing is inferred.
7. **Validate.** Run the checks in the Safeguards section. A change that fails is not written and goes to the run log as "Held: failed check".
8. **Write.** Apply the change to the workbook. Add or reuse the Sources row, add a Change log row, and add a Coverage check row for any new record.
9. **Build and test.** Run `build_tracker.py`, then the browser tests. If either fails, the day's workbook changes are thrown away and the dashboard stays on yesterday's version, because the code cannot always tell which change broke it. The day's articles go back in the queue and are read again at the next run. An article that fails twice is set aside, kept out of the queue and named in the digest for a person to look at.
10. **Publish.** Commit the workbook, the built HTML and the run log to GitHub, and publish the dashboard. A short daily digest lists what changed.

## Sources

The pipeline reads four tiers of sources, and a change may cite only Tiers 1 to 3. They are the same sources the 166 Phase 1 checks and the coverage check relied on. Of today's 158 source rows, World Nuclear News (57), NEI Magazine (17) and NucNet (6) are the most cited trade press. The rest are regulators, governments and companies.

| Tier | What it is | Sources | How it is read | Can it be cited? |
| --- | --- | --- | --- | --- |
| 1 | Regulators and governments | ONR, Environment Agency and GOV.UK (incl. the Advanced Nuclear Pipeline list), ASNR SMR projects page, PAA, SÚJB, CNCAN, SSM, STUK, ANVS, FANC, US NRC, CNSC, Government of Sweden (state aid), Polish climate ministry (decisions in principle), European Commission, ENSREG | Page checks for changes; RSS where offered | Yes, preferred |
| 2 | Developers, vendors and utilities | Rolls-Royce SMR, GE Vernova Hitachi, Holtec, Westinghouse, X-energy, NuScale (incl. SEC filings), EDF, newcleo, Blykalla, Steady Energy, Last Energy, Orlen Synthos Green Energy, ČEZ, Fortum, Vattenfall, Nuclearelectrica, Fermi Energia, Norsk Kjernekraft, French start-ups (Jimmy, Calogena, Stellaria, Hexana, Otrera, Blue Capsule) | Press release pages and RSS | Yes, for their own steps |
| 3 | Trusted trade press | World Nuclear News, NEI Magazine, NucNet, ANS Nuclear Newswire | RSS, daily | Yes, when it reports a dated step |
| 4 | Discovery only | General news, national press, LinkedIn, blogs, aggregators | Keyword alerts | No. Used only to find a story, then the pipeline looks for a Tier 1 to 3 source |

**Reference lists checked weekly, not daily:** ENSREG SMR dashboard, EU SMR Industrial Alliance project list, OECD NEA SMR dashboard, UK Advanced Nuclear Pipeline, WNA country profiles. A new entry on any of them becomes a Coverage check row and, if it passes the rules, a new record.

**Source rules**

- Prefer the party that took the step: the regulator for a licence, the government for state aid, the company for a contract.
- A trade press story is enough when it gives the date and the parties. Upgrade to Tier 1 or 2 when one is found.
- Live pages with no publication date (such as the ASNR projects page) are stored with "Read YYYY-MM-DD" as the document date.
- A source that contradicts the workbook wins only if it is newer or higher tier. Otherwise the conflict is logged and nothing changes.

## Relevance filter

An item passes only if it meets all three tests: the right place, the right technology, and a concrete step by a named party. These tests come from the decisions taken in Phase 1, such as dropping the Italian SOLO deal because it was a US deal, and ruling out Slovenia's JEK2 because it is a large reactor.

| Test | In scope | Out of scope |
| --- | --- | --- |
| Place | A project or signal in Europe: EU members, the UK, Norway, Switzerland, Ukraine, the Western Balkans and Turkey | Projects outside Europe, including deals by European firms abroad (for example Terra Innovatum's US deal) |
| Place, exception | Steps outside Europe that move the maturity of a design already tracked (a licence, design approval, investment decision or start-up anywhere, such as BWRX-300 at Darlington) | Other non-European news about a tracked design (sales talks, conference talks) |
| Technology | Any design in the Designs sheet; any new design up to about 500 MWe per unit; and any reactor a Tier 1 to 3 source calls an SMR or small modular reactor, whatever its size. Also microreactors, heat-only reactors, and demonstrators or research reactors built to lead to one (ALFRED, HTGR-POLA, Thorizon Pioneer) | Large reactors (EPR, AP1000, APR1400, JEK2), fusion, fuel and supply-chain-only deals, waste and decommissioning |
| Concrete step | A dated, named step: an agreement signed, an application filed, a permit granted or refused, funding awarded, a site chosen, a design selected or dropped, a project ended | Policy statements with no developer, studies with no named party, opinion, forecasts, vendor marketing with no counterparty, conference talk, job news |

**Edge cases already settled**

- A country with only a government working group and no developer or design (Croatia, Serbia) is not added. It goes in the Coverage check as "Out of scope" and is re-checked when a developer appears.
- Marine propulsion counts when a named European developer runs a funded study (the VARD signal in Norway).
- A company that leaves a project is a setback, not out of scope. Nuclearelectrica ending its NuScale contract in Dec 2026 is the model case.
- National nuclear policy is the one exception to the technology and concrete-step tests: a law passed, a ban lifted, a support scheme approved or a national SMR strategy adopted in a European country updates the Policy sheet (see National policy below), even when it concerns large reactors.

## Capture rules

Each relevant item becomes one or more workbook changes under exactly one rule from the table below. The rules use the definitions already in the workbook's Read me sheet, so the pipeline and a human editor apply the same standard. Stages, maturity levels and the order book are never written directly. The build computes them from these rows.

### Which record it belongs to

1. Named developer plus a specific site or site shortlist: a **project** (Projects sheet, with `dev` and `site` milestones).
2. Otherwise an agreement, MoU or study between named parties: a **signal** (same sheet, no `site` milestone, so its stage computes as Interest).
3. Otherwise evidence about the reactor itself (funding, test rig, regulator review, licence or plant anywhere): a **design** change.
4. A record is created only when no existing record matches on developer, site and design. A signal that gains a site becomes a project by adding the `site` milestone, keeping its id.

### What each kind of news changes

| News | Sheet and field | Rule |
| --- | --- | --- |
| Developer or owner named for a project | Milestones `dev` | The party that will own or run the plant, not a vendor or adviser |
| Site or site shortlist named | Milestones `site`; Projects `site`, `lat`, `lon` | A municipality or plant site. A region or a "study of options" is not a site |
| Reactor design chosen | Milestones `design`; Projects `design_id` | Only when the developer names one design. A choice among several stays `none` |
| Site, planning or environmental step filed | Milestones `approvals` | EIA, decision in principle, spatial plan, UK Advanced Nuclear Framework entry |
| Nuclear site or construction licence applied for | Milestones `lic_filed` | French creation authorisation, ONR nuclear site licence, Swedish nuclear approval application, CNCAN filing |
| Binding project agreement signed | Milestones `contract`; Projects `vendor_commitment` | Early works, FEED, JDA, JV or land deal for specific units. `Contract` for units, `Agreement` for JDA, FEED or JV |
| Construction licence granted | Milestones `permit_granted` | For this project's site only. A design approval never counts |
| Final investment decision | Milestones `fid` | Unconditional only. A conditional or board "intent" is an Update graded Intent |
| First nuclear concrete, grid connection | Milestones `concrete`, `operation` | The regulator or operator must confirm |
| Financing step | Projects `financing_level`, `financing_note`, `financing_source` | 1 development funding, 2 public support applied for, 3 support or debt committed, 4 financial close. State aid is financing, not licensing. Vendor funding goes to the design |
| Design funding, test work | Design milestones level 1 | Funding round, grant or test facility for the design |
| Regulator design review under way | Design milestones level 2; Design reviews row | GDA step, safety options request, preparatory review, joint early review. ENSREG "early dialogue" alone stays level 1 |
| Design approved anywhere | Design milestones level 3; Design reviews `Approved` | Certification, approval, or a licence to build that covers the design (Canada) |
| Reference plant committed or operating anywhere | Design milestones levels 4 and 5 | First unit's FID or construction start (4), grid connection (5) |
| Step in a country's design route | Design reviews `step_no`, `status` | Status at that step: Approved, Completed, Under way, Requested, Halted, Suspended |
| Target date or unit count stated | Projects `target_operation_stated`, `units`, `total_mwe` | Only as stated by the developer, with its own source |
| Any other dated development | Updates row | Grade Binding, Formal step, Intent or Setback. Only Binding and Formal steps can move a stage, and only through a milestone |

### National policy

The **Policy** sheet holds, for each country, one row per topic: *Nuclear law and stance*, *State support for new build* and *SMR plan*. Each row has a short status, a strength (2 = in place, 1 = partial or in progress, 0 = none yet or against), one plain sentence, a date and a source.

- Change a row (`set_policy`) only when a national law, government decision, support scheme or SMR strategy is adopted, changed, struck down or dropped. Proposals, debates and opinions are not changes; a bill counts once it is passed.
- Support schemes for large reactors count (they set the terms SMRs will be judged against). Company plans do not belong here; they are projects or signals.
- The new row replaces the old one for that country and topic; the Change log keeps the old status. Every policy change is a check in the manager email.

### Setbacks and corrections

- **A party leaves or a project ends:** add an Update graded Setback and change only what the source states. Example: Doicești's design set to `none` and its design milestone removed after NuScale's exit.
- **A site is dropped:** remove the `site` milestone so the record becomes a signal (as with Helen in Finland).
- **A review is paused:** set the Design reviews status to Halted or Suspended. The design keeps its maturity level.
- **A record proves wrong:** correct it and note the reason in the Change log. A record is deleted only when the source shows it was never in scope (as with the US SOLO deal).

### Writing style for notes

Notes are one plain sentence in British spelling, with no em dashes. They name the parties and the step, for example "EIA documentation for the Temelín SMR submitted to the Ministry of the Environment". No adjectives, no forecasts, no quotes.

## Safeguards before a change is written

Changes go in without approval, so the checks run in code, not by eye. A change that fails any check is held, not written, and appears in the daily digest under "Held" with the reason.

**Hard checks (a failure blocks the change)**

- The source is Tier 1 to 3, opens, and its text contains the key fact (party name, step and date) the change relies on.
- Every row has a `source_id`, and every id exists in Sources.
- Values are allowed values: milestone keys, financing levels 0 to 4, grades, review statuses, design ids, country names.
- The date is on or before the run date, and not earlier than the record's previous step where order is fixed (for example `permit_granted` after `lic_filed`).
- Exact duplicates are refused: same record, field and value.
- A second report of the same event is held: an update graded Binding, Formal step or Setback is held if the same record already has an update of that grade dated within 21 days.
- A new record has no close match among existing names, developers or sites. A near match is held as a possible duplicate.
- The build and all browser tests pass with the change in place.

**Extra care (the change is written but flagged in the digest)**

- Anything that moves a project to Licensed to build or further, or a design to level 3 or higher.
- Any setback, deletion or removal of a milestone.
- A change resting only on Tier 3 trade press.
- A new country entering the tracker.
- More than 10 changes to one record, or more than 40 in one run, which may point to a parsing error.

**Model use.** The model reads and classifies. Code does the checking and writing. The model must quote the sentence in the source that supports each field, and the check confirms that quote appears in the page text.

## Audit trail and reverting

Every change can be traced to an article and undone in one step. Three records make that possible.

- **Change log sheet (new).** One row per field changed: `run_id`, `changed_at`, `sheet`, `record_id`, `field`, `old_value`, `new_value`, `rule`, `source_id`, `supporting_quote`, `flag`. It is not read by the build.
- **Run log.** One file per run in the repository (`runs/YYYY-MM-DD.json`): every item collected, its relevance decision and reason, and what it became (written, held or out of scope).
- **Git history.** Each run is one commit with the workbook, the built HTML and the run log. Reverting a run means reverting its commit.

**Daily digest.** A short note after each run, in plain language: what changed (grouped by country), what was held and why, and what was flagged for extra care. Each day's digest is saved as a file in the repository.

**Policy stories.** A story about national nuclear policy in a European country (a nuclear law, ban or phase-out, state aid, a contract for difference, an energy or nuclear strategy) passes the screen even without an SMR term, so the Policy sheet stays current.

**Two weekly emails.** The *manager* email (to `DIGEST_TO`) has everything: the numbers, model cost, open checks, what changed, what was held back and any source still failing. The *user* email (Bcc to the addresses in `DIGEST_USERS`) has only what changed on the dashboard. Both carry the draft notice and the AI caveat.

**Checks and email replies.** A written change that moves a design to level 3 or higher, moves a project to Licensed to build or further, records a setback or removal, or adds a record also gets a numbered row in the **Checks** sheet (`check_no`, `flagged_on`, `record_id`, `op`, `summary`, `why`, `source_id`, `status`, `resolved_on`, `resolution`, `undo`). The `undo` column holds the exact recipe to reverse the change, taken before it was written. The manager email lists every open check by number, and the manager replies to it:

- `ok 1 3` confirms checks 1 and 3; `ok all` confirms every check in that email.
- `wrong 2` undoes check 2 on the next daily run: the rows it added are removed or the earlier values put back, the undo is written to the Change log, and the change is not written again from the same source (`pipeline/state/rejected.json`).

Replies are read by `pipeline/replies.py` at the start of each daily run (Gmail IMAP, same app password). A reply counts only if it comes from the `DIGEST_TO` address and its subject still carries the digest's reference code (`[ref XXXXXX]`, made from the mail password, valid 21 days); each reply is used once. If the rebuilt dashboard fails its checks, the undo is discarded with the rest of the day's changes and the reply is read again the next day. After a good build the manager gets a short email saying what was done.

**Existing sheets keep their roles.** Verification stays the record of the Phase 1 clean-up. Coverage check gets a row for every new record the pipeline creates and every reference-list entry it rules out.

## How the workbook feeds the dashboard

`build_tracker.py` reads the workbook, computes stages, maturity levels and the order book, and writes all data into one self-contained HTML file. Nothing on the page is typed by hand, so a workbook change shows on every tab at the next build.

| Workbook sheet | What the build computes | Where it shows |
| --- | --- | --- |
| Projects + Milestones | Record type (project or signal), stage, momentum, site licensing step | Overview, Countries, Projects, country and project profiles |
| Projects (`financing_level`, `vendor_commitment`) | Financing ladder, firmness of each commitment | Projects, Order book, Fleet forming simulator |
| Designs + Design milestones | Maturity level (furthest sourced level) | Designs, Order book ladder, Countries design KPIs |
| Design reviews + Approval processes | Where each regulator stands, step by step | Design profile, country profile, Method page |
| Updates | Latest changes, what to watch | Updates tab, every profile's Latest section, Overview |
| Sources | Source link on every milestone, update and review | Click-for-detail on every checklist step |
| Read me (As of) | Data date | Header and every "as of" label |

**The Ask box and Summarise buttons use only this data.** They find the country, design or project named in the question and assemble a brief from its records, newest evidence first, with sources. No model or web call is made when someone uses the dashboard. The note under each brief now says it is assembled from the tracker's own sourced data only.

## Hosting, schedule and open decisions

The pipeline will live in a repository on Edgar's personal GitHub for now. It can move to a CATF organisation later without changing the code.

**Set-up**

- **Repository:** public, holding the workbook, `tracker_build/` (template, build script, map data), the pipeline code, the browser tests, `runs/` and the digest.
- **Schedule:** a GitHub Actions workflow runs daily at 06:00 UK time, and can also be run by hand.
- **Secrets:** an Anthropic API key and email-sending credentials for the weekly digest, stored as repository secrets and never in the code. All sources are public.
- **Dashboard hosting:** GitHub Pages serves the built HTML at a fixed link. Export buttons work there, unlike in the artifact viewer. Pages is free on a public repository. Longer-term hosting will be decided later.
- **Model calls:** only the relevance screen and the extraction step use the model. Most items are dropped by the keyword pass first, which keeps daily cost low.

**Build order**

1. Create the repository and move the tracker files in, with the current workbook as the starting point.
2. Add the Change log sheet, and the source list as a config file (`sources.yaml`) with tier, feed or page, and check frequency.
3. Build collect, deduplicate and screen. Run it for a week in log-only mode to tune the filter against items we already captured by hand in Phase 1.
4. Add match, classify, extract, validate and write. Test them on the Phase 1 changes, which have known right answers.
5. Switch on daily writing, publishing and the digest.

**Open decisions**

- [x] Turkey (settled 12 Dec): counts as Europe.
- [ ] Size rule (settled 12 Dec): named design list, plus anything up to about 500 MWe, plus anything a source calls an SMR. New designs are added and flagged in the digest.
- [ ] Digest (settled 12 Dec): daily file in the repository, emailed weekly.
- [ ] Hosting (settled 12 Dec): public repository on Edgar's GitHub with GitHub Pages for now; longer-term hosting to be decided later.
