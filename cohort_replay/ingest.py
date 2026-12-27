"""Collect safe row-level diagnostics and atomically publish a DuckDB snapshot."""

import csv
import hashlib
import hmac
import json
import os
import secrets
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pyarrow as pa

from .normalize import (
    HBA1C_CODE,
    INGREDIENT_SEPARATOR,
    RULES_VERSION,
    calendar_day,
    drug_ingredients,
    lab_unit,
    numeric_lab,
)

SCHEMAS = {
    "patients": ("Id", "BIRTHDATE"),
    "conditions": ("PATIENT", "START", "CODE"),
    "medications": ("PATIENT", "START", "CODE", "DESCRIPTION"),
    "observations": ("PATIENT", "DATE", "CODE", "VALUE", "UNITS", "TYPE"),
}
TEXT = pa.string()
DAY = pa.date32()
ROW = pa.int64()
SIGNATURE = ("signature", TEXT)
TABLE_FIELDS = {
    "patients": [("row_ordinal", ROW), ("patient_key", TEXT), ("birth_date", DAY)],
    "conditions": [
        ("row_ordinal", ROW), ("patient_key", TEXT), ("event_day", DAY),
        ("snomed_code", TEXT), SIGNATURE,
    ],
    "medications": [
        ("row_ordinal", ROW), ("patient_key", TEXT), ("event_day", DAY),
        ("drug_code", TEXT), ("ingredient", TEXT), SIGNATURE,
    ],
    "observations": [
        ("row_ordinal", ROW), ("patient_key", TEXT), ("event_day", DAY),
        ("loinc_code", TEXT), ("numeric_value", pa.decimal128(24, 12)),
        ("unit", TEXT), SIGNATURE,
    ],
    "ingest_issues": [
        ("source_table", TEXT), ("row_ordinal", ROW), ("disposition", TEXT), ("reason", TEXT),
    ],
}
BATCH_SIZE = 25_000


class IngestError(Exception):
    """An import failure that can be shown without exposing row contents."""


class ArrowBatch:
    def __init__(self, connection, table):
        self.connection = connection
        self.table = table
        self.schema = pa.schema(TABLE_FIELDS[table])
        self.columns = [[] for _ in self.schema]
        self._write(create=True)

    def append(self, *values):
        for column, value in zip(self.columns, values, strict=True):
            column.append(value)
        if len(self.columns[0]) >= BATCH_SIZE:
            self.flush()

    def flush(self):
        if self.columns[0]:
            self._write()
            self.columns = [[] for _ in self.schema]

    def _write(self, create=False):
        batch = pa.Table.from_arrays(
            [pa.array(column, type=field.type) for column, field in zip(self.columns, self.schema)],
            schema=self.schema,
        )
        self.connection.register("incoming_rows", batch)
        try:
            if create:
                self.connection.execute(f"CREATE TABLE {self.table} AS SELECT * FROM incoming_rows")
            else:
                self.connection.execute(f"INSERT INTO {self.table} SELECT * FROM incoming_rows")
        finally:
            self.connection.unregister("incoming_rows")


def _key_for(database: Path) -> bytes:
    key_path = database.with_suffix(database.suffix + ".cohort-key")
    if not key_path.exists():
        # Write the key privately and publish the completed file without replacing a competing key.
        with TemporaryDirectory(dir=database.parent) as temp:
            candidate = Path(temp) / "key"
            fd = os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(secrets.token_bytes(32))
            try:
                os.link(candidate, key_path)
            except FileExistsError:
                pass
    key = key_path.read_bytes()
    if len(key) != 32:
        raise IngestError("The local surrogate key must contain 32 bytes.")
    return key


def _records(path: Path, table: str) -> Iterator[tuple[int, dict[str, str] | None]]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            headers = next(reader, [])
            if len(headers) != len(set(headers)) or not set(SCHEMAS[table]).issubset(headers):
                raise IngestError(f"{table}.csv is missing required columns or has duplicate headers.")
            for ordinal, values in enumerate(reader, 1):
                yield ordinal, dict(zip(headers, values)) if len(values) == len(headers) else None
    except (csv.Error, UnicodeError):
        raise IngestError(f"{table}.csv has malformed CSV syntax or invalid text encoding.") from None


def _fingerprint(paths):
    revision = hashlib.sha256()
    for table, file in paths.items():
        revision.update(table.encode())
        with file.open("rb") as stream:
            revision.update(hashlib.file_digest(stream, "sha256").digest())
    return revision.hexdigest()


