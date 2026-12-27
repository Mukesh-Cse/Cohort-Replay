# Cohort Replay

Cohort Replay imports Dumroo's four synthetic clinical CSVs, answers the metformin and HbA1c research question, and shows how a plausible timing error changes eligibility. The researcher interface releases only aggregate cohort results. The rule replay and malformed-input panel use built-in invented fixtures.

## Run the demo

[Watch the short browser walkthrough](demo/cohort-replay.mp4). It uses the invented fixture.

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
cohort-replay ingest --data-dir /path/to/coherent-clinical-data-csv --db ./local/cohort.duckdb
cohort-replay verify --db ./local/cohort.duckdb
cohort-replay serve --db ./local/cohort.duckdb
```

The import prints reconciliation totals for all four tables. The verification command prints an aggregate or a suppression status and the rule receipt. Download the query definition from the app and reproduce it with:

```sh
cohort-replay verify --db ./local/cohort.duckdb --query-file query.json
```

After replacing a snapshot, restart the local app before reviewing the new revision. For simultaneous demos, use separate database paths or change the web port with `--port`.

## Query API

Open [interactive API docs](http://127.0.0.1:8000/docs) to modify a question live. For example, count adults aged 18 or over on their first metformin start with a later-day HbA1c strictly above 6.5% and a type 2 diabetes diagnosis from any date:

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

For a smaller question, send just `{"diagnosis":"44054006"}`. Filter drug exposures by the original RxNorm code or the normalized label. The official question is available through `GET /api/preset`. A result below 10 always returns a suppression status and omits the total.

See [DESIGN.md](DESIGN.md) for normalization, release limitations, and the development AI log. The organizer's data is distributed separately under CC BY 4.0, according to the [official brief](https://xazzsjczyjrggfokgowy.supabase.co/functions/v1/hackathon-materials/brief/f97537e1f7d63eb1a56983e4d5ef1ead9032ec2a12f1e899573f42f5e2d1dbee.pdf?name=Dumroo-Hackathon-3-Clinical-Data-Platform).
