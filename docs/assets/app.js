const byId = id => document.getElementById(id);
const form = byId("controls");
const threshold = byId("threshold");
let receipt;

function describe(result) {
  return result.status === "released" ? String(result.count) : "Withheld";
}

function render() {
  const valid = threshold.validity.valid;
  threshold.setAttribute("aria-invalid", String(!valid));
  byId("error").textContent = valid ? "" : "Enter a percentage from 0 to 100.";
  byId("comparison").textContent = "";
  byId("receipt").hidden = !valid;
  byId("grid").replaceChildren();
  byId("key").hidden = true;
  if (!valid) {
    receipt = null;
    byId("total").textContent = "Check threshold";
    byId("why").textContent = "";
    return;
  }
  const timestamp = form.elements.timing.value === "time";
  const definition = {...official, lab: {...official.lab, value: threshold.value}};
  const result = cohort(definition, timestamp);
  const released = result.status === "released";
  byId("total").textContent = released ? result.count + " of " + cases.length : "Withheld";
  const explanation = timestamp
    ? "Both groups qualify because both lab times follow the first dose."
    : "Only the next-day group qualifies. The 4 pm test falls on the treatment start date.";
  byId("why").textContent = released ? explanation :
    "Fewer than 10 cases qualify. Counts below 10 are hidden. Each test must exceed " + threshold.value + "%.";
  if (released) {
    byId("key").hidden = false;
    for (let i = 0; i < cases.length; i++) {
      const dot = document.createElement("span");
      if (i < result.count) dot.className = "included";
      byId("grid").append(dot);
    }
  }
  receipt = {
    dataset: "Synthetic demo · 24 cases",
    timing: timestamp ? "later timestamp" : "later calendar day",
    definition: {...definition, lab_after_start: undefined},
    result,
  };
  byId("definition").textContent = JSON.stringify(receipt, null, 2);
}

form.addEventListener("input", render);
form.addEventListener("reset", () => queueMicrotask(render));
form.addEventListener("submit", event => {
  event.preventDefault();
  render();
  byId("receipt").open = true;
  byId("receipt").querySelector("summary").focus();
});
byId("boundary").onclick = () => {
  threshold.value = "6.4";
  render();
};
byId("download").onclick = () => {
  const blob = new Blob([JSON.stringify(receipt, null, 2)], {type: "application/json"});
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "cohort-receipt.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
byId("replay").onclick = () => {
  if (!threshold.reportValidity()) return;
  const definition = {...official, lab: {...official.lab, value: threshold.value}};
  const day = cohort(definition);
  const time = cohort(definition, true);
  byId("comparison").textContent = "HbA1c above " + threshold.value +
    "%. Later calendar day — " + describe(day) + ". Later timestamp — " + describe(time) + "." +
    (day.status === "released" ? " The timestamp rule includes the same-day group." : " Counts below 10 are hidden.");
};

const labels = {
  unexpected_hba1c_unit: "HbA1c must be measured in percent.",
  invalid_date: "February 30 is not a valid date.",
  unknown_patient: "The patient key does not match the patient file.",
};
byId("faults").onchange = () => { byId("validation").textContent = ""; };
byId("bad-inputs").onclick = () => {
  const selected = Array.from(document.querySelectorAll("#faults input:checked"), input => input.value);
  const report = validationReport(selected);
  byId("validation").textContent = report.rejected + " of " + report.input + " observations rejected. " +
    report.reasons.map(item => labels[item.reason]).join(" ");
};
render();

let worker;
const answer = byId("local-answer");
const fingerprint = byId("fingerprint");
function stopReview() {
  worker?.terminate();
  worker = null;
  byId("cancel").hidden = true;
  byId("calculate").disabled = false;
}
byId("archive-form").oninput = () => {
  stopReview();
  answer.textContent = "";
  fingerprint.textContent = "";
};
byId("cancel").onclick = () => {
  stopReview();
  answer.textContent = "Check canceled.";
};
byId("archive-form").onsubmit = event => {
  event.preventDefault();
  stopReview();
  const file = byId("zip").files[0];
  const cutoff = byId("cutoff").valueAsNumber;
  fingerprint.textContent = "";
  if (file.size > 128 * 1024 * 1024) {
    answer.textContent = "Use the Python importer for archives above 128 MiB.";
    return;
  }
  answer.textContent = "Opening ZIP…";
  const fail = () => {
    stopReview();
    answer.textContent = "Could not read the archive. Check the four CSV files or run the Python importer.";
  };
  try {
    worker = new Worker("./assets/archive.js");
    byId("cancel").hidden = false;
    byId("calculate").disabled = true;
    worker.onerror = fail;
    worker.onmessage = ({data}) => {
      if (data.error) return fail();
      if (data.progress) {
        answer.textContent = data.progress;
        return;
      }
      const result = data.result.status === "Released" ? data.result.count + " patients" : "Withheld (under 10)";
      answer.textContent = result + " · HbA1c above " + cutoff + "% on a later day.";
      const verifiedArchive = "25e439014b91d5b6cd88288d3ab57b98ea24d6e824d5dc61c9b199e3f68a450e";
      const identity = data.digest === verifiedArchive
        ? "Matches the organizer’s archive."
        : "Different ZIP fingerprint. Repacking the same files also changes the fingerprint.";
      fingerprint.textContent = identity + " SHA-256 · " + data.digest;
      stopReview();
    };
    worker.postMessage({file, threshold: cutoff});
  } catch {
    fail();
  }
};