def _load_patients(path, key, output, issues):
    records = {}
    total = 0
    for ordinal, row in _records(path, "patients"):
        total += 1
        if row is None:
            issues.append("patients", ordinal, "rejected", "wrong_column_count")
            continue
        patient = row["Id"].strip()
        try:
            if not patient:
                raise ValueError("missing_patient_id")
            birthday = calendar_day(row["BIRTHDATE"].strip())
        except ValueError as exc:
            issues.append("patients", ordinal, "rejected", str(exc))
            continue
        records.setdefault(patient, []).append((ordinal, birthday))
    patients = {}
    for patient, entries in records.items():
        if len({birthday for _, birthday in entries}) > 1:
            for ordinal, _ in entries:
                issues.append("patients", ordinal, "rejected", "conflicting_birth_date")
            continue
        ordinal, birthday = entries[0]
        surrogate = hmac.digest(key, patient.encode(), "sha256").hex()
        patients[patient] = surrogate
        output.append(ordinal, surrogate, birthday)
        for duplicate, _ in entries[1:]:
            issues.append("patients", duplicate, "duplicate", "duplicate_patient")
    return patients, total


def _observation(row, code):
    value = row["VALUE"].strip()
    unit = lab_unit(row["UNITS"])
    if code == HBA1C_CODE and unit != "%":
        raise ValueError("unexpected_hba1c_unit")
    if code == HBA1C_CODE or row["TYPE"].strip().casefold() == "numeric":
        return numeric_lab(code, value, unit)
    # Text observations remain linkable and dated. Raw text is excluded from storage.
    return None, None


def _load_events(table, path, patients, output, issues):
    total = 0
    changes = Counter()
    for ordinal, row in _records(path, table):
        total += 1
        if row is None:
            issues.append(table, ordinal, "rejected", "wrong_column_count")
            continue
        try:
            source_id = row["PATIENT"].strip()
            if not source_id:
                raise ValueError("missing_patient_id")
            if source_id not in patients:
                raise ValueError("unknown_patient")
            raw_date = row["DATE" if table == "observations" else "START"].strip()
            event_day = calendar_day(raw_date)
            code = row["CODE"].strip()
            if not code:
                raise ValueError("missing_concept_code")
            if table == "observations":
                fields = _observation(row, code)
            elif table == "medications":
                ingredient = INGREDIENT_SEPARATOR.join(drug_ingredients(row["DESCRIPTION"]))
                if not ingredient:
                    raise ValueError("missing_drug_description")
                fields = (ingredient,)
            else:
                fields = ()
        except ValueError as exc:
            issues.append(table, ordinal, "rejected", str(exc))
            continue
        if len(raw_date) > 10:
            changes["timestamps_parsed_as_written_day"] += 1
        if table == "medications" and ingredient != row["DESCRIPTION"].strip():
            changes["drug_labels_normalized"] += 1
        if table == "observations" and fields[0] is not None and fields[1] != row["UNITS"]:
            changes["numeric_lab_units_normalized"] += 1
        signature = hashlib.sha256(json.dumps(list(row.values()), ensure_ascii=False).encode()).hexdigest()
        output.append(ordinal, patients[source_id], event_day, code, *fields, signature)
    return total, dict(changes)


def _finish_events(connection, table):
    # The table name comes from SCHEMAS. The signature is dropped before publication.
    connection.execute(f"""
        CREATE TEMP TABLE duplicates AS
        SELECT row_ordinal FROM {table}
        QUALIFY row_number() OVER (PARTITION BY signature ORDER BY row_ordinal) > 1
    """)
    connection.execute("""
        INSERT INTO ingest_issues
        SELECT ?, row_ordinal, 'duplicate', 'exact_duplicate' FROM duplicates
    """, [table])
    connection.execute(f"DELETE FROM {table} USING duplicates WHERE {table}.row_ordinal = duplicates.row_ordinal")
    connection.execute("DROP TABLE duplicates")
    connection.execute(f"ALTER TABLE {table} DROP COLUMN signature")


def _normalize_units(connection):
    # For non-HbA1c codes, keep the most frequent numeric unit with lexical tie-breaking.
    # Alternate units are quarantined. No unverified conversion is attempted.
    connection.execute("""
        CREATE TEMP TABLE selected_units AS
        SELECT loinc_code, unit
        FROM observations
        WHERE numeric_value IS NOT NULL
        GROUP BY loinc_code, unit
        QUALIFY row_number() OVER (PARTITION BY loinc_code ORDER BY count(*) DESC, unit) = 1
    """)
    connection.execute("""
        INSERT INTO ingest_issues
        SELECT 'observations', obs.row_ordinal, 'rejected', 'alternate_numeric_unit'
        FROM observations obs JOIN selected_units chosen USING (loinc_code)
        WHERE obs.numeric_value IS NOT NULL AND obs.unit <> chosen.unit
    """)
    connection.execute("""
        DELETE FROM observations USING selected_units
        WHERE observations.loinc_code = selected_units.loinc_code
          AND observations.numeric_value IS NOT NULL AND observations.unit <> selected_units.unit
    """)


