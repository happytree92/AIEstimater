import { assistantTools } from "./assistant.js";
import { assemblyTools } from "./assembly.js";
import { library } from "./references.js";
import { draftKeys, jobHistory, lineKey } from "./history.js";
import { icon } from "./icons.js";
import { pastInvoices } from "./quickbooks.js";
import { customerRemoval } from "./removal.js";
import { chosenRows, pageQuestion, rowNotes, writeChanges } from "./repair.js";
import { looksTools } from "./looks.js";
import { cardFee, feeSetting, feeTyped, laborTaxed, percentage, startingMarkup } from "./pricing.js";
import {
  acceptNote,
  copyOf,
  counts,
  dropSetPrice,
  dropSuggested,
  linesApart,
  onlyTouched,
  quantityOf,
  suggestedNote,
  takeBack,
  waits,
} from "./suggested.js";
import { carBoxes, carText, typedCar, yearProblem } from "./vehicle.js";
const $ = (id) => document.getElementById(id);
const esc = (value) =>
  String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const money = (value) =>
  value == null ? "—" : "$" + String(value).replace(/\B(?=(\d{3})+\.)/g, ",");
const num = (id) => "#" + String(id).padStart(4, "0");
const types = {
  part: "Part",
  labour: "Labor",
  material: "Material",
  service: "Service",
  fee: "Fee",
  customer_supplied: "Customer supplied",
};
let user,
  current,
  recent = [],
  timer,
  toastTimer,
  calculation,
  requestSeq = 0;
const modal = $("modal"),
  body = $("body");
