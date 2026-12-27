import csv
from datetime import date
from decimal import Decimal

import duckdb
import pytest
from fastapi.testclient import TestClient

from cohort_replay.api import create_app
from cohort_replay.fixtures import demonstrate_bad_inputs, replay, write_demo_csvs
from cohort_replay.ingest import IngestError, ingest
from cohort_replay.queries import OFFICIAL, CohortDefinition, count_patients


def append_csv(folder, table, rows):
    with (folder / f"{table}.csv").open("a", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows(rows)


def make_boundary_folder(folder):
    folder.mkdir()
    cohort = [
        # birthday, prescription dates, (lab day or timestamp, value) pairs, diabetes diagnosis date
        ("2006-06-01", ["2024-06-01T22:00:00-05:00"], [("2024-06-02T00:05:00+05:00", "6.0")], "2025-01-01"),
        ("2006-06-02", ["2024-06-01"], [("2024-06-02", "6.0")], "2023-01-01"),
        ("1980-01-01", ["2024-06-03", "2024-06-01"], [("2024-06-02", "6.0")], "2023-01-01"),
        ("1980-01-01", ["2024-06-01T09:00:00Z"], [("2024-06-01T16:00:00Z", "8")], "2023-01-01"),
        ("1980-01-01", ["2024-06-01"], [("2024-06-02", "5.7")], "2023-01-01"),
        ("1980-01-01", ["2024-06-01"], [("2024-06-02", "5.70001")] * 2, "2023-01-01"),
        ("1980-01-01", ["2024-06-01"], [("2024-06-02", "9")], None),
        ("1980-01-01", ["2024-06-01"], [("2024-05-31", "9")], "2023-01-01"),
    ]
    append_csv(folder, "patients", [["Id", "BIRTHDATE", "FIRST"]])
    append_csv(folder, "conditions", [["PATIENT", "START", "CODE"]])
    append_csv(folder, "medications", [["PATIENT", "START", "CODE", "DESCRIPTION"]])
    append_csv(folder, "observations", [["PATIENT", "DATE", "CODE", "VALUE", "UNITS", "TYPE"]])
    for i, (birth, prescriptions, labs, diagnosis) in enumerate(cohort):
        patient = f"source-patient-{i}"
        append_csv(folder, "patients", [[patient, birth, "NeverStoreThisName"]])
        if diagnosis:
            append_csv(folder, "conditions", [[patient, diagnosis, "44054006"]])
        append_csv(folder, "medications", [
            [patient, start, "synthetic-code", "metFORMIN / sitagliptin"] for start in prescriptions
        ])
        append_csv(folder, "observations", [[patient, day, "4548-4", val, "%", "numeric"] for day, val in labs])
    return cohort


def reference_count(cohort):
    total = 0
    for birthday, prescriptions, labs, diagnosis in cohort:
        birth = date.fromisoformat(birthday)
        first = min(date.fromisoformat(day[:10]) for day in prescriptions)
        age = first.year - birth.year - ((first.month, first.day) < (birth.month, birth.day))
        has_lab = any(date.fromisoformat(day[:10]) > first and Decimal(value) > Decimal("5.7") for day, value in labs)
        total += bool(diagnosis and age >= 18 and has_lab)
    return total


def test_official_calendar_count_and_reusable_filters(tmp_path):
    source = tmp_path / "source"
    cohort = make_boundary_folder(source)
    db_file = tmp_path / "cohort.duckdb"
    report = ingest(source, db_file)
    assert report["tables"]["observations"]["duplicates"] == 1
    assert reference_count(cohort) == 3
    with duckdb.connect(str(db_file), read_only=True) as db:
        assert count_patients(db, OFFICIAL) == reference_count(cohort)
        assert count_patients(db, CohortDefinition(diagnosis="44054006")) == 7
        assert count_patients(db, CohortDefinition(drug="synthetic-code")) == 8
        assert count_patients(db, CohortDefinition(drug="sitagliptin")) == 8
        assert "NeverStoreThisName" not in repr(db.execute("SELECT * FROM patients").fetchall())
        assert "source-patient" not in repr(db.execute("SELECT * FROM patients").fetchall())
        keys = db.execute("SELECT patient_key FROM patients ORDER BY patient_key").fetchall()
    ingest(source, db_file)
    with duckdb.connect(str(db_file), read_only=True) as db:
        assert db.execute("SELECT patient_key FROM patients ORDER BY patient_key").fetchall() == keys


@pytest.mark.parametrize(("size", "status"), [(0, "suppressed"), (9, "suppressed"), (10, "released")])
def test_api_small_count_release(tmp_path, size, status):
    folder = tmp_path / "source"
    folder.mkdir()
    write_demo_csvs(folder)
    file = folder / "conditions.csv"
    file.write_text("".join(file.read_text().splitlines(keepends=True)[:size + 1]))
    database = tmp_path / "test.duckdb"
    ingest(folder, database)
    with TestClient(create_app(database)) as client:
        response = client.post("/api/cohorts/count", json={"diagnosis": "44054006"})
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == status
        if status == "released":
            assert body["count"] == size
        else:
            assert "count" not in body
            assert "count" not in body["receipt"]
        error = client.post("/api/cohorts/count", json={"unsupported": "NeverEchoThis"})
        assert error.status_code == 422
        assert "NeverEchoThis" not in error.text
        assert client.get("/").status_code == 200


def test_replay_and_bad_input_fixtures():
    playback = replay()
    assert playback["official"]["count"] == 12
    assert playback["timestamp_variant"]["count"] == 24
    report = demonstrate_bad_inputs()
    assert (report["input"], report["accepted"], report["rejected"]) == (27, 24, 3)
    assert {item["reason"] for item in report["reasons"]} == {
        "invalid_date", "unexpected_hba1c_unit", "unknown_patient",
    }


def test_failed_reimport_preserves_snapshot(tmp_path):
    source = tmp_path / "source"
    write_demo_csvs(source)
    database = tmp_path / "test.duckdb"
    expected = ingest(source, database)["dataset_revision"]
    (source / "conditions.csv").write_text("WRONG\n")
    with pytest.raises(IngestError, match="required columns"):
        ingest(source, database)
    with duckdb.connect(str(database), read_only=True) as db:
        assert db.execute("SELECT revision FROM dataset_run").fetchone()[0] == expected
        assert count_patients(db, OFFICIAL) == 12


def test_shifted_dates_preserve_age_and_order(tmp_path):
    source = tmp_path / "source"
    make_boundary_folder(source)
    target = tmp_path / "test.duckdb"
    ingest(source, target)
    def days():
        with duckdb.connect(str(target), read_only=True) as db:
            assert count_patients(db, OFFICIAL) == 3
            return db.execute("""
                SELECT patient_key, birth_date, c.event_day, m.event_day, o.event_day
                FROM patients JOIN conditions c USING(patient_key)
                JOIN medications m USING(patient_key) JOIN observations o USING(patient_key)
                ORDER BY patient_key, m.event_day, o.event_day
            """).fetchall()
    original = days()
    ingest(source, target, shift_dates=True)
    for before, after in zip(original, days(), strict=True):
        assert before[0] == after[0]
        offsets = {(y - x).days for x, y in zip(before[1:], after[1:])}
        assert len(offsets) == 1 and 0 not in offsets
