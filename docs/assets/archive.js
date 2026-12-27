// The selected file and all row-level work stay inside this worker.
importScripts("./vendor/fflate.js", "./vendor/papa.js");

const schema = {
  patients: ["Id", "BIRTHDATE"],
  conditions: ["PATIENT", "CODE", "START"],
  medications: ["PATIENT", "CODE", "DESCRIPTION", "START"],
  observations: ["PATIENT", "CODE", "DATE", "VALUE", "UNITS"],
};

function day(raw) {
  const value = raw.trim();
  if (!/^\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:?\d\d)?)?$/.test(value)) return null;
  const date = value.slice(0, 10);
  if (new Date(date).toJSON()?.slice(0, 10) !== date || !Number.isFinite(Date.parse(value))) return null;
  return date;
}

function readTable(archive, table, consume) {
  postMessage({progress: "Reading " + table + "…"});
  let found = false;
  const files = fflate.unzipSync(archive, {
    filter(entry) {
      if (entry.name.split("/").pop() !== table + ".csv") return false;
      if (found || entry.originalSize > 450 * 1024 * 1024) throw Error();
      found = true;
      return true;
    },
  });
  if (!found) throw Error();
  const bytes = Object.values(files)[0];
  const text = new TextDecoder("utf-8", {fatal: true}).decode(bytes);
  let index;
  let width;
  Papa.parse(text, {
    delimiter: ",", skipEmptyLines: true, chunkSize: 1024 * 1024,
    chunk(batch) {
      if (batch.errors.length) throw Error();
      for (const fields of batch.data) {
        if (!index) {
          index = Object.fromEntries(fields.map((name, i) => [name, i]));
          width = fields.length;
          if (Object.keys(index).length !== width || schema[table].some(name => !Object.hasOwn(index, name))) throw Error();
        } else if (fields.length === width) {
          consume(fields, index);
        }
      }
    },
  });
  if (!index) throw Error();
}

function calculate(archive, threshold) {
  const patients = new Map();
  readTable(archive, "patients", (row, col) => {
    const id = row[col.Id].trim();
    const birth = day(row[col.BIRTHDATE]);
    if (!id || !birth) return;
    if (patients.has(id)) {
      if (patients.get(id).birth !== birth) patients.get(id).conflict = true;
      return;
    }
    const birthday = new Date(birth);
    birthday.setUTCFullYear(birthday.getUTCFullYear() + 18);
    if (birth.endsWith("-02-29")) birthday.setUTCDate(0);
    patients.set(id, {birth, adult: birthday.toISOString().slice(0, 10)});
  });
  readTable(archive, "conditions", (row, col) => {
    if (row[col.CODE].trim() !== "44054006") return;
    const patient = patients.get(row[col.PATIENT].trim());
    if (patient && day(row[col.START])) patient.diabetes = true;
  });
  readTable(archive, "medications", (row, col) => {
    if (!row[col.CODE].trim() || !/\bmetformin\b/i.test(row[col.DESCRIPTION])) return;
    const patient = patients.get(row[col.PATIENT].trim());
    const start = day(row[col.START]);
    if (patient && start && (!patient.start || patient.start > start)) patient.start = start;
  });
  readTable(archive, "observations", (row, col) => {
    if (row[col.CODE].trim() !== "4548-4" || !/^(%|percent|percentage)$/i.test(row[col.UNITS].trim())) return;
    const patient = patients.get(row[col.PATIENT].trim());
    if (!patient?.diabetes || patient.conflict || !patient.start || patient.start < patient.adult) return;
    const value = row[col.VALUE].trim();
    if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value)) return;
    if (day(row[col.DATE]) > patient.start && Number(value) > threshold && Number(value) < 1e12) {
      patient.qualified = true;
    }
  });
  return Array.from(patients.values()).filter(patient => patient.qualified).length;
}

onmessage = async ({data}) => {
  try {
    const bytes = await data.file.arrayBuffer();
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    const digest = Array.from(hash, byte => byte.toString(16).padStart(2, "0")).join("");
    const count = calculate(new Uint8Array(bytes), data.threshold);
    const result = count < 10 ? {status: "Withheld"} : {status: "Released", count};
    postMessage({result, digest});
  } catch {
    postMessage({error: true});
  }
};