def _shift_dates(connection, key):
    """Shift the retained calendar dates together, preserving age at each exposure."""
    patient_keys = connection.execute("SELECT patient_key FROM patients").fetchall()
    offsets = []
    for (patient,) in patient_keys:
        digest = hmac.digest(key, b"date:" + patient.encode(), "sha256")
        days = 1 + int.from_bytes(digest[:2], "big") % 365
        offsets.append((patient, days if digest[2] % 2 else -days))
    connection.execute("CREATE TEMP TABLE shifts(patient_key VARCHAR, days INTEGER)")
    if offsets:
        connection.executemany("INSERT INTO shifts VALUES (?, ?)", offsets)
    # Recalculating age from shifted birthdays can change eligibility near a leap day.
    connection.execute("""
        CREATE TABLE shifted_drugs AS
        WITH exposures AS (
            SELECT m.*, birth_date, days, date_diff('year', birth_date, event_day) AS years
            FROM medications m JOIN patients USING (patient_key) JOIN shifts USING (patient_key)
        )
        SELECT row_ordinal, patient_key, event_day + days AS event_day, drug_code, ingredient,
               years - CAST(event_day < birth_date + years * INTERVAL '1 year' AS INTEGER) AS age_at_start
        FROM exposures
    """)
    connection.execute("DROP TABLE medications")
    connection.execute("ALTER TABLE shifted_drugs RENAME TO medications")
    for table in ("patients", "conditions", "observations"):
        column = "birth_date" if table == "patients" else "event_day"
        connection.execute(f"""
            UPDATE {table} SET {column} = {column} + shifts.days
            FROM shifts WHERE {table}.patient_key = shifts.patient_key
        """)
    connection.execute("DROP TABLE shifts")


def _write_snapshot(connection, paths, key, revision):
    writers = {table: ArrowBatch(connection, table) for table in TABLE_FIELDS}
    issues = writers["ingest_issues"]
    patients, total = _load_patients(paths["patients"], key, writers["patients"], issues)
    totals = {"patients": total}
    normalizations = {}
    for table in ("conditions", "medications", "observations"):
        totals[table], normalizations[table] = _load_events(table, paths[table], patients, writers[table], issues)
    for writer in writers.values():
        writer.flush()
    for table in ("conditions", "medications", "observations"):
        _finish_events(connection, table)
    _normalize_units(connection)
    metrics = {}
    for table, total in totals.items():
        accepted = connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        issue_rows = connection.execute("""
            SELECT disposition, reason, count(*) FROM ingest_issues
            WHERE source_table = ? GROUP BY disposition, reason ORDER BY disposition, reason
        """, [table]).fetchall()
        dispositions = Counter()
        for disposition, _, count in issue_rows:
            dispositions[disposition] += count
        if total != accepted + sum(dispositions.values()):
            raise IngestError(f"Row reconciliation failed for {table}.csv.")
        metrics[table] = {
            "input": total,
            "accepted": accepted,
            "duplicates": dispositions["duplicate"],
            "rejected": dispositions["rejected"],
            "reasons": [{"disposition": d, "reason": r, "rows": n} for d, r, n in issue_rows],
            "normalizations_before_deduplication": normalizations.get(table, {}),
        }
    connection.execute("CREATE TABLE dataset_run (revision VARCHAR, rules_version VARCHAR, report JSON)")
    connection.execute("INSERT INTO dataset_run VALUES (?, ?, ?)", [revision, RULES_VERSION, json.dumps(metrics)])
    connection.execute("CHECKPOINT")
    return metrics


def ingest(
    data_dir: Path,
    database: Path,
    *,
    shift_dates: bool = False,
    check_snapshot: Callable[[duckdb.DuckDBPyConnection], None] | None = None,
):
    paths = {table: data_dir / f"{table}.csv" for table in SCHEMAS}
    missing = [file.name for file in paths.values() if not file.is_file()]
    if missing:
        raise IngestError(f"Missing files: {', '.join(missing)}")
    database.parent.mkdir(parents=True, exist_ok=True)
    revision = _fingerprint(paths)
    key = _key_for(database)
    with TemporaryDirectory(prefix=".cohort-", dir=database.parent) as temp:
        draft = Path(temp) / "snapshot.duckdb"
        with duckdb.connect(str(draft)) as connection:
            report = _write_snapshot(connection, paths, key, revision)
            if shift_dates:
                _shift_dates(connection, key)
                connection.execute("UPDATE dataset_run SET rules_version = rules_version || '-shifted'")
            if check_snapshot is not None:
                check_snapshot(connection)
        if _fingerprint(paths) != revision:
            raise IngestError("The input changed during import. Retry with a fixed set of files.")
        draft.chmod(0o600)
        os.replace(draft, database)
    return {"dataset_revision": revision, "rules_version": RULES_VERSION + ("-shifted" if shift_dates else ""), "tables": report}
