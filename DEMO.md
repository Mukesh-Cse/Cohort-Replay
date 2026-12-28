# Cohort Replay live demo

**Opening line:** Two researchers can use the same patient records and answer the same question differently. Here, all it takes is a blood test from the afternoon a prescription started.

1. Open the official snapshot and select **Run official query**. The result is **66 distinct patients**. Open the receipt to show the versioned criteria and the query definition a reviewer can download and rerun.
2. Select **Run both rules**. The invented fixture produces **12** with the correct later-calendar-day rule and **24** with the later-timestamp rule. Point to the 9 a.m. treatment start, the 4 p.m. lab, and the midnight boundary.
3. Select **Run validation checks**. Show all three rejections from the separate fixture: impossible date, incompatible HbA1c unit, and unknown patient.
4. Open **Try a different HbA1c threshold**. Use a judge-suggested value and show the revised query receipt. If fewer than 10 patients qualify, point to the suppression status.
5. Close with: “The lab happened after the prescription. It still wasn’t on a later day. You can rerun both rules and see the difference.”

## Finalist checks

| Judge question | Evidence |
| --- | --- |
| How did you check 66? | Run `cohort-replay review` on the ZIP. A raw Python calculation independently selects qualifying patients and must agree with the DuckDB query before the new snapshot is published. Both paths use the same documented parsing rules. |
| Why does the replay use a fixture? | It guarantees a visible case at the timing boundary. The official data and its result remain separate. The fixture runs both variants through the same query engine. |
| What if you ask several overlapping questions? | Counts under 10 are suppressed. Repeated public releases across overlapping cohorts would require additional disclosure controls. See [DESIGN.md](DESIGN.md). |
| Can a different question be answered live? | Change the threshold in the UI or use the typed API to change the drug, code, operator, or temporal rule. Run `pytest` after a code change. |
| What did the import discard? | The local review report reconciles every source file and groups removals by reason. Absolute eGFR is kept out of the selected indexed eGFR unit series. The official HbA1c uses percent. |

[Watch the three-minute demo](demo/cohort-replay.mp4) · [Transcript](demo/transcript.md) · [WebVTT captions](demo/cohort-replay.vtt)

## Verified official run

| File | Input rows | Accepted | Duplicates | Rejected |
| --- | ---: | ---: | ---: | ---: |
| Patients | 3,539 | 3,539 | 0 | 0 |
| Conditions | 35,874 | 35,874 | 0 | 0 |
| Medications | 371,210 | 371,210 | 0 | 0 |
| Observations | 1,480,409 | 1,464,520 | 1,249 | 14,640 |

The import normalized 40 numeric measurement units and quarantined 14,640 absolute eGFR observations that could not be combined with indexed eGFR under a single unit. Both calculations returned **66** using rule version `2026.2` and dataset revision `f2e71c7e8efef65d4025a871c2a59ba7e942006cac6c5060a677ca918fdd9fe4`.

## Brief audit

| Requirement | Implementation and evidence |
| --- | --- |
| Four files, configurable input and row accounting | The review command accepts a ZIP or CSV directory. Each removal is recorded by table, ordinal, disposition and reason. The table above reconciles the full run. |
| Normalization and linkage | Calendar parsing, ingredient mapping, lab-unit handling and per-rule totals are implemented in the importer. Invalid links are quarantined. See the [design notes](DESIGN.md). |
| Private aggregate API | A local key produces stable surrogate IDs. The API accepts typed diagnosis, drug and lab filters. Boundary tests cover zero, nine and ten. Cross-query disclosure limitations are documented. |
| Bad inputs | The recorded walkthrough shows three rejected cases. The CLI can derive these mutations from the supplied archive with the check-fixtures input option. |
| Optional date shift and original feature | Both the shifted and unshifted imports returned 66. The same-day replay demonstrates a timing error with 12 versus 24 on the fixture. |
| Submission | Setup and reproduction instructions are in the README. The repository includes the walkthrough, design notes, AI log and tests. The archive and snapshots stay local. |