function message(text) {
  const target = modal.open ? $("status") : $("toast");
  target.textContent = text;
  target.hidden = false;
  if (!modal.open) {
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (target.hidden = true), 5500);
  }
}
function show(title, html) {
  $("toast").hidden = true;
  $("modalTitle").textContent = title;
  body.innerHTML = html + '<p id="status" role="alert"></p>';
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
}
async function api(path, data, method = data === undefined ? "GET" : "POST") {
  const res = await fetch("api/" + path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
    cache: "no-store",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    if (res.status === 401 && path !== "login") {
      hideAI();
      modal.close();
      $("app").hidden = true;
      $("login").hidden = false;
    }
    const text = typeof err.detail === "string" ? err.detail : "Request failed. Please retry.";
    throw Object.assign(new Error(text), { status: res.status });
  }
  return res.headers.get("content-type")?.includes("pdf") ? res.blob() : res.json();
}
function refreshUser() {
  $("role").textContent = user.admin ? "Administrator" : "Owner";
  $("avatar").textContent = user.admin ? "A" : "O";
  $("admin").hidden = false;
}
async function start() {
  user = await api("start");
  refreshUser();
  $("login").hidden = true;
  $("app").hidden = false;
  await refreshList();
  if (!current) openDraft();
  else if (current.dirty) changed();
}
$("signIn").onsubmit = async (e) => {
  e.preventDefault();
  $("loginError").textContent = "";
  try {
    await api("login", { password: $("password").value });
    $("password").value = "";
    await start();
  } catch (err) {
    $("loginError").textContent = err.message;
  }
};
function blank() {
  return {
    customer: "",
    address: "",
    vehicle: "",
    notes: "",
    brief: "",
    tax_percent: user.settings.tax_percent ?? "",
    hourly_rate: user.settings.hourly_rate,
    lines: [],
  };
}
function headings() {
  $("heading").textContent = $("crumb").textContent = current.id
    ? "Estimate " +
      num(current.id) +
      (current.document?.version ? " · " + current.document.version : "") +
      (current.parent ? " · from " + num(current.parent.id) + " R" + current.parent.revision : "")
    : "New estimate";
}
function hideAI() {
  $("copilot").hidden = true;
  $("copilot").replaceChildren();
  $("app").classList.remove("working");
}
function openDraft(saved = {}) {
  hideAI();
  clearTimeout(timer);
  ++requestSeq;
  modal.close();
  current = {
    id: 0,
    generation: 0,
    revision: 0,
    document: blank(),
    decisions: {},
    edits: 0,
    dirty: false,
    ...saved,
  };
  document
    .querySelectorAll("[data-field]")
    .forEach((el) => (el.value = current.document[el.dataset.field] ?? ""));
  $("car").innerHTML = carBoxes(current.document.car, esc);
  $("more").hidden = !(current.document.address || current.document.notes);
  drawCard();
  $("saved").textContent = current.id ? "Saved" : "";
  headings();
  draw();
  recalculate();
}
function drawCard() {
  const chosen = current.document.card_fee,
    fee = chosen || user.settings.card_fee;
  $("byCard").checked = !!chosen;
  $("byCard").disabled = !fee;
  $("byCardNote").textContent = fee
    ? "Adds " + fee.percent + "% of the " + (fee.base === "total" ? "total with tax" : "subtotal")
    : "Set the card fee in Administration first";
}
$("byCard").onchange = async (event) => {
  const state = current,
    chosen = event.target.checked;
  try {
    // The fee may have changed since this page was opened.
    if (chosen) user.settings = (await api("start")).settings;
  } catch (error) {
    message(error.message);
    if (current === state) drawCard();
    return;
  }
  if (current !== state) return;
  state.document.card_fee = cardFee(user.settings, chosen);
  drawCard();
  changed();
};
async function refreshList() {
  recent = await api("estimates");
  $("recent").innerHTML =
    recent
      .slice(0, 6)
      .map(
        (e) =>
          '<button data-act="open" data-id="' +
          e.id +
          '">' +
          num(e.id) +
          " · " +
          esc(e.customer || "Draft") +
          "<small>" +
          esc([e.vehicle || "No vehicle", e.version].filter(Boolean).join(" · ")) +
          "</small></button>",
      )
      .join("") || "<p>No saved estimates</p>";
}
async function persist() {
  const state = current;
  while (state.saving) await state.saving;
  if (!state.dirty) return;
  const edits = state.edits;
  const doc = structuredClone(state.document);
  $("saved").textContent = "Saving…";
  state.saving = (async () => {
    try {
      const result = state.id
        ? await api(
            "estimates/" + state.id,
            { generation: state.generation, document: doc, decisions: state.decisions },
            "PUT",
          )
        : await api("estimates", doc);
      state.id = result.id;
      state.generation = result.generation;
      state.dirty = edits !== state.edits;
      // Not while the vehicle is half typed: it may turn out to be the same one. And not behind
      // an open window, which still shows the old values.
      const typing = document.activeElement?.closest("#car, [data-field=vehicle]");
      state.behind = state.dirty ? null : result.document.lines;
      if (!typing && !modal.open) settle(state);
      // Another vehicle takes back the yes to a quote from the chat. The server decides.
      const waited = waits(state.document);
      state.document.needs_acceptance = !!result.document.needs_acceptance;
      if (state === current) {
        if (waits(state.document) !== waited) recalculate();
        headings();
        $("saved").textContent = state.dirty ? "Unsaved" : "Saved";
        refreshList().catch((err) => message(err.message));
      }
    } catch (err) {
      $("saved").textContent = "Unsaved";
      throw err;
    } finally {
      state.saving = null;
    }
  })();
  return state.saving;
}
const TAKEN_OFF = "Part numbers from your list were taken off. It was made for another vehicle.";
// The page takes over what the server took off a list for another vehicle.
function settle(state) {
  const lines = state.dirty ? null : state.behind;
  state.behind = null;
  if (!lines || !takeBack(state.document.lines, lines)) return false;
  if (state === current) {
    draw();
    recalculate();
  }
  message(TAKEN_OFF);
  return true;
}
modal.addEventListener("close", () => {
  if (current?.behind) settle(current);
});
async function flush() {
  clearTimeout(timer);
  while (current.dirty || current.saving) await persist();
}
function context(line) {
  return {
    vehicle: current.document.vehicle.trim(),
    kind: line.kind,
    code: line.code.trim(),
    description: line.description.trim(),
    reference: (line.reference || "").trim(),
    expected_code: (line.expected_code || "").trim(),
    concern: (line.concern || "").trim(),
  };
}
function conflict(fields) {
  return (
    fields.concern ||
    (fields.expected_code && fields.expected_code.toUpperCase() !== fields.code.toUpperCase())
  );
}
function changed() {
  for (const line of current.document.lines) {
    if (line.decision && Object.entries(context(line)).some(([k, v]) => line.decision[k] !== v))
      line.decision = null;
  }
  current.invalidate?.();
  current.edits++;
  current.dirty = true;
  $("saved").textContent = "Unsaved";
  clearTimeout(timer);
  timer = setTimeout(() => persist().catch((err) => message(err.message)), 850);
  recalculate();
}
function recalculate() {
  clearTimeout(calculation);
  const seq = ++requestSeq;
  renderTotals(null);
  calculation = setTimeout(async () => {
    try {
      const pricing = await api("progress", current.document);
      if (seq === requestSeq) renderTotals(pricing);
    } catch (err) {
      if (seq === requestSeq) renderTotals(null, err.message);
    }
  }, 180);
}
const problems = {
  confirm_hours: "Confirm labor hours",
  enter_hourly_rate: "Set the hourly rate",
  enter_price: "Enter a selling price",
  enter_markup: "Set markup or selling price",
};
function renderTotals(pricing, error) {
  const d = current.document,
    total = pricing?.totals;
  $("grand").textContent = money(total?.total);
  $("sub").textContent = money(total?.subtotal);
  $("tax").textContent = money(total?.tax);
  $("feeRow").hidden = !d.card_fee;
  $("fee").textContent = money(total?.card_fee);
  if (d.card_fee) $("feelabel").textContent = "Card fee (" + d.card_fee.percent + "%)";
  $("taxlabel").textContent = "Sales tax (" + (d.tax_percent || "—") + "%)";
  $("rests").hidden = !total?.suggested;
  const room = total?.budget_left;
  $("budget").hidden = room == null;
  if (room != null)
    $("budget").textContent = "Budget " + money(d.budget) + " · " + money(room.replace("-", "")) +
      (room.startsWith("-") ? " over it" : " left");
  const sections = (total && pricing.sections) || [];
  $("sections").hidden = !sections.length;
  $("sections").innerHTML = sections
    .map((one) => "<div><span>" + esc(one.name) + "</span><b>" + money(one.subtotal) + "</b></div>")
    .join("");
  const apart = linesApart(d.lines, pricing?.lines);
  $("apart").hidden = !apart.length;
  $("apartLines").innerHTML = apart
    .map(
      ({ number, name, amount }) =>
        "<div><span>" +
        esc(number + " · " + (name || "No description")) +
        "</span><b>" +
        (amount == null ? "no price yet" : money(amount)) +
        "</b></div>",
    )
    .join("");
  const waiting = waits(d);
  $("accept").hidden = !waiting;
  const inDoubt = d.lines.flatMap((l, i) => (conflict(context(l)) && !l.decision ? [i + 1] : []));
  $("accept").querySelector("button").disabled = !total || inDoubt.length > 0;
  // While the prices are checked, the note keeps what it says.
  if (pricing || error)
    $("acceptNote").textContent = acceptNote(total, inDoubt);
  const issues = [];
  if (!d.customer.trim()) issues.push("Enter the customer name");
  if (!d.vehicle.trim()) issues.push("Add vehicle details");
  const year = yearProblem(typedCar($("car")));
  if (year) issues.push(year);
  if (!d.lines.length) issues.push("Add at least one line item");
  else if (!d.lines.some(counts))
    issues.push("Every line is only “if needed”. Include one in the total");
  if (d.tax_percent == null) issues.push("Enter the sales tax rate");
  if (pricing?.partial)
    issues.push(
      "Priced lines only · " +
        pricing.count +
        " of " +
        d.lines.filter(counts).length +
        " · " +
        money(pricing.partial) +
        " before tax",
    );
  if (error) issues.push(error);
  if (d.card_fee && feeTyped(d.lines)) issues.push("Card fee added twice? Check the fee lines");
  const seen = new Set(),
    notes = [];
  d.lines.forEach((line, i) => {
    const row = $("lines").children[i],
      p = pricing?.lines[i];
    row.querySelector(".money").textContent = money(p?.amount);
    const label = "Line " + (i + 1) + " · ";
    if (!line.description.trim()) issues.push(label + "Add a description");
    // An "if needed" line without a price isn't on the PDF, so a doubt about it stops nothing.
    if ((counts(line) || p?.amount != null) && conflict(context(line)) && !line.decision)
      issues.push(label + "Check that this part fits, in Details");
    if (!counts(line)) {
      // It stops neither the total nor the PDF.
      if (pricing && p?.amount == null)
        notes.push(label + "If needed, without a price. It is left off the PDF");
    } else if (!quantityOf(line)) issues.push(label + "Enter quantity");
    if (line.code && seen.has(line.code.trim().toLowerCase()))
      issues.push(label + "Check duplicate part number");
    if (line.code) seen.add(line.code.trim().toLowerCase());
    if (p && counts(line)) for (const issue of p.issues) issues.push(label + problems[issue]);
    row.querySelector("[data-key=unit_price]")?.classList.toggle("problem", !!p?.issues.length);
    if (line.markup_percent != null && p?.unit_price)
      row.querySelector("[data-key=unit_price]").placeholder = p.unit_price;
  });
  if (!issues.length && !total) issues.push("Checking prices…");
  if (waiting && total) issues.push("Accept this quote");
  const listed = (texts) =>
    texts.map((t) => "<p><i>" + icon("warn") + "</i>" + esc(t) + "</p>").join("");
  $("issues").innerHTML =
    (issues.length
      ? listed(issues)
      : '<p class="ok"><i>' + icon("check") + "</i>Ready to export</p>") + listed(notes);
}
function add(kind = "part", extra = {}, target = current.document) {
  target.lines.push({
    kind,
    line_id: crypto.randomUUID(),
    quantity: kind === "labour" ? null : "1",
    taxable: kind !== "labour" || laborTaxed(target.lines, user.settings),
    unit_price: null,
    unit_cost: null,
    markup_percent: null,
    hours_confirmed: false,
    description: "",
    code: "",
    unit: kind === "labour" ? "hr" : "",
    ...extra,
  });
}
// A page of repair information. The server reads it each time and keeps nothing of it.
async function repairPage() {
  if (!current.document.car?.year || !current.document.car?.make || !current.document.car?.model)
    return message("Enter the year, make, model and engine first. Another vehicle's page is refused.");
  const state = current;
  show(
    "Hours and parts from a repair page",
    '<p>Choose a PDF of the page for this vehicle, such as one that you printed from your repair information service. Your server reads it. <b>The page goes to no AI and is not kept.</b> What you add becomes part of the quote, like a line that you type.</p>' +
      '<label>Repair page<input id="repairFile" type="file" accept=".pdf"></label><div id="repairRows" aria-live="polite"></div><div class="modal-actions"><button class="primary" id="repairAdd" disabled>Add to the quote</button></div>',
  );
  const file = $("repairFile"),
    box = $("repairRows"),
    button = $("repairAdd");
  let pdf, page;
  const ask = (chosen = []) =>
    api("repair-page", pageQuestion(pdf, state.document, chosen));
  const refresh = () => {
    const chosen = chosenRows(box);
    for (const input of box.querySelectorAll("input")) {
      const row = page.rows[input.value];
      input.disabled = !!row.blocked || row.included_in.some((one) => chosen.includes(one));
      if (input.disabled) input.checked = false;
    }
    button.disabled = !chosenRows(box).length;
  };
  file.onchange = async () => {
    box.replaceChildren();
    button.disabled = true;
    page = null;
    if (!file.files[0]) return;
    try {
      pdf = await jobs.read(file.files[0]);
      const answer = await ask();
      if (!box.isConnected || current !== state) return;
      page = answer;
      box.innerHTML =
        "<p>For <b>" +
        esc(page.vehicle) +
        "</b>. Tick what this job needs.</p>" +
        page.rows
          .map(
            (row, i) =>
              '<label class="choice"><input type="checkbox" value="' +
              i +
              '"><span><b>' +
              esc(row.name) +
              "</b><small>" +
              rowNotes(row, page.rows).map(esc).join(" · ") +
              "</small></span></label>",
          )
          .join("") +
        (page.left_out ? "<p>Left out for another engine or vehicle: " + page.left_out + "</p>" : "") +
        (page.unread
          ? "<p><b>Not read, because the number could mean two things: " +
            page.unread +
            "</b>. Check the page and type those yourself.</p>"
          : "");
      refresh();
    } catch (error) {
      box.textContent = error.message; // where no message of the quote itself replaces it
    }
  };
  box.onchange = refresh;
  button.onclick = async () => {
    button.disabled = true;
    try {
      const { changes } = await ask(chosenRows(box));
      if (current !== state || !box.isConnected) return;
      writeChanges(state.document.lines, changes, add);
      modal.close();
      draw();
      changed();
      message("Added. Parts still need your price.");
    } catch (error) {
      message(error.message);
      refresh();
    }
  };
}
function draw() {
  const d = current.document;
  $("empty").hidden = !!d.lines.length;
  $("count").textContent = d.lines.length;
  $("lines").innerHTML = d.lines
    .map((l, i) => {
      const work = l.kind === "labour",
        free = l.kind === "customer_supplied";
      const attr = (name, key) =>
        ' aria-label="' + name + " " + (i + 1) + '" data-key="' + key + '"';
      const field = (key, label) =>
        "<input " +
        attr(label, key) +
        (l.suggested?.[key] != null ? ' class="suggested"' : "") +
        ' inputmode="decimal" data-label="' +
        label +
        '" placeholder="' +
        esc(l.suggested?.[key] ?? label) +
        '" value="' +
        esc(l[key]) +
        '">';
      return (
        '<div class="row" data-row="' +
        i +
        '"><div><div class="subrow"><select ' +
        attr("Type", "kind") +
        ">" +
        Object.entries(types)
          .map(
            ([k, v]) =>
              '<option value="' +
              k +
              '" ' +
              (l.kind === k ? "selected" : "") +
              ">" +
              v +
              "</option>",
          )
          .join("") +
        '</select><button class="text edit" data-act="line">' +
        icon("pen") +
        "Details</button></div><input " +
        attr("Description", "description") +
        ' value="' +
        esc(l.description) +
        '" placeholder="Description" maxlength="500"></div>' +
        field("quantity", work ? "Hrs" : "Qty") +
        (work || free
          ? '<span class="moneyRate">' + (free ? "$0.00" : money(d.hourly_rate)) + "</span>"
          : field("unit_price", "Rate")) +
        '<input type="checkbox" ' +
        attr("Taxable", "taxable") +
        (l.taxable ? " checked" : "") +
        '><b class="money">—</b><button class="icon remove" title="Remove line" aria-label="Remove line ' +
        (i + 1) +
        '" data-act="remove">' +
        icon("close") +
        "</button>" +
        '<div class="details">' +
        "<small data-suggested>" +
        esc(suggestedNote(l)) +
        "</small>" +
        (l.code ? "<small>" + esc(l.code) + "</small>" : "") +
        (l.unit ? "<small>" + esc(l.unit) + "</small>" : "") +
        (work
          ? '<label class="inline"><input type="checkbox" data-key="hours_confirmed" ' +
            (l.hours_confirmed ? "checked" : "") +
            ">Hours confirmed</label>"
          : "") +
        (free
          ? ""
          : '<label class="inline"><input type="checkbox" data-key="if_needed" ' +
            (l.if_needed ? "checked" : "") +
            ">If needed, not in the total</label>") +
        "<input " +
        attr("Section", "section") +
        ' value="' +
        esc(l.section ?? "") +
        '" placeholder="Section" maxlength="160">' +
        (l.markup_percent != null
          ? "<small data-basis>Cost + " + esc(l.markup_percent) + "% markup" + (l.markup_said?.percent === l.markup_percent ? ", this line only" : "") + "</small>"
          : "") +
        "</div></div>"
      );
    })
    .join("");
}
$("app").addEventListener("input", (e) => {
  const el = e.target,
    field = el.dataset.field,
    key = el.dataset.key;
  if (el.dataset.build) {
    current.decisions[el.dataset.build] = el.value;
  } else if (field) {
    // A saved draft can wait for its tax rate. A new estimate can't be saved without one.
    const optional = field === "hourly_rate" || (field === "tax_percent" && current.id);
    current.document[field] = optional ? el.value || null : el.value;
    if (field === "hourly_rate") draw();
    if (field === "vehicle") {
      // Another vehicle may be typed here. The old fields would compare the wrong past jobs.
      current.document.car = null;
      $("car").innerHTML = carBoxes(null, esc);
    }
  } else if (el.dataset.car) {
    const car = typedCar($("car")),
      doc = current.document,
      written = [carText(doc.car), $("car").dataset.text];
    // A vehicle typed as text stays until the boxes can replace it.
    if (doc.vehicle && !written.includes(doc.vehicle) && !(car.make && car.model)) return;
    if (yearProblem(car)) car.year = ""; // the box says what is wrong with it
    doc.car = car;
    doc.vehicle = $("car").dataset.text = carText(car);
    document.querySelector("[data-field=vehicle]").value = doc.vehicle;
  } else if (key) {
    const row = el.closest("[data-row]"),
      l = current.document.lines[row.dataset.row];
    if (key === "kind") {
      if ([l.kind, el.value].some((k) => ["labour", "customer_supplied"].includes(k))) {
        Object.assign(l, {
          unit_price: null,
          unit_cost: null,
          markup_percent: null,
          quantity: null,
          hours_confirmed: false,
          unit: el.value === "labour" ? "hr" : "",
        });
      }
      if (l.kind !== el.value && [l.kind, el.value].includes("labour")) {
        const others = current.document.lines.filter((line) => line !== l);
        l.taxable = el.value !== "labour" || laborTaxed(others, user.settings);
      }
      l.kind = el.value;
      delete l.source;
      delete l.suggested;
      if (l.kind === "customer_supplied") delete l.if_needed;
      draw();
    } else if (key === "if_needed") {
      l.if_needed = el.checked ? {} : null;
    } else if (key === "hours_confirmed" && el.checked && l.suggested) {
      Object.assign(l, { quantity: l.suggested.quantity, hours_confirmed: true });
      dropSuggested(l, "quantity");
      draw();
    } else {
      l[key] =
        el.type === "checkbox" ? el.checked : ["description", "section"].includes(key) ? el.value : el.value || null;
      if (l.suggested?.[key] != null) {
        dropSuggested(l, key);
        el.classList.remove("suggested");
        el.placeholder = el.dataset.label;
        row.querySelector("[data-suggested]").textContent = suggestedNote(l);
      }
      if (key === "unit_price") {
        delete l.source; // the price no longer comes from where the chat found it
        l.markup_percent = null;
        el.placeholder = "Rate";
        row.querySelector("[data-basis]")?.remove();
      }
      if (key === "quantity" && dropSetPrice(l)) {
        const box = row.querySelector("[data-key=unit_price]");
        box.classList.remove("suggested");
        box.placeholder = box.dataset.label;
        box.value = l.unit_price ?? "";
        row.querySelector("[data-suggested]").textContent = suggestedNote(l);
      }
      if (key === "quantity" && l.kind === "labour") {
        delete l.source;
        l.hours_confirmed = false;
        row.querySelector("[data-key=hours_confirmed]").checked = false;
      }
    }
  } else return;
  changed();
});
// They have left a box of the vehicle, so it counts now.
$("app").addEventListener("change", (e) => {
  const inVehicle = e.target.closest("#car, [data-field=vehicle]");
  if (inVehicle && current.document.lines.some((line) => line.listed)) changed();
});
function field(id, label, value = "", placeholder = "", limit = 160) {
  return (
    "<label>" +
    label +
    '<input id="' +
    id +
    '" value="' +
    esc(value) +
    '" maxlength="' +
    limit +
    '" placeholder="' +
    placeholder +
    '"></label>'
  );
}
function editLine(l) {
  const manual = !["labour", "customer_supplied"].includes(l.kind);
  show(
    "Line details",
    '<div class="pair">' +
      field("code", "Part number", l.code) +
      field("unit", "Unit", l.unit, "ea, ft, hr…", 24) +
      "</div>" +
      (manual
        ? '<p class="hint">Use cost plus markup or set a selling price. Cost stays private.</p><div class="pair">' +
          field("cost", "Unit cost ($)", l.unit_cost) +
          field("markup", "Markup (%)", l.markup_percent) +
          "</div>" +
          field("override", "Selling price ($)", l.unit_price, l.suggested?.unit_price ?? "")
        : "") +
      '<details id="fitment" ' +
      (l.reference || l.expected_code || l.concern ? "open" : "") +
      "><summary>Fitment check · private</summary>" +
      field("refQuery", "Find a private PDF page", l.code, "Part number, title or phrase") +
      '<button id="refSearch" class="text">Search references</button><div id="refHits"></div>' +
      field("reference", "Technical source", l.reference, "Manual, diagram or supplier reference") +
      field("expected", "Part number in reference", l.expected_code) +
      '<label>Unresolved concern<textarea id="concern" maxlength="1200">' +
      esc(l.concern) +
      "</textarea></label>" +
      '<div id="conflict"><p class="hint">Resolve the discrepancy or explain why this part is appropriate. An unresolved check blocks export.</p>' +
      field(
        "reason",
        "Owner override reason",
        l.decision?.reason,
        "Leave blank to keep the check open",
        500,
      ) +
      "</div></details>" +
      '<button class="primary" id="applyLine">Apply changes</button>',
  );
  manuals.bind();
  const inputs = { code: "code", unit: "unit", reference: "reference", expected_code: "expected" };
  Object.assign(inputs, { concern: "concern" });
  if (manual)
    Object.assign(inputs, { unit_cost: "cost", markup_percent: "markup", unit_price: "override" });
  const written = () =>
    Object.fromEntries(Object.entries(inputs).map(([key, id]) => [key, $(id).value.trim()]));
  const opened = written();
  const review = () => ({
    ...context(l),
    code: $("code").value.trim(),
    reference: $("reference").value.trim(),
    expected_code: $("expected").value.trim(),
    concern: $("concern").value.trim(),
  });
  function refreshFitment() {
    $("conflict").hidden = !conflict(review());
    if (!$("conflict").hidden) $("fitment").open = true;
  }
  for (const id of ["code", "reference", "expected", "concern"])
    $(id).oninput = () => {
      $("reason").value = "";
      refreshFitment();
    };
  refreshFitment();
  let isUsual = !!l.usual_markup;
  if (manual) {
    $("override").oninput = () => ($("markup").value = "");
    $("markup").oninput = () => {
      $("override").value = "";
      isUsual = false; // typed for this line, so a correction of the quote's markup leaves it
    };
    $("cost").onchange = () => {
      const [cost, markup, price] = ["cost", "markup", "override"].map((id) => $(id).value.trim());
      const own = current.document.markup_percent; // given in the chat, for this quote only
      const usual = own == null ? user.settings : { markup_percent: own };
      const start = startingMarkup(l, usual, { cost, markup, price });
      if (start !== markup) isUsual = true;
      $("markup").value = start;
    };
  }
  $("applyLine").onclick = async () => {
    const state = current;
    let note = "";
    if (l.listed && !l.listed.cleared) {
      // The vehicle may just have been corrected. Then the old number and price don't count.
      $("applyLine").disabled = true;
      try {
        await flush();
      } catch (err) {
        note = err.message; // what they typed still counts, and the next save settles the rest
      }
      $("applyLine").disabled = false;
      if (state !== current || !state.document.lines.includes(l)) return;
      if (settle(state)) note = TAKEN_OFF;
    }
    const now = written(),
      after = onlyTouched(opened, now, l),
      touched = (key) => now[key] !== opened[key];
    if (manual) {
      const { unit_cost: cost, markup_percent: mark, unit_price: price } = after;
      if (mark && !cost) return message("Enter the unit cost to apply markup.");
      if (
        [cost, price].some((n) => n && !/^\d{1,10}(\.\d{1,2})?$/.test(n)) ||
        (mark && !/^\d{1,4}(\.\d{1,4})?$/.test(mark))
      )
        return message("Check your amounts and markup.");
      // A cost beside a price doesn't make that price the owner's own.
      if (touched("unit_price") || touched("markup_percent") || (touched("unit_cost") && !price))
        delete l.source;
      if (cost || price) dropSuggested(l, "unit_price");
      Object.assign(l, {
        unit_cost: cost || null,
        markup_percent: mark || null,
        usual_markup: !!mark && isUsual,
        unit_price: price || null,
      });
    }
    const reason = $("reason").value.trim();
    for (const key of ["code", "unit", "reference", "expected_code", "concern"])
      l[key] = after[key];
    const fields = context(l);
    l.decision = conflict(fields) && reason ? { ...fields, reason } : null;
    draw();
    changed();
    modal.close();
    if (note) message(note);
  };
}
function searchList() {
  show(
    "Estimates",
    '<input type="search" id="filter" aria-label="Search estimates" placeholder="Search customer, vehicle or number"><div id="results"></div>',
  );
  const search = () => {
    const q = $("filter").value.toLowerCase();
    $("results").innerHTML =
      recent
        .filter((e) => [num(e.id), e.vehicle, e.customer, e.version].join(" ").toLowerCase().includes(q))
        .map(
          (e) =>
            '<button class="result" data-act="open" data-id="' +
            e.id +
            '"><span>' +
            num(e.id) +
            " · " +
            esc(e.customer || "Untitled") +
            "<small>" +
            esc([e.vehicle, e.version].filter(Boolean).join(" · ")) +
            "</small></span><span>" +
            new Date(e.modified).toLocaleDateString() +
            "<small>" +
            (e.revision ? "Revision " + e.revision : "Draft") +
            "</small></span></button>",
        )
        .join("") || '<p class="blank">No estimates found.</p>';
  };
  $("filter").oninput = search;
  search();
  $("filter").focus();
}
const assemble = assemblyTools({
  api,
  show,
  esc,
  money,
  message,
  types,
  add,
  missing,
  prompts,
  saveHistory,
  finish() {
    modal.close();
    draw();
    changed();
  },
});
const openRemoval = customerRemoval({ api, show, message });
const openPastInvoices = pastInvoices({ api, show, money });
const jobs = jobHistory({ api, show, field, esc, money, message });
const manuals = library({ api, show, esc, field, message, read: jobs.read });
const looks = looksTools({ $, esc, message });
async function settings() {
  if (!user.admin) {
    show(
      "Administrator sign-in",
      '<label>Admin password<input type="password" autocomplete="current-password" id="pass"></label><button class="primary" data-act="elevate">Sign in</button>',
    );
    return;
  }
  const info = await api("assistant");
  const p = user.settings;
  show(
    "Administration",
    "<h3>Shop details</h3>" +
      field("business", "Business name on PDF", p.business) +
      '<label>Contact details on PDF<textarea id="contact" maxlength="1200">' +
      esc(p.contact) +
      "</textarea></label>" +
      looks.form(p) +
      "<h3>Rates</h3>" +
      '<div class="pair">' +
      field("hourly", "Default labor rate ($/hr)", p.hourly_rate) +
      field("taxRate", "Default tax (%)", p.tax_percent ?? "", "Asked in the chat") +
      "</div>" +
      '<div class="pair">' +
      field("markupRate", "Markup on special-order parts (%)", p.markup_percent, "Not set") +
      field("cardRate", "Card fee (%)", p.card_fee?.percent, "No card fee") +
      '</div><div class="pair"><label>Charge the card fee on<select id="cardBase">' +
      [
        ["total", "Total including sales tax"],
        ["subtotal", "Subtotal before tax"],
      ]
        .map(
          ([value, text]) =>
            `<option value="${value}" ${p.card_fee?.base === value ? "selected" : ""}>${text}</option>`,
        )
        .join("") +
      '</select></label><label class="choice"><input type="checkbox" id="cardTaxed" ' +
      ((p.card_fee?.taxable ?? true) ? "checked" : "") +
      ">Charge sales tax on the card fee</label></div>" +
      '<label class="choice"><input type="checkbox" id="laborTaxed" ' +
      ((p.tax_labor ?? true) ? "checked" : "") +
      ">Charge sales tax on labor</label>" +
      "<p>The markup fills in when you enter a cost for a part that is not in your inventory. You can change it on any line. Tick “Customer pays by card” on an estimate to add the fee.</p>" +
      "<p>Defaults apply to new estimates. Current drafts and exports keep their rates.</p>" +
      "<h3>Trusted web sites</h3><p>When the chat looks something up, a finding on one of these sites is marked as from a site that you trust. Up to 20.</p>" +
      '<label>One site on each line<textarea id="trusted" rows="3" maxlength="2000" placeholder="example.com">' +
      esc((p.trusted_sites || []).join("\n")) +
      "</textarea></label>" +
      assistant.settings(p, info) +
      '<button class="primary" data-act="preferences">Save settings</button>' +
      "<h3>QuickBooks inventory · " +
      user.parts +
      " items</h3><p>Review a UTF-8 CSV before importing. Existing IDs are updated, missing ones are kept.</p>" +
      '<input id="csv" type="file" accept=".csv,text/csv" aria-label="Inventory file"><p id="changes"></p><button class="plain" data-act="import">Check CSV</button><h3>Historical jobs</h3><button class="plain" data-act="pair">Import a QuickBooks pair</button><button class="plain" data-act="batch">Import multiple pairs</button><button class="plain" data-act="benchmark">Test history suggestions</button><div id="historyScore" aria-live="polite"></div><h3>Past invoices from QuickBooks</h3><p>Load hundreds of past invoices from one CSV file.</p><button class="plain" data-act="pastInvoices">Load past invoices</button><h3>Technical library</h3><button class="plain" data-act="manual">Add reference PDF</button><h3>Customer privacy</h3><p>Delete what is saved about a customer.</p><button class="plain" data-act="removeCustomer">Delete a customer</button>',
  );
  looks.bind();
  $("csv").onchange = () => {
    $("changes").textContent = "";
    $("changes").file = null;
    document.querySelector("[data-act=import]").textContent = "Check CSV";
  };
  if ($("restore"))
    $("restore").onchange = () => {
      const h = info.history[$("restore").value];
      if (h) {
        $("guidance").value = h.guidance;
        $("knowledge").value = h.knowledge;
      }
    };
}
async function inventory(button) {
  const file = $("csv").files[0],
    changes = $("changes");
  if (!file || file.size > 5000000) throw Error("Choose a CSV up to 5 MB.");
  const confirm = changes.file === file;
  const result = await api("inventory", { content: await file.text(), confirm });
  if (confirm) {
    user = await api("start");
    await settings();
    message("Inventory saved. " + user.parts + " items available.");
    return;
  }
  if (!changes.isConnected || $("csv").files[0] !== file) return;
  changes.file = file;
  changes.textContent =
    result.new +
    " new · " +
    result.updated +
    " updated · " +
    result.unchanged +
    " unchanged · " +
    result.omitted +
    " omitted from this CSV and retained. Check for outdated items.";
  button.textContent = "Confirm import";
}
function missing(rows, doc, extra = []) {
  const seen = draftKeys([...doc.lines, ...extra]);
  return rows
    .flatMap((row) =>
      row.unmatched.flatMap((description) => {
        const key = lineKey(description);
        if (seen.has(key)) return [];
        seen.add(key);
        return [{ description, label: row.label }];
      }),
    )
    .slice(0, 20);
}
function prompts(items) {
  if (!items.length) return "";
  return (
    "<h3>Check for missing work</h3><p>These descriptions appeared on invoices without an exact match on the quote. Wording or job scope may have changed. Choose a type to add a line, then verify its description, tax, quantity and price.</p>" +
    items
      .map(
        (item, i) =>
          "<label>" +
          esc(item.description) +
          " · " +
          esc(item.label) +
          '<select data-past="' +
          i +
          '"><option value="">Skip</option>' +
          Object.entries(types)
            .map(([k, v]) => '<option value="' + k + '">Add as ' + v + "</option>")
            .join("") +
          "</select></label>",
      )
      .join("")
  );
}
async function saveHistory(doc, items, evidence) {
  const state = current;
  if (!items.length) throw Error("Select at least one item.");
  if (!state || state.document !== doc) throw Error("Draft changed. Review again.");
  const dialog = $("modal");
  dialog.inert = true;
  try {
    await flush();
    if (state !== current || !dialog.open) return;
    const after = structuredClone(doc);
    for (const item of items) add(item.kind || "part", item, after);
    const payload = {
      ...evidence,
      document: after,
      generation: state.generation,
      decisions: state.decisions,
    };
    const saved = state.id
      ? await api("estimates/" + state.id, payload, "PUT")
      : await api("from-history", payload);
    if (state !== current) return;
    openDraft(saved);
    refreshList().catch((err) => message(err.message));
    message("Selected work saved.");
  } finally {
    dialog.inert = false;
  }
}
async function checkHistory() {
  const original = current,
    doc = original.document,
    query = (doc.vehicle + " " + doc.brief).trim();
  if (!query) throw Error("Enter a vehicle or job brief to search history.");
  const rows = await api("checks", { query, scope: doc.brief, car: doc.car });
  if (original !== current || query !== (doc.vehicle + " " + doc.brief).trim())
    throw Error("The job changed. Check history again.");
  const items = missing(rows, doc);
  show(
    "Check history",
    (doc.car ? "" : "<p>Fill in the vehicle boxes to check only jobs on the same vehicle.</p>") +
      jobs.references(rows, doc.lines) +
      (items.length
        ? prompts(items) + '<button class="primary" id="applyPast">Add selected items</button>'
        : rows.length
          ? "<p>No additional invoice descriptions to check.</p>"
          : "<p>No matching approved jobs. " +
            (doc.car
              ? "Only jobs with this year, make and model are checked. Search Job history to look across all vehicles."
              : "Try more specific work details.") +
            "</p>"),
  );
  if (items.length)
    $("applyPast").onclick = async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      try {
        const chosen = [...body.querySelectorAll("[data-past]")]
          .filter((el) => el.value)
          .map((el) => ({
            kind: el.value,
            description: items[el.dataset.past].description,
            quantity: null,
          }));
        await saveHistory(doc, chosen, { pairs: rows.map(({ id, edition }) => ({ id, edition })) });
      } catch (error) {
        message(error.message);
      } finally {
        button.disabled = false;
      }
    };
}
const assistant = assistantTools({
  $,
  esc,
  api,
  flush,
  remembered(text) {
    user.settings.knowledge = text;
  },
  message,
  money,
  types,
  missing,
  prompts,
  jobs,
  shop: () => user.settings,
  active: (state) => current === state,
  async apply(state, after, generation, pairs) {
    if (current !== state || state.dirty || state.saving || state.generation !== generation)
      throw Error("Draft changed. Refresh suggestions.");
    $("app").inert = true;
    try {
      const saved = await api(
        "estimates/" + state.id,
        { generation, document: after, decisions: state.decisions, pairs },
        "PUT",
      );
      if (current !== state) return;
      openDraft(saved);
      message("Reviewed changes saved.");
      await assistant.open(current);
    } finally {
      $("app").inert = false;
    }
  },
});
async function exportPdf() {
  if (!current.document.lines.length) throw Error("Add items before exporting.");
  if (waits(current.document)) throw Error($("acceptNote").textContent);
  const duplicates = new Set();
  for (const line of current.document.lines) {
    const key = line.code.trim().toLowerCase();
    if (
      key &&
      duplicates.has(key) &&
      !confirm("This estimate has a repeated part number. Export anyway?")
    )
      return;
    duplicates.add(key);
  }
  $("app").inert = true;
  try {
    await flush();
    const checks = await api("estimates/" + current.id + "/scope");
    if (
      checks.length &&
      !confirm("Check before export\n\n" + checks.join("\n") + "\n\nReviewed and ready to export?")
    )
      return;
    const blob = await api("estimates/" + current.id + "/export", {
      generation: current.generation,
    });
    current.invalidate?.();
    current.revision++;
    current.generation++;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "estimate-" + current.id + "-r" + current.revision + ".pdf";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    message("Revision " + current.revision + " saved. Further edits will keep this PDF intact.");
    await refreshList();
  } finally {
    $("app").inert = false;
  }
}
async function acceptQuote() {
  $("app").inert = true;
  try {
    await flush();
    const { id, generation } = current;
    openDraft(await api("estimates/" + id + "/accept", { generation }));
    message("Quote accepted.");
  } finally {
    $("app").inert = false;
  }
}
async function revisions() {
  const original = current,
    id = original.id;
  const rows = id ? await api("estimates/" + id + "/revisions") : [];
  if (original !== current || id !== current.id || modal.open) return;
  show(
    "Exported revisions",
    rows.length
      ? "<p>Each download is the original PDF for this revision.</p><div>" +
          rows
            .map(
              (r) =>
                '<a class="result" href="api/estimates/' +
                id +
                "/revisions/" +
                r.revision +
                '"><span>Revision ' +
                r.revision +
                "<small>" +
                new Date(r.created).toLocaleString() +
                "</small></span><strong>" +
                money(r.total) +
                " ↓</strong></a>" +
                `<button class="text" data-act="branch" data-id="${id}" data-revision="${r.revision}">Branch from R${r.revision}</button>` +
                (user.admin
                  ? '<button class="text" data-act="linkInvoice" data-id="' +
                    id +
                    '" data-revision="' +
                    r.revision +
                    '">Record invoice for R' +
                    r.revision +
                    "</button>"
                  : ""),
            )
            .join("") +
          "</div>"
      : "<p>Each PDF export saves a new revision here.</p>",
  );
}
async function perform(action, b) {
  const row = b.closest("[data-row]")?.dataset.row;
  const d = current.document;
  switch (action) {
    case "menu":
      document.querySelector("aside").classList.toggle("open");
      return;
    case "edit":
      return;
    case "close":
      modal.close();
      return;
    case "new":
      await flush();
      openDraft();
      return;
    case "list":
      await refreshList();
      searchList();
      return;
    case "open": {
      const previous = current;
      await flush();
      if (current !== previous) return;
      const edits = previous.edits;
      const result = await api("estimates/" + b.dataset.id);
      if (previous !== current) return;
      if (edits !== previous.edits)
        throw Error("Draft changed while opening. Your edits are preserved. Try opening again.");
      openDraft(result);
      return;
    }
    case "duplicate": {
      if (current.saving) await current.saving;
      openDraft({ document: copyOf(d) });
      changed();
      await flush();
      message("Copy saved. Accept it before the PDF.");
      return;
    }
    case "save":
      if (!current.id) changed();
      await flush();
      message("Draft saved.");
      return;
    case "details":
      $("more").hidden = !$("more").hidden;
      b.setAttribute("aria-expanded", String(!$("more").hidden));
      return;
    case "catalogue":
    case "templates":
      assemble(d, action === "templates");
      return;
    case "repairPage":
      await repairPage();
      return;
    case "line":
      editLine(d.lines[row]);
      return;
    case "add":
    case "labour":
      add(action === "add" ? "part" : "labour");
      draw();
      changed();
      $("lines").lastElementChild.querySelector("[data-key=description]").focus();
      return;
    case "remove":
      d.lines.splice(Number(row), 1);
      draw();
      changed();
      return;
    case "branch": {
      const source = current,
        revision = Number(b.dataset.revision);
      if (
        source.id !== Number(b.dataset.id) ||
        !confirm(
          "Start a separate draft from R" + revision + "? Later changes stay with the original.",
        )
      )
        return;
      modal.inert = true;
      try {
        await flush();
        if (source !== current || !modal.open) return;
        const saved = await api("estimates/" + source.id + "/revisions/" + revision + "/branch", {
          generation: source.generation,
        });
        if (source !== current) return;
        openDraft(saved);
        await refreshList();
        if (current.id === saved.id) await assistant.open(current);
      } finally {
        modal.inert = false;
      }
      return;
    }
    case "history":
      await revisions();
      return;
    case "accept":
      await acceptQuote();
      return;
    case "export":
      await exportPdf();
      return;
    case "checks":
      await checkHistory();
      return;
    case "actuals":
      await jobs.list(user.admin);
      return;
    case "benchmark": {
      const box = $("historyScore");
      box.textContent = "Comparing approved jobs locally…";
      try {
        const r = await api("history-check", {});
        if (!box.isConnected) return;
        if (!r.tested) {
          box.textContent =
            "Confirm at least two different estimates with their final invoices to run this check.";
          return;
        }
        const ratio = (count, total) =>
          total
            ? count + " of " + total + " (" + Math.round((count * 100) / total) + "%)"
            : "No examples";
        box.innerHTML =
          '<p class="hint">Tested ' +
          r.tested +
          " of the latest " +
          r.sample +
          " approved pairs. Similar work found for " +
          r.covered +
          " jobs.</p>" +
          "<p>Invoice additions anticipated · <b>" +
          ratio(r.matched, r.added) +
          "</b></p>" +
          "<p>Suggestions that appeared on the invoice · <b>" +
          ratio(r.matched, r.suggested) +
          "</b></p>" +
          "<p>Each test uses the original quoted lines and hides the job’s invoice and sibling revisions. Up to 50 pairs are sampled. Description differences can reflect changed scope. This check never contacts a model or changes estimates.</p>";
      } catch (error) {
        box.textContent = "";
        throw error;
      }
      return;
    }
    case "manual":
      manuals.upload();
      return;
    case "batch":
      jobs.batch();
      return;
    case "pair":
      jobs.start();
      return;
    case "removeCustomer":
      openRemoval();
      break;
    case "pastInvoices":
      await openPastInvoices();
      return;
    case "linkInvoice":
      jobs.start({ estimate_id: Number(b.dataset.id), revision: Number(b.dataset.revision) });
      return;
    case "settings":
      await settings();
      return;
    case "elevate":
      await api("login", { password: $("pass").value });
      user = await api("start");
      refreshUser();
      await settings();
      return;
    case "preferences":
      user.settings = await api(
        "settings",
        {
          business: $("business").value,
          contact: $("contact").value,
          tax_percent: $("taxRate").value.trim() || null,
          hourly_rate: $("hourly").value || null,
          markup_percent: percentage($("markupRate").value),
          card_fee: feeSetting($("cardRate").value, $("cardBase").value, $("cardTaxed").checked),
          tax_labor: $("laborTaxed").checked,
          ...looks.values(),
          trusted_sites: $("trusted").value.split(/[\s,]+/).filter(Boolean),
          provider: $("provider").value,
          knowledge: $("knowledge").value,
          monthly_calls: $("cap").value,
          guidance: $("guidance").value,
        },
        "PUT",
      );
      hideAI();
      if (!current.id && !current.dirty) openDraft();
      drawCard();
      modal.close();
      message("Settings saved.");
      return;
    case "import":
      await inventory(b);
      return;
    case "hideAI":
      hideAI();
      return;
    case "assist":
      if (!current.id) changed();
      await flush();
      await assistant.open(current);
      return;
    case "testAI":
      message((await api("assistant/test", {})).provider + " responded successfully.");
      return;
    case "logout":
      await flush();
      await api("logout", {});
      location.reload();
      return;
  }
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]");
  if (b?.dataset.act !== "menu") document.querySelector("aside").classList.remove("open");
  if (!b || b.disabled) return;
  const working = b.id === "assist";
  b.disabled = true;
  if (working) b.textContent = "Opening…";
  try {
    await perform(b.dataset.act, b);
  } catch (err) {
    message(err.message);
  } finally {
    b.disabled = false;
    if (working) b.innerHTML = icon("spark") + "Estimating assistant";
  }
});
window.addEventListener("beforeunload", (e) => {
  if (current?.dirty) {
    e.preventDefault();
    e.returnValue = true;
  }
});
document.addEventListener("keydown", (e) => {
  if (current && e.key === "s" && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    flush().catch((err) => message(err.message));
  }
});
start().catch((err) => {
  $("login").hidden = false;
  if (!err.message.includes("Sign in")) $("loginError").textContent = err.message;
});
