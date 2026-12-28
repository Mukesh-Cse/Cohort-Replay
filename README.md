# Cohort Replay · Does the 4 p.m. lab count?

Metformin starts at 9 a.m. The patient's HbA1c is high at 4 p.m. Both events happened on Tuesday. **Does “after starting treatment” include that test?**

Cohort Replay lets clinical researchers run both interpretations on the same records, see how the patient count changes, and give a reviewer the exact rule to rerun.

**Dumroo Problem 3** · **66 patients** met the diabetes, metformin and HbA1c criteria on the official synthetic data · **10 tests passed**

[Try the live demo](https://mukesh-cse.github.io/Cohort-Replay/) · [Watch the 3-minute demo](https://cdn.jsdelivr.net/gh/Mukesh-Cse/Cohort-Replay@ad5117f/demo/cohort-replay.mp4) · [Read the transcript](demo/transcript.md) · [Run locally](#quick-start) · [Inspect the evidence](#results-and-validation) · [Design and AI log](DESIGN.pdf)

![Controlled replay of 24 synthetic patients. A later calendar day includes 12. A later timestamp includes all 24.](demo/replay.png)

## How one word changes a study

Dumroo specifies a **later calendar day**. Tuesday's test is too early. A timestamp comparison admits it, even though both queries look reasonable in a code review.

A researcher receiving a count alone cannot tell which interpretation the analyst used. Rerunning the same SQL will faithfully repeat the mistake. In the **24-person example above**, changing just the time comparison doubles the count. We built this example to expose that boundary deliberately.

Cohort Replay gives the reviewer three ways to challenge an answer.

| Question | What the reviewer can do |
| --- | --- |
| Did we translate the study correctly? | Select **Run both rules**. The same query engine switches one comparison while the example records stay fixed. |
| Did the import change the answer? | Run **review**. A second calculation reads the raw CSVs. A disagreement blocks replacement of the previous database. |
| Can another analyst reproduce it? | Open **Answer receipt**, check the dataset revision and rules version, then download the query definition and rerun it locally. |

## Results and validation

### The official study

![Cohort Replay showing the released result of 66 distinct patients on the imported snapshot](demo/official.png)

The query starts at each patient's **earliest metformin START**. It checks age **18 or older on that date**, accepts diabetes **SNOMED 44054006** from any date, and requires at least one later-day HbA1c **LOINC 4548-4 strictly above 5.7%**. Calendar dates follow the source as written. Repeat qualifying labs still contribute one person.

| Check on the organizer's four files | Result | Inspect |
| --- | ---: | --- |
| DuckDB query on the cleaned snapshot | **66** | [Receipt and import report](demo/evidence/recheck.json) |
| Python calculation from source CSVs | **66** | [Eligibility logic](cohort_replay/review.py) |
| Optional per-patient date shift | **66** | [Shifted run](demo/evidence/shifted.json) |

The two calculations implement eligibility separately and share parsing rules. Agreement checks the total. A shared parsing error or two different groups of equal size could pass this check.

### Where every row went

| Input | Read | Retained | Duplicates | Rejected |
| --- | ---: | ---: | ---: | ---: |
| `patients.csv` | 3,539 | 3,539 | 0 | 0 |
| `conditions.csv` | 35,874 | 35,874 | 0 | 0 |
| `medications.csv` | 371,210 | 371,210 | 0 | 0 |
| `observations.csv` | 1,480,409 | 1,464,520 | 1,249 | 14,640 |
| **Total** | **1,891,032** | **1,875,143** | **1,249** | **14,640** |

All 14,640 rejected observations were kidney filtration readings. Absolute and body-surface-area-indexed eGFR have different meanings. The importer kept the indexed series and recorded each excluded row's source table, ordinal and reason locally. It also normalized 40 numeric lab units before deduplication.

**One recorded run** took 53.781 seconds from the prepared CSV folder through publication, including 14.015 seconds for verification. The timer starts after ZIP extraction. These are single-run observations on this dataset.

### What happens when something goes wrong?

| Controlled test | Observed behavior |
| --- | --- |
| Introduce a wrong HbA1c unit, impossible date and unknown patient | 24 of 27 observations accepted. Each defect produced one rejection with its own reason. [Mutation report](demo/evidence/source-mutations.json) |
| Ask for groups of 0, 9 and 10 people | The API omits the count at 0 and 9 and releases 10. [API tests](tests/test_cohort.py) |
| Force the reference count to disagree | Review fails and the previous snapshot stays queryable. [Review tests](tests/test_review.py) |

## How the pipeline works

```mermaid
flowchart TD
    A["Synthetic ZIP or four CSVs"] --> B["Validate, link and normalize"]
    B --> C["Draft DuckDB snapshot"]
    B --> D["Local row ledger"]
    A --> E["Python count from source CSVs"]
    C --> F["SQL count"]
    E --> G{"Counts agree?"}
    F --> G
    G -->|No| H["Discard draft"]
    G -->|Yes| I["Publish snapshot atomically"]
    I --> J["Read-only queries via FastAPI"]
    J --> K["Count or suppression status + receipt"]
```

- **Import.** [Python and PyArrow](cohort_replay/ingest.py) batch validated rows into DuckDB, keeping the pipeline runnable on one machine. The importer links `PATIENT` to `patients.Id` and substitutes stable keys. Direct identifiers stay out of the analytical tables.
- **Clinical rules.** [Normalization](cohort_replay/normalize.py) keeps combination-drug ingredients searchable and preserves RxNorm codes. A small set of explicit unit conversions limits guesswork. Date shifting uses one offset per patient and computes age first to protect birthday boundaries.
- **Research interface.** [Pydantic](cohort_replay/queries.py) validates filter combinations. [FastAPI](cohort_replay/api.py) runs parameterized queries with a fixed set of comparison operators. The browser receives aggregate results and a receipt. Eligibility follows deterministic rules that reviewers can inspect.

## Quick start

From a clone of this repository, use Python 3.11+ and a POSIX shell.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
pytest -q
cohort-replay demo
```

Open [the local app](http://127.0.0.1:8000/). Select **Run official query** on the built-in example (12), **Run both rules** (12 versus 24), then **Run validation checks** (three rejections). For terminal-only checks, run `cohort-replay check-fixtures`. Stop the demo with Ctrl+C before starting the imported dataset on the same port.

### Reproduce the official run

On page 1 of the [Dumroo brief][brief], choose **Download the data**. Save the synthetic ZIP in the repository's `local/` directory, creating it if needed. Keep the archive, extracted files, database and adjacent key local.

```sh
cohort-replay review --input local/coherent-clinical-data-csv.zip --db local/cohort.duckdb
cohort-replay serve --db local/cohort.duckdb
```

The same `review` command accepts an extracted folder containing the four named CSVs. Open [the app](http://127.0.0.1:8000/) and run the official query. After replacing a snapshot, restart the server. Use `--port` to select another port.

<details>
<summary><strong>Reproduce a receipt, test malformed rows or shift dates</strong></summary>

Save **Answer receipt → Download query definition** as `query.json` in the repository root. Match the receipt's dataset revision and rules version before comparing outputs. The file carries the query definition only.

```sh
cohort-replay verify --db local/cohort.duckdb --query-file query.json
cohort-replay check-fixtures --input local/coherent-clinical-data-csv.zip
cohort-replay review --input local/coherent-clinical-data-csv.zip --db local/shifted.duckdb --shift-dates
```

For import alone, `cohort-replay ingest --data-dir local/coherent-clinical-data-csv --db local/import.duckdb` skips the raw reference check. Keep each database's key for stable IDs and offsets on reimport.

</details>

<details>
<summary><strong>Change the question via the API</strong></summary>

With the official snapshot running, change the threshold to 6.5% in the app or send the request below. The official archive produces a suppressed result at this threshold.


```sh
curl -sS http://127.0.0.1:8000/api/cohorts/count \
  -H 'Content-Type: application/json' \
  --data '{
    "diagnosis":"44054006",
    "drug":"metformin",
    "minimum_age_at_start":18,
    "lab_after_start":true,
    "lab":{"code":"4548-4","operator":"gt","value":"6.5","unit":"%"}
  }'
