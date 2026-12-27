from zipfile import ZipFile

import duckdb
import pytest

from cohort_replay import review
from cohort_replay.fixtures import write_demo_csvs
from cohort_replay.ingest import IngestError
from cohort_replay.queries import OFFICIAL, count_patients


def test_review_zip_reconciles_and_verifies(tmp_path):
    source = tmp_path / "source"
    write_demo_csvs(source, include_bad_inputs=True)
    dataset = tmp_path / "demo.zip"
    with ZipFile(dataset, "w") as archive:
        for file in source.iterdir():
            archive.write(file, f"nested/{file.name}")
        archive.writestr("../outside.txt", "This member must not be extracted.")
    destination = tmp_path / "reviewed.duckdb"
    result = review.review_dataset(dataset, destination)
    assert result["result"]["count"] == 12
    assert result["tables"]["observations"]["rejected"] == 3
    mutations = review.verify_source_mutations(dataset)
    assert mutations["rejected"] == 3
    assert {issue["reason"] for issue in mutations["reasons"]} == {
        "invalid_date", "unexpected_hba1c_unit", "unknown_patient",
    }
    assert result["dataset_revision"] == result["receipt"]["dataset_revision"]
    assert not (tmp_path / "outside.txt").exists()
    with duckdb.connect(str(destination), read_only=True) as db:
        assert count_patients(db, OFFICIAL) == 12


def test_oracle_mismatch_keeps_existing_snapshot(tmp_path, monkeypatch):
    folder = tmp_path / "source"
    write_demo_csvs(folder)
    destination = tmp_path / "reviewed.duckdb"
    revision = review.review_dataset(folder, destination)["dataset_revision"]
    monkeypatch.setattr(review, "reference_official_count", lambda _: 11)

    with pytest.raises(IngestError, match="disagree"):
        review.review_dataset(folder, destination)

    with duckdb.connect(str(destination), read_only=True) as db:
        assert db.execute("SELECT revision FROM dataset_run").fetchone()[0] == revision
        assert count_patients(db, OFFICIAL) == 12


def test_particular_unit_conversions_preserve_values_and_reject_unmatched_dimension(tmp_path):
    source = tmp_path / "source"
    write_demo_csvs(source)
    with (source / "observations.csv").open("a", encoding="utf-8") as file:
        file.write(
            "fixture-00,2024-06-02,10834-0,8.2,g/dL,numeric\n"
            "fixture-00,2024-06-02,6768-6,32,[iU]/L,numeric\n"
            "fixture-00,2024-06-02,33914-3,60,mL/min/{1.73_m2},numeric\n"
            "fixture-01,2024-06-02,33914-3,61,mL/min/{1.73_m2},numeric\n"
            "fixture-01,2024-06-02,33914-3,65,mL/min,numeric\n"
        )
    destination = tmp_path / "reviewed.duckdb"
    result = review.review_dataset(source, destination)
    assert result["tables"]["observations"]["rejected"] == 1
    assert result["tables"]["observations"]["normalizations_before_deduplication"]["numeric_lab_units_normalized"] == 2
    with duckdb.connect(str(destination), read_only=True) as db:
        assert db.execute("""
            SELECT loinc_code, numeric_value, unit
            FROM observations WHERE loinc_code IN ('10834-0', '6768-6')
            ORDER BY loinc_code
        """).fetchall() == [("10834-0", 82, "g/L"), ("6768-6", 32, "U/L")]
