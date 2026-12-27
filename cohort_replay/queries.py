"""Typed cohort definitions and a single aggregate query path."""

import json
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .normalize import HBA1C_CODE, INGREDIENT_SEPARATOR, lab_unit

Concept = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Value = Annotated[Decimal, Field(max_digits=24, decimal_places=12)]
OPERATORS = {"gt": ">", "gte": ">=", "eq": "=", "lte": "<=", "lt": "<"}
TEMPORAL_FILTERS = {
    "later_day": "observation.event_day > treatment.first_day",
    "later_time": "observation.event_time > treatment.first_time",
}


class LabFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Concept
    operator: Literal["gt", "gte", "eq", "lte", "lt"]
    value: Value
    unit: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]


class CohortDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diagnosis: Concept | None = None
    drug: Concept | None = None
    minimum_age_at_start: int | None = Field(default=None, ge=0, le=130)
    lab: LabFilter | None = None
    lab_after_start: bool = False

    @model_validator(mode="after")
    def check_definition(self):
        if not any((self.diagnosis, self.drug, self.lab)):
            raise ValueError("Provide a diagnosis, drug or lab filter.")
        if self.minimum_age_at_start is not None and not self.drug:
            raise ValueError("An age-at-start filter requires a drug.")
        if self.lab_after_start and not (self.drug and self.lab):
            raise ValueError("A post-treatment lab filter requires a drug and a lab.")
        return self

    def normalized(self):
        lab = self.lab.model_copy(update={"unit": lab_unit(self.lab.unit)}) if self.lab else None
        return self.model_copy(update={"drug": self.drug.casefold() if self.drug else None, "lab": lab})


OFFICIAL_QUESTION = (
    "How many patients aged 18 or over at their first metformin start, "
    "with type 2 diabetes, had an HbA1c above 5.7% on a later calendar day?"
)
OFFICIAL = CohortDefinition(
    diagnosis="44054006", drug="metformin", minimum_age_at_start=18, lab_after_start=True,
    lab=LabFilter(code=HBA1C_CODE, operator="gt", value=Decimal("5.7"), unit="%"),
)


def count_patients(connection, definition: CohortDefinition, *, replay_timestamps=False):
    definition = definition.normalized()
    cte, join = "", ""
    arguments = []
    filters = []
    if definition.drug:
        shifted = definition.minimum_age_at_start is not None and any(
            row[1] == "age_at_start" for row in connection.execute("PRAGMA table_info('medications')").fetchall()
        )
        age_column = ", min(age_at_start) AS first_age" if shifted else ""
        timestamp_column = ", min(event_time) AS first_time" if replay_timestamps else ""
        cte = f"""
            WITH treatment AS (
                SELECT patient_key, min(event_day) AS first_day {timestamp_column} {age_column}
                FROM medications WHERE list_contains(string_split(ingredient, ?), ?) OR drug_code = ?
                GROUP BY patient_key
            )
        """
        join = "JOIN treatment USING (patient_key)"
        arguments.extend((INGREDIENT_SEPARATOR, definition.drug, definition.drug))
    if definition.diagnosis:
        filters.append("""
            EXISTS (SELECT 1 FROM conditions diagnosis
                    WHERE diagnosis.patient_key = patient.patient_key AND diagnosis.snomed_code = ?)
        """)
        arguments.append(definition.diagnosis)
    if definition.minimum_age_at_start is not None:
        filters.append("treatment.first_age >= ?" if shifted else "treatment.first_day >= patient.birth_date + (? * INTERVAL '1 year')")
        arguments.append(definition.minimum_age_at_start)
    if definition.lab:
        operator = OPERATORS[definition.lab.operator]
        timing = ""
        if definition.lab_after_start:
            timing_rule = "later_time" if replay_timestamps else "later_day"
            timing = f"AND {TEMPORAL_FILTERS[timing_rule]}"
        filters.append(f"""
            EXISTS (
                SELECT 1 FROM observations observation
                WHERE observation.patient_key = patient.patient_key
                  AND observation.loinc_code = ? AND observation.unit = ?
                  AND observation.numeric_value {operator} ? {timing}
            )
        """)
        arguments.extend((definition.lab.code, definition.lab.unit, definition.lab.value))
    where = " AND ".join(filters) or "TRUE"
    return connection.execute(f"""
        {cte}
        SELECT count(DISTINCT patient.patient_key)
        FROM patients patient {join} WHERE {where}
    """, arguments).fetchone()[0]


def receipt(connection, definition: CohortDefinition):
    revision, rules_version = connection.execute(
        "SELECT revision, rules_version FROM dataset_run"
    ).fetchone()
    normalized = definition.normalized()
    return {
        "dataset_revision": revision,
        "rules_version": rules_version,
        "definition": normalized.model_dump(mode="json"),
        "reproduce": "cohort-replay verify --db ./local/cohort.duckdb --query-file query.json",
    }


def query_from_json(path):
    return CohortDefinition.model_validate(json.loads(path.read_text(encoding="utf-8")))
