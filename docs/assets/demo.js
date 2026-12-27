const official = {
  diagnosis: "44054006", drug: "metformin", minimum_age_at_start: 18,
  lab: {code: "4548-4", operator: "gt", value: "5.7", unit: "%"},
  lab_after_start: true,
};

const cases = Array.from({length: 24}, (_, index) => ({
  id: index, diagnosis: "44054006", age: 36, drug: "metformin",
  started: "2024-06-01T09:00:00Z",
  measured: index < 12 ? "2024-06-02T16:00:00Z" : "2024-06-01T16:00:00Z",
  code: "4548-4", unit: "%", value: 6.4,
}));

function cohort(definition, useTimestamp = false) {
  const cutoff = useTimestamp ? 20 : 10;
  const matches = cases.filter(row =>
    row.diagnosis === definition.diagnosis && row.drug === definition.drug &&
    row.age >= definition.minimum_age_at_start && row.code === definition.lab.code &&
    row.unit === definition.lab.unit && row.value > Number(definition.lab.value) &&
    row.measured.slice(0, cutoff) > row.started.slice(0, cutoff)
  );
  const count = new Set(matches.map(row => row.id)).size;
  return count < 10 ? {status: "suppressed"} : {status: "released", count};
}

function validationReport() {
  const sample = cases[0];
  const rows = [...cases, {...sample, unit: "mg/dL"},
    {...sample, measured: "2024-02-30T16:00:00Z"}, {...sample, id: -1}];
  const known = new Set(cases.map(row => row.id));
  const failures = new Map();
  for (const row of rows) {
    let reason;
    if (!known.has(row.id)) reason = "unknown_patient";
    else if (row.unit !== "%") reason = "unexpected_hba1c_unit";
    else if (new Date(row.measured).toJSON()?.slice(0, 10) !== row.measured.slice(0, 10)) reason = "invalid_date";
    if (reason) failures.set(reason, (failures.get(reason) ?? 0) + 1);
  }
  return {
    input: rows.length, rejected: [...failures.values()].reduce((sum, n) => sum + n, 0),
    reasons: Array.from(failures, ([reason, rows]) => ({reason, rows})),
  };
}

async function request(path, definition) {
  switch (path) {
    case "/health": return {dataset: "fixture"};
    case "/api/preset": return {definition: official};
    case "/api/cohorts/count":
      return {...cohort(definition), dataset: "fixture",
        receipt: {definition, dataset_revision: "demo-24-v1", rules_version: "2026.2"}};
    case "/api/replay/same-day-lab":
      return {official: cohort(official), timestamp_variant: cohort(official, true)};
    case "/api/replay/bad-inputs": return validationReport();
    default: throw new Error("Unknown demo operation");
  }
}
