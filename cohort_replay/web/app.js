const byId = (id) => document.getElementById(id);
let preset;
let definitionToDownload;

async function request(path, data) {
  const options = data === undefined ? {} : {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(data),
  };
  const response = await fetch(path, options);
  if (!response.ok) throw new Error("Request failed");
  return response.json();
}

function countLabel(result) {
  return result.status === "released" ? result.count.toLocaleString("en-US") : "Suppressed";
}

async function setup() {
  try {
    const [health, query] = await Promise.all([request("/health"), request("/api/preset")]);
    preset = query.definition;
    byId("connection").textContent = health.dataset === "fixture" ? "Synthetic demo dataset" : "Imported snapshot";
    byId("run").disabled = false;
    byId("run-alternate").disabled = false;
  } catch {
    byId("connection").textContent = "Dataset unavailable";
    byId("result-note").textContent = "Import a dataset or start the synthetic demo.";
  }
}

async function runCohort(definition, label) {
  const buttons = [byId("run"), byId("run-alternate")];
  buttons.forEach((button) => { button.disabled = true; });
  byId("answer-label").textContent = label;
  byId("result").textContent = "—";
  byId("receipt").hidden = true;
  definitionToDownload = undefined;
  byId("result-note").textContent = "Running query…";
  try {
    const data = await request("/api/cohorts/count", definition);
    byId("result").textContent = countLabel(data);
    const datasetName = data.dataset === "fixture" ? "synthetic fixture" : "imported snapshot";
    byId("result-note").textContent = data.status === "released"
      ? `Distinct patients in the ${datasetName}.`
      : "Counts under 10 are withheld.";
    const receipt = data.receipt;
    definitionToDownload = JSON.stringify(receipt.definition, null, 2);
    byId("receipt-revision").textContent = `Dataset ${receipt.dataset_revision.slice(0, 12)} · Rules ${receipt.rules_version}`;
    byId("receipt-definition").textContent = definitionToDownload;
    byId("receipt-command").textContent = data.dataset === "fixture"
      ? "Run this definition through the local demo's Query API."
      : receipt.reproduce;
    byId("receipt").hidden = false;
  } catch {
    byId("result-note").textContent = "The query could not run. Check the dataset and retry.";
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

byId("run").addEventListener("click", () => runCohort(preset, "Official cohort result"));
byId("alternate-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const value = byId("threshold").value;
  const definition = {...preset, lab: {...preset.lab, value}};
  runCohort(definition, `Cohort result · HbA1c > ${value}%`);
});

byId("download").addEventListener("click", () => {
  if (!definitionToDownload) return;
  const url = URL.createObjectURL(new Blob([definitionToDownload], {type: "application/json"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = "query.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

byId("replay").addEventListener("click", async () => {
  const button = byId("replay");
  const status = byId("replay-status");
  button.disabled = true;
  status.textContent = "Running both interpretations…";
  try {
    const {official, timestamp_variant: variant} = await request("/api/replay/same-day-lab", {});
    byId("official-count").textContent = countLabel(official);
    byId("variant-count").textContent = countLabel(variant);
    status.textContent = official.status === "released" && variant.status === "released"
      ? `The timestamp rule admits ${variant.count - official.count} extra patients in this fixture.`
      : "At least one fixture result was suppressed.";
  } catch {
    status.textContent = "The replay failed. Try again.";
  } finally {
    button.disabled = false;
  }
});

const reasonLabels = {
  invalid_date: "Impossible calendar date",
  unexpected_hba1c_unit: "Incompatible HbA1c unit",
  unknown_patient: "Patient missing from the patient file",
};

byId("bad-inputs").addEventListener("click", async () => {
  const button = byId("bad-inputs");
  const output = byId("validation");
  button.disabled = true;
  output.textContent = "Running the import on the validation fixture…";
  try {
    const report = await request("/api/replay/bad-inputs", {});
    output.textContent = `${report.rejected} of ${report.input} fixture observations rejected.`;
    const list = document.createElement("ul");
    for (const {reason, rows} of report.reasons) {
      const item = document.createElement("li");
      item.textContent = `${reasonLabels[reason] ?? reason} · ${rows} row${rows === 1 ? "" : "s"}`;
      list.append(item);
    }
    output.append(list);
  } catch {
    output.textContent = "The validation checks did not finish. Try again.";
  } finally {
    button.disabled = false;
  }
});

setup();
