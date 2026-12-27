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
