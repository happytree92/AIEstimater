import { library } from "./references.js";
import { jobHistory } from "./history.js";
import { icon } from "./icons.js";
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
  labour: "Labour",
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
      modal.close();
      $("app").hidden = true;
      $("login").hidden = false;
    }
    throw new Error(typeof err.detail === "string" ? err.detail : "Request failed. Please retry.");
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
  $("assist").disabled = user.local_only;
  $("assist").innerHTML = user.local_only ? "AI off · Local mode" : icon("spark") + "Draft with AI";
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
    tax_percent: user.settings.tax_percent,
    hourly_rate: user.settings.hourly_rate,
    lines: [],
  };
}
function headings() {
  $("heading").textContent = $("crumb").textContent = current.id
    ? "Estimate " + num(current.id)
    : "New estimate";
}
function openDraft(saved = {}) {
  clearTimeout(timer);
  ++requestSeq;
  modal.close();
  current = {
    id: 0,
    generation: 0,
    revision: 0,
    document: blank(),
    edits: 0,
    dirty: false,
    ...saved,
  };
  document
    .querySelectorAll("[data-field]")
    .forEach((el) => (el.value = current.document[el.dataset.field] ?? ""));
  $("more").hidden = !(current.document.address || current.document.notes);
  $("saved").textContent = current.id ? "Saved" : "";
  headings();
  draw();
  recalculate();
}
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
          esc(e.vehicle || "No vehicle") +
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
        ? await api("estimates/" + state.id, { generation: state.generation, document: doc }, "PUT")
        : await api("estimates", doc);
      state.id = result.id;
      state.generation = result.generation;
      state.dirty = edits !== state.edits;
      if (state === current) {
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
      const pricing = await api("calculate", current.document);
      if (seq === requestSeq) renderTotals(pricing);
    } catch (err) {
      if (seq === requestSeq) renderTotals(null, err.message);
    }
  }, 180);
}
const problems = {
  confirm_hours: "Confirm labour hours",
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
  $("taxlabel").textContent = "Sales tax (" + (d.tax_percent || "—") + "%)";
  const issues = [];
  if (!d.customer.trim()) issues.push("Enter the customer name");
  if (!d.vehicle.trim()) issues.push("Add vehicle details");
  if (!d.lines.length) issues.push("Add at least one line item");
  if (error) issues.push(error);
  const seen = new Set();
  d.lines.forEach((line, i) => {
    const row = $("lines").children[i],
      p = pricing?.lines[i];
    row.querySelector(".money").textContent = money(p?.amount);
    const label = "Line " + (i + 1) + " · ";
    if (!line.description.trim()) issues.push(label + "Add a description");
    if (conflict(context(line)) && !line.decision)
      issues.push(label + "Resolve fitment in Details");
    if (!line.quantity) issues.push(label + "Enter quantity");
    if (line.code && seen.has(line.code.trim().toLowerCase()))
      issues.push(label + "Check duplicate part number");
    if (line.code) seen.add(line.code.trim().toLowerCase());
    if (p) for (const issue of p.issues) issues.push(label + problems[issue]);
    row.querySelector("[data-key=unit_price]")?.classList.toggle("problem", !!p?.issues.length);
    if (line.markup_percent != null && p?.unit_price)
      row.querySelector("[data-key=unit_price]").placeholder = p.unit_price;
  });
  if (!issues.length && !total) issues.push("Checking prices…");
  $("issues").innerHTML = issues.length
    ? issues.map((t) => "<p><i>" + icon("warn") + "</i>" + esc(t) + "</p>").join("")
    : '<p class="ok"><i>' + icon("check") + "</i>Ready to export</p>";
}
function add(kind = "part", extra = {}) {
  current.document.lines.push({
    kind,
    line_id: crypto.randomUUID(),
    quantity: kind === "labour" ? null : "1",
    taxable: true,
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
        ' inputmode="decimal" placeholder="' +
        label +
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
        (l.code ? "<small>" + esc(l.code) + "</small>" : "") +
        (l.unit ? "<small>" + esc(l.unit) + "</small>" : "") +
        (work
          ? '<label class="inline"><input type="checkbox" data-key="hours_confirmed" ' +
            (l.hours_confirmed ? "checked" : "") +
            ">Hours confirmed</label>"
          : "") +
        (l.markup_percent != null
          ? "<small data-basis>Cost + " + esc(l.markup_percent) + "% markup</small>"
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
  if (field) {
    current.document[field] = field === "hourly_rate" ? el.value || null : el.value;
    if (field === "hourly_rate") draw();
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
      l.kind = el.value;
      draw();
    } else {
      l[key] =
        el.type === "checkbox" ? el.checked : key === "description" ? el.value : el.value || null;
      if (key === "unit_price") {
        l.markup_percent = null;
        el.placeholder = "Rate";
        row.querySelector("[data-basis]")?.remove();
      }
      if (key === "quantity" && l.kind === "labour") {
        l.hours_confirmed = false;
        row.querySelector("[data-key=hours_confirmed]").checked = false;
      }
    }
  } else return;
  changed();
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
          field("override", "Selling price ($)", l.unit_price)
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
  if (manual) {
    $("override").oninput = () => ($("markup").value = "");
    $("markup").oninput = () => ($("override").value = "");
  }
  $("applyLine").onclick = () => {
    if (manual) {
      const cost = $("cost").value.trim(),
        mark = $("markup").value.trim(),
        price = $("override").value.trim();
      if (mark && !cost) return message("Enter the unit cost to apply markup.");
      if (
        [cost, price].some((n) => n && !/^\d{1,10}(\.\d{1,2})?$/.test(n)) ||
        (mark && !/^\d{1,4}(\.\d{1,4})?$/.test(mark))
      )
        return message("Check your amounts and markup.");
      Object.assign(l, {
        unit_cost: cost || null,
        markup_percent: mark || null,
        unit_price: price || null,
      });
    }
    const fields = review(),
      reason = $("reason").value.trim();
    l.code = fields.code;
    l.reference = fields.reference;
    l.expected_code = fields.expected_code;
    l.concern = fields.concern;
    l.decision = conflict(fields) && reason ? { ...fields, reason } : null;
    l.unit = $("unit").value;
    draw();
    changed();
    modal.close();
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
        .filter((e) => [num(e.id), e.vehicle, e.customer].join(" ").toLowerCase().includes(q))
        .map(
          (e) =>
            '<button class="result" data-act="open" data-id="' +
            e.id +
            '"><span>' +
            num(e.id) +
            " · " +
            esc(e.customer || "Untitled") +
            "<small>" +
            esc(e.vehicle) +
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
function catalogue() {
  show(
    "Parts catalogue",
    '<input type="search" id="search" aria-label="Search parts" placeholder="Search item name, SKU or description"><div id="results"></div>',
  );
  const input = $("search");
  let seq = 0,
    timeout;
  async function search() {
    const id = ++seq;
    try {
      const parts = await api("parts", { query: input.value });
      if (id !== seq || !input.isConnected) return;
      $("results").innerHTML =
        parts
          .map(
            (p, i) =>
              '<button class="result" data-item="' +
              i +
              '"><span>' +
              esc(p.name) +
              "<small>" +
              esc(p.description || p.sku) +
              "</small></span><strong>" +
              money(p.price) +
              " / " +
              esc(p.unit) +
              " ＋</strong></button>",
          )
          .join("") ||
        '<p class="blank">' +
          (user.parts
            ? "No matches. Try a shorter part number."
            : "Import inventory through Administration to get started.") +
          "</p>";
      $("results").onclick = (e) => {
        const b = e.target.closest("[data-item]");
        if (!b) return;
        const p = parts[b.dataset.item];
        add("part", {
          code: p.sku || p.name,
          description: p.description || p.name,
          unit_price: p.price,
          unit_cost: p.cost,
          taxable: p.taxable,
          unit: p.unit,
          catalogue_id: p.external_id,
        });
        modal.close();
        draw();
        changed();
      };
    } catch (err) {
      message(err.message);
    }
  }
  input.oninput = () => {
    clearTimeout(timeout);
    timeout = setTimeout(search, 150);
  };
  input.focus();
  search();
}
const jobs = jobHistory({ api, show, field, esc, money, message });
const manuals = library({ api, show, esc, field, message, read: jobs.read });
function settings() {
  if (!user.admin) {
    show(
      "Administrator sign-in",
      '<label>Admin password<input type="password" autocomplete="current-password" id="pass"></label><button class="primary" data-act="elevate">Sign in</button>',
    );
    return;
  }
  const p = user.settings;
  show(
    "Administration",
    "<h3>Shop details</h3>" +
      field("business", "Business name on PDF", p.business) +
      '<label>Contact details on PDF<textarea id="contact" maxlength="1200">' +
      esc(p.contact) +
      "</textarea></label>" +
      '<div class="pair">' +
      field("hourly", "Default labour rate ($/hr)", p.hourly_rate) +
      field("taxRate", "Default tax (%)", p.tax_percent) +
      "</div>" +
      "<p>Defaults apply to new estimates. Current drafts and exports keep their rates.</p>" +
      '<label>AI instructions · no private details<textarea id="guidance" maxlength="1200" rows="3" placeholder="Supplier preferences and estimating guidance">' +
      esc(p.guidance) +
      '</textarea></label><button class="primary" data-act="preferences">Save settings</button>' +
      "<h3>QuickBooks inventory · " +
      user.parts +
      " items</h3><p>Review a UTF-8 CSV before importing. Existing IDs are updated, missing ones are kept.</p>" +
      '<input id="csv" type="file" accept=".csv,text/csv" aria-label="Inventory file"><p id="changes"></p><button class="plain" data-act="import">Check CSV</button><h3>Historical jobs</h3><button class="plain" data-act="pair">Import a QuickBooks pair</button><button class="plain" data-act="benchmark">Test history suggestions</button><div id="historyScore" aria-live="polite"></div><h3>Technical library</h3><button class="plain" data-act="manual">Add reference PDF</button>',
  );
  $("csv").onchange = () => {
    $("changes").textContent = "";
    $("changes").file = null;
    document.querySelector("[data-act=import]").textContent = "Check CSV";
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
    settings();
    message("Inventory saved. " + user.parts + " items available.");
    return;
  }
  if (!changes.isConnected || $("csv").files[0] !== file) return;
  changes.file = file;
  changes.textContent =
    result.new + " new · " + result.updated + " updated · " + result.unchanged + " unchanged";
  button.textContent = "Confirm import";
}
// Keep dimensions distinct using the same comparison as history.description_key.
const lineKey = (text) =>
  text
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/([a-z])-(?=[0-9])/g, "$1 ");
function missing(rows, doc, extra = []) {
  const seen = new Set([...doc.lines, ...extra].map((item) => lineKey(item.description)));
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
function usePast(items) {
  for (const el of body.querySelectorAll("[data-past]")) {
    if (el.value)
      add(el.value, { description: items[el.dataset.past].description, quantity: null });
  }
}
async function checkHistory() {
  const original = current,
    doc = original.document,
    query = (doc.vehicle + " " + doc.brief).trim();
  if (!query) throw Error("Enter a vehicle or job brief to search history.");
  const rows = await api("checks", { query, scope: doc.brief });
  if (original !== current || query !== (doc.vehicle + " " + doc.brief).trim())
    throw Error("The job changed. Check history again.");
  const items = missing(rows, doc);
  show(
    "Check history",
    jobs.references(rows, doc.lines) +
      (items.length
        ? prompts(items) + '<button class="primary" id="applyPast">Add selected items</button>'
        : rows.length
          ? "<p>No additional invoice descriptions to check.</p>"
          : "<p>No matching confirmed jobs. Try more specific vehicle or work details.</p>"),
  );
  if (items.length)
    $("applyPast").onclick = () => {
      usePast(items);
      draw();
      changed();
      modal.close();
    };
}
async function assist() {
  const doc = current.document;
  if (!doc.brief.trim() || !doc.vehicle.trim())
    throw Error("Enter the vehicle and a technical job brief first.");
  const vehicle = doc.vehicle,
    brief = doc.brief,
    original = current;
  const result = await api("suggest", { vehicle, brief });
  if (current !== original || brief !== doc.brief || vehicle !== doc.vehicle)
    throw Error("The job changed. Request fresh suggestions.");
  const past = missing(result.comparisons, doc, result.items);
  const used = new Set(doc.lines.map((l) => (l.code || l.description).toLowerCase()));
  show(
    "Review suggested items",
    '<p class="hint">Verify part numbers and enter quantities after selection. Only selected items are added. Owner edits stay intact.</p>' +
      result.items
        .map(
          (l, i) =>
            '<label class="choice"><input type="checkbox" data-choice="' +
            i +
            '" ' +
            (!used.has((l.code || l.description).toLowerCase()) && !l.optional ? "checked" : "") +
            "><span><b>" +
            esc(l.description) +
            "</b>" +
            esc(
              [
                types[l.kind],
                l.code,
                l.optional ? "Optional" : "",
                l.concern,
                l.catalogue_id ? "Catalogue match" : "Review required",
              ]
                .filter(Boolean)
                .join(" · "),
            ) +
            "</span></label>",
        )
        .join("") +
      result.questions.map((q) => "<p>" + esc(q) + "</p>").join("") +
      jobs.references(result.comparisons, doc.lines) +
      prompts(past) +
      "<h3>Research sources</h3>" +
      (result.sources
        .map((s) => '<a target="_blank" rel="noreferrer" href="' + esc(s) + '">' + esc(s) + "</a>")
        .join("") || "<p>No verified web results returned. Check fitment manually.</p>") +
      '<button class="primary" id="applyAI">Add selected items</button>',
  );
  $("applyAI").onclick = () => {
    usePast(past);
    for (const el of body.querySelectorAll("[data-choice]:checked")) {
      const { optional, ...line } = result.items[el.dataset.choice];
      add(line.kind, { ...line, quantity: null });
    }
    draw();
    changed();
    modal.close();
  };
}
async function exportPdf() {
  if (!current.document.lines.length) throw Error("Add items before exporting.");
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
    const blob = await api("estimates/" + current.id + "/export", {
      generation: current.generation,
    });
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
      const doc = structuredClone(d);
      for (const line of doc.lines) line.decision = null;
      openDraft({ document: doc });
      changed();
      await flush();
      message("Copy saved.");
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
      catalogue();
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
    case "history":
      await revisions();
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
      box.textContent = "Comparing confirmed jobs locally…";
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
          " confirmed pairs. Similar work found for " +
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
    case "pair":
      jobs.start();
      return;
    case "linkInvoice":
      jobs.start({ estimate_id: Number(b.dataset.id), revision: Number(b.dataset.revision) });
      return;
    case "settings":
      settings();
      return;
    case "elevate":
      await api("login", { password: $("pass").value });
      user = await api("start");
      refreshUser();
      settings();
      return;
    case "preferences":
      user.settings = await api(
        "settings",
        {
          business: $("business").value,
          contact: $("contact").value,
          tax_percent: $("taxRate").value,
          hourly_rate: $("hourly").value || null,
          guidance: $("guidance").value,
        },
        "PUT",
      );
      if (!current.id && !current.dirty) openDraft();
      modal.close();
      message("Settings saved.");
      return;
    case "import":
      await inventory(b);
      return;
    case "assist":
      await assist();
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
  if (working) b.textContent = "Researching…";
  try {
    await perform(b.dataset.act, b);
  } catch (err) {
    message(err.message);
  } finally {
    b.disabled = false;
    if (working) b.innerHTML = icon("spark") + "Draft with AI";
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
