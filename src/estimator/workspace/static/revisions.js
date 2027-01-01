import { lineKey } from "./history.js";
import { laborTaxed } from "./pricing.js";
import { counts, dropSuggested, quantityOf, suggestedNote } from "./suggested.js";
// Stage a copy. The saved document changes only through the generation-checked PUT.
export function stage(doc, additions, changes, settings = {}) {
  const lines = structuredClone(doc.lines),
    touched = new Set();
  for (const { index, action, replacement, hours } of changes) {
    const line = lines[index];
    if (!line || touched.has(index)) throw Error("Select only one change per existing line.");
    touched.add(index);
    if (action === "remove") {
      lines[index] = null;
      continue;
    }
    delete line.source; // the chat's note about where the old value came from
    if (action === "hours") {
      if (line.kind !== "labour") throw Error("Choose a labor line.");
      line.quantity = hours;
      dropSuggested(line, "quantity");
      line.hours_confirmed = true;
      continue;
    }
    if (action === "supply") {
      if (!["part", "material"].includes(line.kind))
        throw Error("Select a billable part or material.");
      line.kind = "customer_supplied";
      delete line.if_needed;
      dropSuggested(line, "unit_price");
    } else if (action === "replace" && replacement) {
      delete line.suggested;
      delete line.listed; // it is another part now
      Object.assign(line, {
        description: replacement,
        code: "",
        catalogue_id: "",
        quantity: null,
        unit: line.kind === "labour" ? "hr" : "",
      });
    } else throw Error("Review this change before continuing.");
    Object.assign(line, {
      unit_price: null,
      unit_cost: null,
      markup_percent: null,
      decision: null,
      hours_confirmed: false,
    });
  }
  const next = lines.filter(Boolean);
  for (const { optional, ...extra } of additions) {
    next.push({
      line_id: crypto.randomUUID(),
      taxable: extra.kind !== "labour" || laborTaxed(doc.lines, settings),
      quantity: null,
      unit: extra.kind === "labour" ? "hr" : "",
      code: "",
      unit_price: null,
      unit_cost: null,
      markup_percent: null,
      hours_confirmed: false,
      ...extra,
    });
  }
  if (next.length > 500) throw Error("Draft limit is 500 lines.");
  return { ...doc, lines: next };
}

export function revisionTools({ api, esc, money, types, message, shop }) {
  function render(doc, result) {
    const options = (indices) =>
      indices
        .map(
          (i) =>
            `<option value="${i}">${i + 1} · ${esc(doc.lines[i].description)} · ${esc(doc.lines[i].code)}</option>`,
        )
        .join("");
    const actions = result.changes
      .map(
        (
          c,
          i,
        ) => `<label>${esc({ supply: "Customer supplies", replace: "Replace", remove: "Remove" }[c.action])} · ${esc(c.target)} ${c.replacement ? "→ " + esc(c.replacement) : ""}
    ${c.choices.length ? `<select data-change="${i}"><option value="">Skip · select affected line</option>${options(c.choices)}</select>` : "<small>No matching line. Specify the line number.</small>"}</label>`,
      )
      .join("");
    const hours = result.labour
      .map((l, i) => {
        const matches = l.indices;
        return `<label>${esc(l.description)} · median ${esc(l.hours)} h (${esc(l.low)}–${esc(l.high)} h)
      <small>${esc(l.sources.join(" / "))}</small><select data-hours="${i}"><option value="">Skip hours</option>
      ${matches.length ? options(matches) : '<option value="new">Confirm hours on new labor line</option>'}</select></label>`;
      })
      .join("");
    return (
      (actions ? "<h3>Proposed revisions</h3>" + actions : "") +
      (hours
        ? "<h3>Confirm historical hours</h3><p>Choose a line to confirm its hours or leave skipped.</p>" +
          hours
        : "")
    );
  }
  async function review(root, doc, result, lines, past, valid, save) {
    const additions = Array.from(
      root.querySelectorAll("[data-choice]:checked"),
      (el) => lines[el.dataset.choice],
    );
    for (const el of root.querySelectorAll("[data-past]"))
      if (el.value)
        additions.push({ kind: el.value, description: past[el.dataset.past].description });
    const changes = [];
    for (const el of root.querySelectorAll("[data-change]"))
      if (el.value) changes.push({ ...result.changes[el.dataset.change], index: Number(el.value) });
    for (const el of root.querySelectorAll("[data-hours]"))
      if (el.value) {
        const { description, hours } = result.labour[el.dataset.hours];
        if (
          additions.some(
            (l) => l.kind === "labour" && lineKey(l.description) === lineKey(description),
          )
        )
          throw Error("Select the confirmed hours or the matching labor addition, not both.");
        if (el.value === "new")
          additions.push({ kind: "labour", description, quantity: hours, hours_confirmed: true });
        else changes.push({ action: "hours", index: Number(el.value), hours });
      }
    if (!changes.length && !additions.length) throw Error("Select a change first.");
    const after = stage(doc, additions, changes, shop());
    const [beforePrice, afterPrice] = await Promise.all([
      api("progress", doc),
      api("progress", after),
    ]);
    if (!valid()) return;
    const price = (p) =>
      p.totals ? money(p.totals.total) : "Incomplete · priced subtotal " + money(p.partial);
    const summarize = (l) =>
      l
        ? [
            types[l.kind],
            l.description,
            l.code,
            quantityOf(l) ?? "quantity pending",
            l.unit,
            l.unit_price != null ? "unit " + money(l.unit_price) : "",
            l.unit_cost != null ? "cost " + money(l.unit_cost) : "",
            l.markup_percent != null ? l.markup_percent + "% markup" : "",
            suggestedNote(l),
            counts(l) ? "" : "if needed, not in the total",
          ]
            .filter(Boolean)
            .join(" · ")
        : "Removed";
    const summary =
      changes
        .map(({ index }) => {
          const old = doc.lines[index];
          return `<p>Line ${index + 1} · ${esc(summarize(old))}<br>→ ${esc(summarize(after.lines.find((l) => l.line_id === old.line_id)))}</p>`;
        })
        .join("") + additions.map((l) => `<p>Add · ${esc(summarize(l))}</p>`).join("");
    const seen = new Set();
    const duplicates = after.lines.filter((l) => {
      const key = l.kind === "labour" ? lineKey(l.description) : lineKey(l.code || l.description);
      if (seen.has(key)) return true;
      seen.add(key);
      return false;
    });
    const box = root.querySelector("[data-summary]");
    if (!box) return;
    box.innerHTML = `<h3>Review changes</h3>${summary}${duplicates.map((l) => `<p class="hint">Possible duplicate · ${esc(l.description)}</p>`).join("")}
    <p>Before · ${esc(price(beforePrice))}<br>After · ${esc(price(afterPrice))}</p>
    ${changes.length ? '<label class="choice"><input type="checkbox">I approve changes to existing lines, including manual edits and any cleared pricing or fitment approvals.</label>' : ""}
    <button class="primary">Apply reviewed changes</button>`;
    box.scrollIntoView({ block: "nearest" });
    box.querySelector("button").onclick = async () => {
      if (changes.length && !box.querySelector("input").checked)
        return message("Confirm existing line changes first.");
      if (!valid()) return message("This proposal is stale. Run a new check.");
      try {
        await save(after);
      } catch (err) {
        message(err.message);
      }
    };
  }
  return { render, review };
}
