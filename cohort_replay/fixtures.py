"""Invented records matching the source layout. No source dataset is bundled."""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from .ingest import ingest
from .queries import OFFICIAL, count_patients
from .release import release_count


def write_demo_csvs(folder: Path, *, include_bad_inputs=False, sample_day="2024-06-03", sample_value="6.4"):
    folder.mkdir(parents=True, exist_ok=True)
    records = {
        "patients": [["Id", "BIRTHDATE"]],
        "conditions": [["PATIENT", "START", "CODE"]],
        "medications": [["PATIENT", "START", "CODE", "DESCRIPTION"]],
        "observations": [["PATIENT", "DATE", "CODE", "VALUE", "UNITS", "TYPE"]],
    }
    for i in range(24):
        patient = f"fixture-{i:02}"
        records["patients"].append([patient, "1988-01-01"])
        records["conditions"].append([patient, "2024-01-01", "44054006"])
        records["medications"].append([patient, "2024-06-01T09:00:00Z", "fixture-rx", "Metformin"])
        lab_date = "2024-06-02" if i < 12 else "2024-06-01"
        records["observations"].append([patient, f"{lab_date}T16:00:00Z", "4548-4", "6.4", "%", "numeric"])
    if include_bad_inputs:
        records["observations"].extend([
            ["fixture-00", sample_day, "4548-4", sample_value, "mg/dL", "numeric"],
            ["fixture-23", "2024-02-30", "4548-4", sample_value, "%", "numeric"],
            ["unknown-fixture", sample_day, "4548-4", sample_value, "%", "numeric"],
        ])
    for table, rows in records.items():
        with (folder / f"{table}.csv").open("w", newline="", encoding="utf-8") as file:
            csv.writer(file).writerows(rows)


def replay():
    with TemporaryDirectory() as temp:
        path = Path(temp)
        write_demo_csvs(path)
        # Pass each variant through the same SQL cohort engine. Timestamps only
        # exist in this isolated fixture and use a fixed, explicit wall clock.
        with duckdb.connect(":memory:") as connection:
            connection.execute("""
                CREATE TABLE patients AS SELECT Id AS patient_key, BIRTHDATE::DATE AS birth_date
                FROM read_csv_auto(?)
            """, [str(path / "patients.csv")])
            connection.execute("""
                CREATE TABLE conditions AS SELECT PATIENT AS patient_key, CODE::VARCHAR AS snomed_code
                FROM read_csv_auto(?)
            """, [str(path / "conditions.csv")])
            connection.execute("""
                CREATE TABLE medications AS
                SELECT PATIENT AS patient_key, left(START, 10)::DATE AS event_day,
                       left(START, 19)::TIMESTAMP AS event_time,
                       CODE AS drug_code, lower(DESCRIPTION) AS ingredient
                FROM read_csv(?, all_varchar = true)
            """, [str(path / "medications.csv")])
            connection.execute("""
                CREATE TABLE observations AS
                SELECT PATIENT AS patient_key, left(DATE, 10)::DATE AS event_day,
                       left(DATE, 19)::TIMESTAMP AS event_time, CODE AS loinc_code,
                       VALUE::DECIMAL(24,12) AS numeric_value, UNITS AS unit
                FROM read_csv(?, all_varchar = true)
            """, [str(path / "observations.csv")])
            return {
                "fixture": "Invented same-day lab scenario",
                "official": release_count(count_patients(connection, OFFICIAL)),
                "timestamp_variant": release_count(count_patients(connection, OFFICIAL, replay_timestamps=True)),
            }


def demonstrate_bad_inputs(*, sample_day="2024-06-03", sample_value="6.4"):
    with TemporaryDirectory() as temp:
        path = Path(temp)
        write_demo_csvs(path, include_bad_inputs=True, sample_day=sample_day, sample_value=sample_value)
        report = ingest(path, path / "demo.duckdb")
        return {"fixture": "Invented input validation scenario", **report["tables"]["observations"]}
