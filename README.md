# Cohort Replay

Cohort Replay imports Dumroo's four synthetic clinical CSVs, answers the metformin and HbA1c research question, and shows how a plausible timing error changes eligibility. The researcher interface releases only aggregate cohort results. The rule replay and malformed-input panel use built-in invented fixtures.

**Verified official result: 66 patients.** An independent pass over the CSVs produced the same count as the DuckDB query. [Demo and finalist walkthrough](DEMO.md).

## Run the demo

[Watch the three-minute narrated demo](demo/cohort-replay.mp4) · [Read the transcript](demo/transcript.md). It shows the official result and the separately labeled rule and bad-input fixtures.

Python 3.11 or newer is required. From the repository root:

```sh
python -m venv .venv
source .venv/bin/activate
pip install -e '.[test]'
cohort-replay demo
```

Open [the local app](http://127.0.0.1:8000). Run the official query on the labeled demo dataset, select **Run both rules**, and run the validation checks. The demo's official rule should return **12** and the timestamp-based rule **24**. Those values apply only to the fixture. The three invalid observations are an impossible date, an incompatible HbA1c unit, and an unknown patient.

Run the fixture checks without starting the web app with `cohort-replay check-fixtures`. Run the test suite with `pytest`.

## Run the official dataset

Download and extract the [organizer's dataset](https://dumrooai-my.sharepoint.com/:u:/g/personal/azizul_dumroo_ai/IQCNlCU_IShTT6RMLz9yHqSAAeS2A_P9ysTUT9b8mRa91F0?e=d6IsPb). Use the directory containing `patients.csv`, `conditions.csv`, `medications.csv`, and `observations.csv`. Use synthetic data only. Keep the CSVs, DuckDB snapshot, and local surrogate key out of Git.

```sh
cohort-replay review --input /path/to/coherent-clinical-data-csv.zip --db ./local/cohort.duckdb
cohort-replay serve --db ./local/cohort.duckdb
```

The review command accepts the ZIP or the extracted folder. It prints reconciliation totals for all four tables, verification status, and a receipt. It publishes the new snapshot after the raw CSV and DuckDB calculations agree. To import without running the independent verification pass, use `cohort-replay ingest --data-dir /path/to/coherent-clinical-data-csv --db ./local/cohort.duckdb`. Download the query definition from the app and reproduce it with:

```sh
cohort-replay verify --db ./local/cohort.duckdb --query-file query.json
```

To run malformed cases derived from a valid HbA1c in the official archive, run
`cohort-replay check-fixtures --input /path/to/coherent-clinical-data-csv.zip`.
It gives the generated rows invented patient keys and reports only reason totals.

After replacing a snapshot, restart the local app before reviewing the new revision. For simultaneous demos, use separate database paths or change the web port with `--port`.

## Query API

Use **Try a different HbA1c threshold** in the app for a live rule change. Open the [interactive API docs](http://127.0.0.1:8000/docs) for other supported filters. For example, count adults aged 18 or over on their first metformin start with a later-day HbA1c strictly above 6.5% and a type 2 diabetes diagnosis from any date:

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

For a smaller question, send just `{"diagnosis":"44054006"}`. Filter drug exposures by the original RxNorm code or a normalized active ingredient. The official question is available through `GET /api/preset`. A result below 10 always returns a suppression status and omits the total.

See [DESIGN.md](DESIGN.md) for normalization, release limitations, and the development AI log. The organizer's data is distributed separately under CC BY 4.0, according to the [official brief](https://xazzsjczyjrggfokgowy.supabase.co/functions/v1/hackathon-materials/brief/f97537e1f7d63eb1a56983e4d5ef1ead9032ec2a12f1e899573f42f5e2d1dbee.pdf?name=Dumroo-Hackathon-3-Clinical-Data-Platform).

## Browser verification and optional date shift

Open the hosted demo or serve the standalone checker with `python -m http.server 8834 --bind 127.0.0.1 --directory docs` and visit [the checker](http://127.0.0.1:8834/). Expand **Run the research question on your ZIP** and select the organizer's synthetic archive. Processing stays in a browser worker. The checker reports the ZIP fingerprint and a suppressed or released answer. It handles the assigned question with a configurable threshold using a direct metformin label match and browser numeric parsing. Use the Python pipeline for the complete normalization rules, rejection ledger, API and independent verification. The checker uses locally packaged fflate and Papa Parse under their included licenses.

The organizer ZIP used for verification has SHA-256 `25e439014b91d5b6cd88288d3ab57b98ea24d6e824d5dc61c9b199e3f68a450e`. Repacking the archive may change that fingerprint.

Run the optional privacy transformation with the same input and a separate output path.

```sh
cohort-replay review --input /path/to/coherent-clinical-data-csv.zip --db ./local/shifted.duckdb --shift-dates
```

The raw reference calculation uses the original dates. It must agree with the date-shifted snapshot before publication. Keep the local key beside the database for reproducible surrogate IDs and offsets on subsequent imports.
