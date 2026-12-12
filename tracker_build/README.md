# Updating the SMR Pipeline Tracker

The workbook `SMR_Pipeline_Tracker_data.xlsx` is the single source of truth. Edit blue cells only.

- **Projects**: one row per project or signal (a row is a signal when it has no sourced developer-and-site pair). Set `design_id`, `project_type` (Commercial or Demonstrator), capacity, end use, offtaker and target date only where a source states them.
- **Milestones**: set `met` to Yes, with date, note and `source_id`, when evidence exists.
- **Updates**: one row per dated event. `linked_type` is Project (id = project id) or Design (id = design id). Grade: Binding, Formal step, Intent or Setback.
- **Designs** and **Design milestones**: one row per design; design milestones at maturity levels 1 to 5, each with a source.
- **Sources**: every source_id used, with organisation, title, URL and date.
- **Read me**: change "As of" to the date of the refresh.

Then run `python3 tracker_build/build_tracker.py` from the SMR_Pipeline_Tracker folder (needs `pip install openpyxl`). It recomputes record type, stage, evidence status, momentum and design maturity, writes them back to the workbook, and rebuilds `SMR_Pipeline_Tracker.html`.

The page is a single file with no outside dependencies apart from the DM Sans web font.