```

Use `GET /api/preset` for the official definition or post just `{"diagnosis":"44054006"}` for a diagnosis-only count. The drug filter accepts a normalized ingredient or an RxNorm code. Explore [the local API schema](http://127.0.0.1:8000/docs).

</details>

<details>
<summary><strong>Check the ZIP entirely in your browser</strong></summary>

```sh
python -m http.server 8834 --bind 127.0.0.1 --directory docs
```

Open [the standalone checker](http://127.0.0.1:8834/), expand **Run the research question on your ZIP**, select the file and choose **Check ZIP**. A browser worker uses locally bundled fflate and Papa Parse. This shortcut uses direct metformin label matching and browser numeric parsing. Use the Python review for full normalization, the row ledger and cross-check.

Original ZIP SHA-256 is `25e439014b91d5b6cd88288d3ab57b98ea24d6e824d5dc61c9b199e3f68a450e`. Repacking can change this fingerprint. The receipt identifies the CSV revision separately.

</details>

## Where this could help next

A study team could use the replay during protocol review, before analysts commit to a cohort definition. To test that benefit, measure how often reviewers catch a planted timing error and how long they take to reproduce a colleague's result.

This prototype targets **local synthetic data**. Three next steps would address its main limits.

1. **Correctness.** Compare qualifying sets inside the trusted process to catch equal counts with different membership. Validate drug mappings against a broader, clinically reviewed vocabulary.
2. **Privacy.** Two overlapping counts can reveal one person even when both exceed ten. Add authenticated access, query history and review of related releases before handling sensitive records.
3. **Scale.** Measure peak memory, import time and concurrent query latency on larger synthetic datasets before choosing a shared deployment model.

## Credits and AI use

Built by **Mukesh G** for Dumroo Hackathon 2026, Problem 3. The organizers supplied synthetic data from MITRE's Coherent Data Set under CC BY 4.0, as documented in the [challenge brief][brief].

Codex assisted with the pipeline, SQL, fixtures, UI and documentation. An early demo check expected a numeric result at 6.5%. The API correctly suppressed it. We changed the check to expect suppression. [Design decisions and AI log](DESIGN.md) · [Finalist walkthrough](DEMO.md) · [Video file](demo/cohort-replay.mp4)

[brief]: https://xazzsjczyjrggfokgowy.supabase.co/functions/v1/hackathon-materials/brief/f97537e1f7d63eb1a56983e4d5ef1ead9032ec2a12f1e899573f42f5e2d1dbee.pdf?name=Dumroo-Hackathon-3-Clinical-Data-Platform
