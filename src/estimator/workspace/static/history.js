import { quantityOf } from "./suggested.js";
import {
  carBoxes,
  carText,
  missingVehicle,
  NO_VEHICLE_WARNING,
  typedCar,
  vehicleGapText,
  yearProblem,
} from "./vehicle.js";

// Keep dimensions distinct using the same comparison as history.description_key.
export const lineKey = (text) =>
  text
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/(^| )kit-(?=[0-9])/g, "$1kit ");

// History names a line by its description, as "item: description" when the item is words, or
// as "description (part number)" when only the part changed.
const names = ({ code = "", description }) => [
  description,
  code + ": " + description,
  description + " (" + code + ")",
];
export const draftNames = (line) =>
  names(line).map((text) => text.trim().replace(/\s+/g, " ").toLowerCase());
export const draftKeys = (lines) => new Set(lines.flatMap(names).map(lineKey));

// A flat price typed as quantity 1 reads "1 hour" here, so the owner can see it isn't time.
export const hoursText = (quantity) =>
  quantity ? "Labor: " + quantity + (Number(quantity) === 1 ? " hour" : " hours") : "Labor hours";

// Keep unconfirmed PDFs confined to the open review. Do not use browser storage.
export function jobHistory({ api, show, field, esc, money, message }) {
  const $ = (id) => document.getElementById(id);
  const NO_VEHICLE = "<b>No make and model</b>";
  const ADMIN_ONLY = "Only the administrator can add the vehicle.";
  const vehicle = (row) =>
    [esc(carText(row.car)), missingVehicle(row.car) && NO_VEHICLE].filter(Boolean).join(" · ");
  const GAPS = '<p class="hint" id="vehicleGaps" hidden></p>';
  function showGaps(gaps) {
    $("vehicleGaps").textContent = vehicleGapText(gaps.length);
    $("vehicleGaps").hidden = !gaps.length;
  }
  const toVehicle = () => $("modal").querySelector('[data-car="make"]')?.focus();
  function readCar(id) {
    const car = typedCar($(id));
    if (yearProblem(car)) throw Error(yearProblem(car) + ".");
    return car;
  }
  const origin = (row) =>
    row.estimate_id ? "Export #" + row.estimate_id + " · R" + row.revision : "QuickBooks";
  const summary = (row, gap) =>
    "<span>" +
    esc(row.label) +
    "<small>" +
    (gap ? NO_VEHICLE + " · " : "") +
    origin(row) +
    " · " +
    money(row.estimate) +
    " → " +
    money(row.invoice) +
    "</small></span><strong>" +
    money(row.variance) +
    "</strong>";
  const categories = {
    unknown: "Unclassified", part: "Part", material: "Material", hours: "Labor hours",
    service: "Fixed service", fee: "Fee",
  };
  const labels = (doc, hours) => doc.categories ||
    doc.invoice.lines.map((_, i) => hours.includes(i) ? "hours" : "unknown");
  const table = (doc, kinds = []) =>
    "<div>" +
    doc.lines
      .map(
        (line, i) =>
          '<div class="result"><span>' +
          esc(line.description) +
          "<small>" +
          (kinds[i] ? "Row " + (i + 1) + " · " : "") +
          (line.item && line.item !== line.description ? esc(line.item) + " · " : "") +
          (kinds[i] === "hours" ? esc(hoursText(line.quantity)) : "Qty " +
          esc(line.quantity) + (kinds[i] ? " · " + esc(categories[kinds[i]]) : "")) +
          "</small></span><strong>" +
          money(line.amount) +
          "</strong></div>",
      )
      .join("") +
    "</div>";
  const unsorted = (pair) =>
    pair.unclassified + (pair.unclassified === 1 ? " unclassified row" : " unclassified rows");
  function withErrors(button, fn) {
    button.onclick = async () => {
      button.disabled = true;
      try {
        await fn();
      } catch (error) {
        message(error.message);
      } finally {
        button.disabled = false;
      }
    };
  }
  // The form is hidden, not replaced, so everything typed is still there afterwards.
  function askWithoutVehicle(anyway) {
    const modal = $("modal"),
      scroll = modal.scrollTop,
      form = [...$("status").parentElement.children].filter((el) => !el.hidden);
    message("");
    form[0].insertAdjacentHTML(
      "beforebegin",
      `<div id="noVehicle" class="panel accept"><p role="alert">${NO_VEHICLE_WARNING}</p><div class="modal-actions"><button class="plain" disabled>${anyway}</button><button class="primary" disabled>Go back</button></div></div>`,
    );
    for (const el of form) el.hidden = true;
    const box = $("noVehicle"),
      [go, back] = box.querySelectorAll("button");
    // The second click of a double click must not answer the question.
    setTimeout(() => {
      go.disabled = back.disabled = false;
      back.focus();
    }, 600);
    return new Promise((resolve) => {
      function answer(yes) {
        box.remove();
        for (const el of form) el.hidden = false;
        modal.scrollTop = scroll;
        if (!yes) toVehicle();
        resolve(yes);
      }
      go.onclick = () => answer(true);
      back.onclick = () => answer(false);
      box.onkeydown = (e) => {
        if (e.key !== "Escape") return;
        e.preventDefault(); // or the whole review closes
        answer(false);
      };
    });
  }
  async function approvals(admin, before = "") {
    show(
      "Review invoice pairs",
      '<button class="text" id="historyBack">← Approved jobs</button><p>Only approved pairs can guide other estimates. Review each estimate and its final invoice together.</p>' + GAPS + '<div id="queuePairs"></div>',
    );
    withErrors($("historyBack"), () => list(admin));
    const box = $("queuePairs");
    const [rows, gaps] = await Promise.all([
      api("approvals" + (before ? "?before=" + before : "")),
      api("without-vehicle"),
    ]);
    if (!box.isConnected) return;
    showGaps(gaps);
    box.innerHTML =
      rows
        .map(
          (r) =>
            `<button class="result"><span>Pair #${r.id} · ${esc(r.label)}<small>${vehicle(r)} · ${origin(r)} · ${esc(r.estimate)} → ${esc(r.invoice)}${r.unclassified && r.status !== "rejected" ? "<br>To check: " + unsorted(r) : ""}</small></span><strong>${esc(r.status)}</strong></button>`,
        )
        .join("") || "<p>No more pairs.</p>";
    [...box.children].forEach((button, i) => {
      if (!rows[i]) return;
      withErrors(button, () => openPair(admin, rows[i].id, button, before));
    });
    if (rows.length === 25) {
      const more = document.createElement("button");
      more.textContent = "Older pairs";
      box.append(more);
      withErrors(more, () => approvals(admin, rows.at(-1).id));
    }
  }
  async function openPair(admin, id, button, before = "") {
    const path = "approvals/" + id;
    const { pair, review, hours } = await api(path);
    if (!button.isConnected || !$("modal").open) return;
    show(
      "Review for reuse",
      `<button id="backQueue" class="text">← Invoice pairs</button>
    <h3>${esc(pair.label)}</h3><p>${vehicle(pair)} · ${origin(pair)} · ${esc(pair.status)}</p>
    <h3>Estimate ${esc(pair.estimate)} · ${money(review.estimate.total)}</h3>${table(review.estimate)}
    <h3>Invoice ${esc(pair.invoice)} · ${money(review.invoice.total)}</h3>${table(review.invoice, labels(review, hours))}
    <p>${esc(review.note || "")}</p>
    ${pair.unclassified ? `<p class="hint">This invoice has ${unsorted(pair)}. ${pair.status === "approved" ?
      "The job still works as before. " + (admin ? "To use its labor hours, withdraw approval, choose a type for every row and approve again." :
      "To use its labor hours, ask the administrator to choose a type for every row. Don't withdraw approval first.") :
      "Choose a type for every row before you approve." + (admin ? "" : " Only the administrator can change rows.")}</p>` : ""}
    ${admin ? `<h3>Vehicle</h3><p>Enter it here, so a quote can tell if this job was on the same one. The label is not read.</p>
      <div id="pairCar" class="car">${carBoxes(pair.car, esc)}</div><button id="saveCar">Save vehicle</button>
      <p>Pair #${pair.id} · version ${pair.version}</p>
      ${pair.status === "approved" ? "<p>Withdraw approval first to revise this pair.</p>" :
      '<button id="editPair">Correct lines or classifications</button><button id="readPair">Reprocess stored PDFs</button>'}
      ${review.edition ? '<button id="previousPair">Earlier reviews</button><div id="olderReviews"></div>' : ""}` : missingVehicle(pair.car) ? `<p>${ADMIN_ONLY}</p>` : ""}
    ${pair.status !== "approved" ? '<label class="choice"><input type="checkbox" id="acceptedPair">The customer accepted this estimate revision and I approve this final invoice for future jobs.</label><button class="primary" id="approvePair">Approve pair</button>' : ""}
    ${pair.status !== "rejected" ? '<button class="plain" id="rejectPair">' + (pair.status === "approved" ? "Withdraw approval" : "Reject pair") + "</button>" : ""}`,
    );
    withErrors($("backQueue"), () => approvals(admin, before));
    const stored = "pairs/" + pair.id;
    if ($("previousPair")) {
      let cursor = "";
      const older = $("previousPair");
      withErrors(older, async () => {
        const [past] = await api(stored + "/previous" + cursor);
        if (!older.isConnected || !$("modal").open) return;
        if (!past) { older.textContent = "No earlier reviews"; return; }
        cursor = "?before=" + past.cursor;
        const old = past.review;
        $("olderReviews").innerHTML = `<h3>Archived version ${past.version} · ${esc(old.label)}</h3>
          <p>${esc(past.created)} · ${esc(old.note)}</p>
          <p>Estimate ${esc(old.estimate.ref)} · ${money(old.estimate.total)}</p>${table(old.estimate)}
          <p>Invoice ${esc(old.invoice.ref)} · ${money(old.invoice.total)}</p>${table(old.invoice, labels(old, past.hours))}`;
      });
    }
    async function revise(fresh) {
      const back = $("backQueue");
      const proposed = fresh ? await api(stored + "/extract?version=" + pair.version) : review;
      if (!back.isConnected || !$("modal").open) return;
      openReview({original: !pair.estimate_id}, proposed, () => approvals(admin, before),
        {pair: {...pair, car: readCar("pairCar")}, review, kinds: labels(review, hours), fresh});
    }
    if ($("editPair")) withErrors($("editPair"), () => revise(false));
    if ($("readPair")) withErrors($("readPair"), () => revise(true));
    const shownCar = $("pairCar") && carText(readCar("pairCar"));
    const saveCar = () => api(stored + "/car", readCar("pairCar"), "PUT");
    if ($("saveCar")) withErrors($("saveCar"), async () => {
      const back = $("backQueue");
      await saveCar();
      if (back.isConnected && $("modal").open) await approvals(admin, before);
    });
    let anyway = false;
    async function decide(action) {
      if (action === "approve_pair" && !$("acceptedPair").checked)
        throw Error("Confirm both documents first.");
      const back = $("backQueue");
      if (action === "approve_pair" && missingVehicle(admin ? readCar("pairCar") : pair.car))
        if (!(anyway ||= await askWithoutVehicle("Approve anyway"))) return;
      // Typed but not saved yet. Approving leaves this page.
      if (admin && action === "approve_pair" && carText(readCar("pairCar")) !== shownCar) await saveCar();
      await api(path, { action, version: pair.version }, "PUT");
      if (back.isConnected && $("modal").open) await approvals(admin, before);
    }
    if ($("approvePair")) withErrors($("approvePair"), () => decide("approve_pair"));
    if ($("rejectPair")) withErrors($("rejectPair"), () => decide("reject"));
  }
  async function list(admin, query = "") {
    show(
      "Job history",
      "<p>Compare billed totals with quotes. A positive difference means more was invoiced.</p>" +
        (admin ? '<button class="primary" data-act="pair">Import a QuickBooks pair</button>' : "") +
        '<button class="plain" id="reviewQueue">Review invoice pairs</button>' +
        GAPS +
        field("lookup", "Find approved jobs", query, "Vehicle, job or part") +
        '<div id="pairs"></div>',
    );
    withErrors($("reviewQueue"), () => approvals(admin));
    const input = $("lookup"),
      box = $("pairs");
    let seq = 0,
      delay;
    const listed = api("without-vehicle");
    async function search() {
      const request = ++seq;
      const [rows, gaps] = await Promise.all([api("comparisons", { query: input.value }), listed]);
      if (request !== seq || !box.isConnected) return;
      showGaps(gaps);
      box.innerHTML =
        rows
          .map((r) => '<button class="result">' + summary(r, gaps.includes(r.id)) + "</button>")
          .join("") ||
        '<p class="blank">No matching approved jobs.</p>';
      [...box.children].forEach((button, i) => {
        if (!rows[i]) return;
        withErrors(button, async () => {
          const item = await api("comparisons/" + rows[i].id);
          const hoursPath = "comparisons/" + rows[i].id + "/hours";
          const units = admin && !item.categories ? await api(hoursPath) : null;
          if (!button.isConnected || !$("modal").open) return;
          const gap = gaps.includes(rows[i].id);
          show(
            "Quoted vs. billed",
            '<button class="text" id="backPairs">← Job history</button><h3>' +
              esc(item.label) +
              '</h3><p class="hint">' +
              origin(rows[i]) +
              " · Difference " +
              money(item.variance) +
              "</p>" +
              (gap ? "<p>" + NO_VEHICLE_WARNING + (admin ? "" : " " + ADMIN_ONLY) + "</p>" : "") +
              (gap && admin ? '<button class="plain" id="addVehicle">Add the vehicle</button>' : "") +
              ["estimate", "invoice"]
                .map(
                  (k) =>
                    "<h3>" +
                    (k === "invoice" ? "Invoice " : "Estimate ") +
                    esc(item[k].ref) +
                    " · " +
                    money(item[k].total) +
                    "</h3>" +
                    table(item[k], k === "invoice" ? item.categories : []),
                )
                .join("") +
              (item.note ? "<p>Review note · " + esc(item.note) + "</p>" : "") +
              (admin && item.categories ? "<p>To change classifications, withdraw approval in Review invoice pairs.</p>" : "") +
              (units
                ? `<details><summary>Confirm invoice labor hours</summary><p>Mark only quantities billed in hours. Parts and fixed fees must stay unchecked.</p>
              ${item.invoice.lines.map((line, j) => `<label class="choice"><input type="checkbox" data-hour="${j}" ${units.rows.includes(j) ? "checked" : ""}>${esc(line.description)} · ${esc(line.quantity)} h</label>`).join("")}
              <button id="saveHours">Save confirmed units</button></details>`
                : ""),
          );
          const add = $("addVehicle");
          if (add) withErrors(add, () => openPair(admin, rows[i].id, add).then(toVehicle));
          if (units)
            withErrors($("saveHours"), async () => {
              const marked = Array.from(document.querySelectorAll("[data-hour]:checked"), (el) =>
                Number(el.dataset.hour),
              );
              await api(hoursPath, { rows: marked }, "PUT");
              message("Hour units saved.");
            });
          withErrors($("backPairs"), () => list(admin, input.value));
        });
      });
    }
    input.oninput = () => {
      clearTimeout(delay);
      delay = setTimeout(() => search().catch((err) => message(err.message)), 200);
    };
    await search();
  }
  function references(rows, lines) {
    function quantities(row) {
      return row.increases
        .map((change) => {
          const matches = lines.filter((l) => draftNames(l).includes(change.description));
          const current =
            matches.map((l) => quantityOf(l) || "pending").join(" + ") || "no matching line";
          return (
            '<p class="hint">Check quantity · ' +
            esc(change.description) +
            "<br>Quoted " +
            esc(change.quoted) +
            " → billed " +
            esc(change.billed) +
            " · Draft " +
            esc(current) +
            "</p>"
          );
        })
        .join("");
    }
    return rows?.length
      ? "<h3>Similar jobs · private</h3><p>Matched locally by wording. Check fitment independently. These amounts do not set prices.</p>" +
          rows
            .map(
              (row) =>
                '<div class="result">' +
                summary(row) +
                "</div>" +
                (row.matched_terms?.length
                  ? "<small>Related terms · " + esc(row.matched_terms.join(", ")) + "</small>"
                  : "") +
                quantities(row),
            )
            .join("")
      : "";
  }
  async function read(file) {
    if (!file || file.size > 5000000)
      throw Error("Select a text PDF up to 5 MB for each document.");
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.onerror = () => reject(Error("Could not read PDF."));
      reader.readAsDataURL(file);
    });
  }
  function batch() {
    show(
      "Import multiple pairs",
      "<p>Select up to 50 text PDFs in one batch. Pair each quote with its final invoice below. Only individually confirmed pairs are saved. Closing discards the remaining queue.</p>" +
        '<input type="file" id="batchFiles" accept=".pdf" multiple><div id="queue"></div>',
    );
    const input = $("batchFiles");
    input.onchange = () => {
      const files = [...input.files];
      if (files.length < 2 || files.length > 50) {
        input.value = "";
        return message("Select between 2 and 50 documents.");
      }
      const pending = new Map(files.map((file, i) => [String(i), file]));
      let saved = 0;
      function queue() {
        const options =
          '<option value="">Choose file</option>' +
          [...pending]
            .map(
              ([i, file]) =>
                '<option value="' +
                i +
                '">' +
                (Number(i) + 1) +
                " · " +
                esc(file.name) +
                "</option>",
            )
            .join("");
        show(
          "Import multiple pairs",
          "<p>" +
            saved +
            " saved · " +
            pending.size +
            " files remaining. Closing discards unconfirmed files.</p>" +
            (pending.size < 2
              ? "<p>No more complete pairs.</p>"
              : '<label>Estimate<select id="batchEstimate">' +
                options +
                '</select></label><label>Invoice<select id="batchInvoice">' +
                options +
                '</select></label><button class="primary" id="batchReview">Review pair</button>'),
        );
        const button = $("batchReview");
        if (!button) return;
        const quote = $("batchEstimate"),
          invoice = $("batchInvoice");
        withErrors(button, async () => {
          const a = quote.value,
            b = invoice.value;
          if (!a || !b || a === b) throw Error("Select two different files.");
          const pair = {
            original: await read(pending.get(a)),
            invoice: await read(pending.get(b)),
          };
          const parsed = await api("pairs", pair);
          if (!button.isConnected || !$("modal").open || a !== quote.value || b !== invoice.value)
            return;
          openReview(pair, parsed, (confirmed) => {
            if (confirmed) {
              pending.delete(a);
              pending.delete(b);
              saved++;
            }
            queue();
          });
        });
      }
      queue();
    };
  }
  function start(link) {
    show(
      "Record actuals",
      "<p>Pair one estimate with the final invoice for the same work. Text PDFs only, up to 20 pages and 5 MB each. Extraction runs locally.</p>" +
        (link
          ? '<p class="hint">Using ' + origin(link) + "</p>"
          : '<label>Estimate PDF<input type="file" id="quotedFile" accept=".pdf"></label>') +
        '<label>Invoice PDF<input type="file" id="actualFile" accept=".pdf"></label><button id="previewPair" class="primary">Review documents</button>',
    );
    const preview = $("previewPair");
    withErrors(preview, async () => {
      const inv = $("actualFile").files[0],
        est = $("quotedFile")?.files[0];
      const pair = { ...link, invoice: await read(inv) };
      if (!link) pair.original = await read(est);
      const parsed = await api("pairs", pair);
      if (
        !preview.isConnected ||
        !$("modal").open ||
        inv !== $("actualFile").files[0] ||
        est !== $("quotedFile")?.files[0]
      )
        return;
      openReview(pair, parsed);
    });
  }
  function entry(line = {}, kind) {
    const col = (name, val, max) =>
      '<input aria-label="' +
      name +
      '" placeholder="' +
      name +
      '" maxlength="' +
      max +
      '" value="' +
      esc(val) +
      '">';
    return (
      '<div class="past-line">' +
      col("Item", line.item, 160) +
      `<textarea aria-label="Description" placeholder="Description" maxlength="500" rows="${Math.min(6, Math.ceil((line.description || "").length / 26) || 1)}">${esc(line.description)}</textarea>` +
      col("Qty", line.quantity, 16) +
      col("Amount", line.amount, 14) +
      '<button class="icon" aria-label="Remove row" type="button">×</button>' +
      (kind ? `<select aria-label="Invoice classification">
        ${Object.entries(categories).map(([value, label]) =>
          `<option value="${value}" ${kind === value ? "selected" : ""}>${value === "hours" ? esc(hoursText(line.quantity)) : label}</option>`).join("")}</select>` : "") +
      "</div>"
    );
  }
  const cents = (value) =>
    /^\d{1,10}(\.\d{1,2})?$/.test(value)
      ? BigInt(value.split(".")[0] + (value.split(".")[1] || "").padEnd(2, "0"))
      : null;
  function collect(kind) {
    const lines = Array.from($(kind + "Rows").children, (el) => {
      const [item, description, quantity, amount] = [...el.querySelectorAll("input, textarea")].map((input) =>
        input.value.trim().replace(/\s+/g, " "),
      );
      // A quote may hold a zero-quantity placeholder for work not priced yet.
      if (!description || !quantity || !(Number(quantity) >= 0) || cents(amount) === null)
        throw Error("Check the " + kind + " rows. Fill in any blank description, quantity or amount.");
      return { item, description, quantity, amount };
    });
    const ref = $(kind + "Ref").value.trim(),
      subtotal = $(kind + "Sub").value.trim(),
      total = $(kind + "Total").value.trim();
    if (!ref || !lines.length || cents(total) === null)
      throw Error("Check the " + kind + " number, rows and total.");
    if (lines.reduce((sum, l) => sum + cents(l.amount), 0n) !== cents(subtotal))
      throw Error("The " + kind + " rows must add up to the printed subtotal.");
    return { ref, subtotal, total, lines };
  }
  function openReview(pair, parsed, next, prior) {
    const locked = (k) => k === "estimate" && !pair.original;
    const kinds = prior && !prior.fresh ? prior.kinds : parsed.categories;
    show(
      "Check extracted work",
      "<p>Compare every line and both totals with the originals. Correct any missing or wrapped text. Use invoice total before payments.</p>" +
        (prior ? `<details open><summary>Previous review · ${esc(prior.review.label)}</summary>
          Estimate ${esc(prior.review.estimate.ref)} · ${money(prior.review.estimate.total)}
          ${table(prior.review.estimate)}
          Invoice ${esc(prior.review.invoice.ref)} · ${money(prior.review.invoice.total)}
          ${table(prior.review.invoice, prior.kinds)}<p>${esc(prior.review.note)}</p></details>
          <p>Saving archives the previous review and requires approval again. ${prior.fresh ?
            "The rows were read and sorted again. Check prior corrections." : ""}</p>` : "") +
        "<p>Each invoice row is sorted by its wording. Correct what is wrong. Choose labor only when the quantity is hours. A pair with an unclassified row can't be approved.</p>" +
        field("jobLabel", "Vehicle and work performed", prior?.review.label || "", "Searchable job label") +
        '<div id="jobCar" class="car">' + carBoxes(prior?.pair.car, esc) + "</div>" +
        "<p>These boxes tell which past jobs were on the same vehicle. Leave out what you don't know." +
        (pair.estimate_id ? " If all are empty, the vehicle of the quote is used." : "") + "</p>" +
        ["estimate", "invoice"]
          .map((k) => {
            const doc = parsed[k];
            return (
              "<h3>" +
              (k === "estimate" ? "Estimate" : "Invoice") +
              "</h3>" +
              (doc.check || []).map((note) => '<p class="hint">Check · ' + esc(note) + "</p>").join("") +
              (locked(k)
                ? "<p>" +
                  esc(doc.ref) +
                  " · " +
                  money(doc.total) +
                  " · Frozen revision</p>" +
                  table(doc)
                : field(k + "Ref", "Document number", doc.ref) +
                  '<div><div class="past-line"><small>Item or part number</small><small>Description</small><small>Qty</small><small>Amount</small></div><div id="' +
                  k +
                  'Rows">' +
                  doc.lines.map((line, i) => entry(line, k === "invoice" ? kinds[i] : null)).join("") +
                  '</div></div><button class="text" id="' +
                  k +
                  'Add">+ Add missing line</button><div class="pair">' +
                  field(k + "Sub", "Printed subtotal", doc.subtotal) +
                  field(k + "Total", "Printed total", doc.total) +
                  "</div>")
            );
          })
          .join("") +
        '<label>Review note · required for corrections<textarea id="correction" maxlength="1200"></textarea></label><label class="choice"><input type="checkbox" id="verified">I checked the documents, lines and totals for this job.</label><button class="primary" id="commitPair">Confirm and save</button>',
    );
    for (const k of ["estimate", "invoice"]) {
      if (locked(k)) continue;
      const rows = $(k + "Rows");
      $(k + "Add").onclick = () => {
        rows.insertAdjacentHTML("beforeend", entry({}, k === "invoice" ? "unknown" : null));
        $("verified").checked = false;
      };
      rows.onclick = (e) => {
        if (e.target.closest("button")) {
          e.target.closest(".past-line").remove();
          $("verified").checked = false;
        }
      };
    }
    const save = $("commitPair");
    let anyway = false;
    for (const el of $("modal").querySelectorAll("input:not(#verified), select, textarea"))
      el.addEventListener("input", () => { if (save.isConnected) $("verified").checked = false; });
    $("invoiceRows").oninput = (e) => {
      $("verified").checked = false;
      const quantity = e.target.closest('[aria-label="Qty"]');
      if (quantity)
        quantity.closest(".past-line").querySelector('[value="hours"]').textContent = hoursText(quantity.value.trim());
    };
    $("estimateRows")?.addEventListener("input", () => { $("verified").checked = false; });
    if (next) {
      save.insertAdjacentHTML(
        "afterend",
        '<button class="plain" id="skipPair">Back to queue</button>',
      );
      withErrors($("skipPair"), async () => {
        if (!save.disabled) return next(false);
      });
    }
    withErrors(save, async () => {
      const label = $("jobLabel").value.trim();
      if (!label || !$("verified").checked)
        throw Error("Enter a job label and confirm the review.");
      const confirmation = {
        label,
        verified: true,
        estimate: locked("estimate") ? parsed.estimate : collect("estimate"),
        invoice: collect("invoice"),
        note: $("correction").value.trim(),
      };
      const car = readCar("jobCar");
      const types = Array.from($("invoiceRows").querySelectorAll("select"), (el) => el.value);
      if (prior && !confirmation.note) throw Error("Enter a review note explaining the change.");
      // Empty boxes take the vehicle of our own quote.
      if (missingVehicle(!prior && !carText(car) ? parsed.car : car))
        if (!(anyway ||= await askWithoutVehicle("Save anyway"))) return;
      const saved = prior
        ? await api("pairs/" + prior.pair.id, {version: prior.pair.version, confirmation, categories: types, car}, "PUT")
        : await api("pairs", { ...pair, confirmation, categories: types, car });
      if (!save.isConnected || !$("modal").open) return;
      if (next) await next(true);
      else await list(true);
      message("Pending approval · Difference " + money(saved.variance));
    });
  }
  return { batch, start, list, references, read };
}
