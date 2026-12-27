"""One-command dataset review with an independent raw-CSV cohort calculation."""

import csv
import shutil
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import BadZipFile, ZipFile


from .fixtures import demonstrate_bad_inputs
from .ingest import SCHEMAS, IngestError, ingest
from .normalize import HBA1C_CODE, calendar_day, drug_ingredients, lab_number, lab_unit
from .queries import OFFICIAL, count_patients, receipt
from .release import release_count


@contextmanager
def input_folder(source: Path):
    if source.is_dir():
        yield source
        return
    if not source.is_file() or source.suffix.lower() != ".zip":
        raise IngestError("Provide the four-file CSV folder or its ZIP archive.")
    names = {f"{table}.csv" for table in SCHEMAS}
    with TemporaryDirectory(prefix="cohort-source-") as directory:
        folder = Path(directory)
        try:
            with ZipFile(source) as archive:
                found = set()
                for member in archive.infolist():
                    name = PurePosixPath(member.filename).name
                    if member.is_dir() or name not in names:
                        continue
                    if name in found:
                        raise IngestError(f"The archive has more than one {name}.")
                    # Write only the expected basenames into the private temporary folder.
                    with archive.open(member) as data, (folder / name).open("wb") as target:
                        shutil.copyfileobj(data, target)
                    found.add(name)
                missing = sorted(names - found)
                if missing:
                    raise IngestError(f"Missing files in the archive: {', '.join(missing)}")
        except (BadZipFile, RuntimeError):
            raise IngestError("The ZIP archive is invalid or unreadable.") from None
        yield folder


def _rows(folder, table):
    with (folder / f"{table}.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, strict=True):
            if None not in row and all(value is not None for value in row.values()):
                yield row


def _adult_on(birthday, day):
    try:
        anniversary = birthday.replace(year=birthday.year + 18)
    except ValueError:
        if birthday.month != 2 or birthday.day != 29 or birthday.year + 18 > date.max.year:
            return False
        anniversary = birthday.replace(year=birthday.year + 18, day=28)
    return day >= anniversary


def reference_official_count(folder: Path) -> int:
    """Calculate the assigned cohort with Python sets and a streaming CSV pass.

    Date, medication, unit and decimal parsing are shared with ingestion.
    Patient linkage, earliest exposure, joining and eligibility are evaluated here
    without querying the imported tables.
    """
    dates_of_birth = {}
    conflicts = set()
    for row in _rows(folder, "patients"):
        patient = row["Id"].strip()
        if not patient:
            continue
        try:
            birthday = calendar_day(row["BIRTHDATE"].strip())
        except ValueError:
            continue
        if dates_of_birth.setdefault(patient, birthday) != birthday:
            conflicts.add(patient)

    diabetes = set()
    for row in _rows(folder, "conditions"):
        patient = row["PATIENT"].strip()
        if patient not in dates_of_birth or patient in conflicts or row["CODE"].strip() != "44054006":
            continue
        try:
            calendar_day(row["START"].strip())
        except ValueError:
            continue
        diabetes.add(patient)

    first_exposure = {}
    for row in _rows(folder, "medications"):
        patient = row["PATIENT"].strip()
        if patient not in diabetes or not row["CODE"].strip():
            continue
        if "metformin" not in drug_ingredients(row["DESCRIPTION"]):
            continue
        try:
            start = calendar_day(row["START"].strip())
        except ValueError:
            continue
        first_exposure[patient] = min(start, first_exposure.get(patient, start))

    eligible = {
        patient: start for patient, start in first_exposure.items()
        if _adult_on(dates_of_birth[patient], start)
    }
    qualified = set()
    threshold = Decimal("5.7")
    for row in _rows(folder, "observations"):
        patient = row["PATIENT"].strip()
        if patient not in eligible or patient in qualified:
            continue
        if row["CODE"].strip() != HBA1C_CODE or lab_unit(row["UNITS"]) != "%":
            continue
        try:
            lab_day = calendar_day(row["DATE"].strip())
            value = lab_number(row["VALUE"].strip())
        except ValueError:
            continue
        if lab_day > eligible[patient] and value > threshold:
            qualified.add(patient)
    return len(qualified)


def review_dataset(source: Path, database: Path, *, shift_dates=False):
    with input_folder(source) as folder:
        checked = {}

        def check_snapshot(db):
            start = perf_counter()
            reference = reference_official_count(folder)
            total = count_patients(db, OFFICIAL)
            if reference != total:
                raise IngestError("The raw CSV reference and imported cohort disagree. No count was released.")
            checked.update(
                result=release_count(total),
                receipt=receipt(db, OFFICIAL),
                verification_seconds=round(perf_counter() - start, 3),
            )

        start = perf_counter()
        report = ingest(folder, database, shift_dates=shift_dates, check_snapshot=check_snapshot)
        return {
            **report,
            **checked,
            "verification": "Independent raw CSV cohort calculation matches the DuckDB result.",
            "review_seconds": round(perf_counter() - start, 3),
        }

def verify_source_mutations(source: Path):
    with input_folder(source) as folder:
        for row in _rows(folder, "observations"):
            if row["CODE"].strip() != HBA1C_CODE or lab_unit(row["UNITS"]) != "%":
                continue
            try:
                sample_day = calendar_day(row["DATE"].strip()).isoformat()
                sample_value = str(lab_number(row["VALUE"].strip()))
            except ValueError:
                continue
            report = demonstrate_bad_inputs(sample_day=sample_day, sample_value=sample_value)
            return {**report, "fixture": "Source-derived HbA1c mutations with invented patient keys"}
    raise IngestError("No valid HbA1c observation was available to derive malformed input cases.")
