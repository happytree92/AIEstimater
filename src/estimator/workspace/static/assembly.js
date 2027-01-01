export async function loadTemplate(api, doc, row) {
  const lines = await api("templates/" + row.estimate_id + "/" + row.revision);
  const scope = doc.brief.trim() || row.brief.trim();
  const query = (doc.vehicle + " " + scope).trim();
  try {
    const similar = scope ? await api("checks", { query, scope, car: doc.car }) : [];
    return { lines, similar, warning: "" };
  } catch {
    return {
      lines,
      similar: [],
      warning: "History unavailable. Review the template now and check history again later.",
    };
  }
}

// A row of a past job for this estimate, without its price. Labor has no tax choice of its own here:
// it is taxed like the labor on the estimate, or as the shop's setting says.
export function rowOf({ kind, quantity, description, code, taxable, unit }) {
  const row = { kind, quantity, description, code, unit };
  return kind === "labour" ? row : { ...row, taxable };
}

// Selections stay in this dialog until the estimator explicitly adds them.
export function assemblyTools({
  api,
  show,
  esc,
  money,
  message,
  types,
  add,
  missing,
  prompts,
  finish,
  saveHistory,
}) {
  const $ = (id) => document.getElementById(id);
  const product = (p) => ({
    code: p.sku || p.name,
    description: p.description || p.name,
    unit_price: p.price,
    unit_cost: p.cost,
    taxable: p.taxable,
    unit: p.unit,
    catalogue_id: p.external_id,
  });
  function append(doc, items, evidence) {
    if (!items.length) return message("Select at least one item.");
    if (items.length + doc.lines.length > 500) return message("An estimate holds up to 500 lines.");
    const key = (line) => line.code.trim().toLowerCase();
    const codes = new Set(doc.lines.map(key));
    let repeat = false;
    for (const item of items) {
      if (key(item) && codes.has(key(item))) repeat = true;
      codes.add(key(item));
    }
    if (repeat && !confirm("Some part numbers repeat. Add these as separate lines?")) return;
    if (evidence) return saveHistory(doc, items, evidence);
    for (const item of items) add(item.kind || "part", item);
    finish();
  }
  function review(doc, rows, title, suggestions, source, similar) {
    show(
      title,
      "<p>Select reusable work. Check descriptions for private details. Hours need fresh confirmation. Manual prices and previous approvals are cleared.</p>" +
        rows
          .map((row) => {
            const p = row.product;
            const note = p
              ? "Current inventory · " + money(p.price) + " / " + esc(p.unit)
              : row.unresolved
                ? "Inventory changed or missing · verify before export"
                : row.kind === "labour"
                  ? "Previous hours · confirm again"
                  : row.kind === "customer_supplied"
                    ? "Customer supplied"
                    : "Enter a new price";
            return (
              '<label class="choice"><input type="checkbox" data-reuse><span>' +
              esc(types[row.kind]) +
              " · " +
              (row.quantity == null ? "" : esc(row.quantity) + " × ") +
              esc(row.code) +
              " " +
              esc(p ? p.description || p.name : row.description) +
              (row.if_needed ? " · if needed, not in the total" : "") +
              "<br><small>" +
              note +
              "</small></span></label>"
            );
          })
          .join("") +
        prompts(suggestions) +
        '<button id="useJob" class="primary">Add selected work</button>',
    );
    $("useJob").onclick = async (event) => {
      const button = event.currentTarget;
      const items = [];
      document.querySelectorAll("[data-reuse]").forEach((box, i) => {
        if (!box.checked) return;
        const { kind, quantity, product: p, unresolved, review } = rows[i];
        items.push({
          ...(rows[i].if_needed ? { if_needed: {} } : {}),
          ...(rows[i].section ? { section: rows[i].section } : {}),
          ...(p ? { kind, quantity, ...product(p) } : rowOf(rows[i])),
          concern: unresolved
            ? "Verify changed or missing catalogue item and unit."
            : review
              ? "Verify applicability to this build."
              : "",
        });
      });
      for (const el of document.querySelectorAll("[data-past]")) {
        if (el.value)
          items.push({
            kind: el.value,
            code: "",
            description: suggestions[el.dataset.past].description,
            quantity: null,
          });
      }
      button.disabled = true;
      try {
        await append(doc, items, {
          template: { estimate_id: source.estimate_id, revision: source.revision },
          pairs: similar.map(({ id, edition }) => ({ id, edition })),
        });
      } catch (error) {
        message(error.message);
      } finally {
        button.disabled = false;
      }
    };
  }
  return function open(doc, templates = false) {
    show(
      templates ? "Job templates" : "Parts catalogue",
      (templates
        ? "<p>Use an approved revision as a reusable checklist. Search by vehicle, job brief or estimate number.</p>"
        : "") +
        '<input type="search" maxlength="160" id="search" aria-label="Search" placeholder="' +
        (templates ? "Vehicle, work or number" : "Item name, SKU or description") +
        '">' +
        (templates
          ? ""
          : '<div id="basket"></div><button id="addParts" class="primary">Add selected parts</button>') +
        '<div id="results"></div><button id="moreItems" class="plain" hidden>Show more</button>',
    );
    const input = $("search"),
      results = $("results"),
      more = $("moreItems");
    const selected = new Map();
    let seq = 0,
      offset = 0,
      timeout;
    function basket() {
      $("basket").innerHTML = [...selected.values()]
        .map(
          ({ p, qty }) =>
            '<div class="selection"><span>' +
            esc(p.sku || p.name) +
            " · " +
            esc(p.name) +
            '</span><input aria-label="Quantity" inputmode="decimal" maxlength="13" value="' +
            esc(qty) +
            '"><button class="plain">Remove</button></div>',
        )
        .join("");
      [...$("basket").children].forEach((row, i) => {
        const entry = [...selected.values()][i];
        row.querySelector("input").oninput = (event) => {
          entry.qty = event.target.value;
        };
        row.querySelector("button").onclick = () => {
          selected.delete(entry.p.external_id);
          basket();
        };
      });
      $("addParts").disabled = !selected.size;
      $("addParts").textContent = "Add selected parts (" + selected.size + ")";
    }
    if (!templates) {
      basket();
      $("addParts").onclick = () => {
        const items = [];
        for (const { p, qty } of selected.values()) {
          if (!/^[0-9]{1,8}(\.[0-9]{1,4})?$/.test(qty) || Number(qty) <= 0)
            return message("Use positive quantities with up to four decimal places.");
          items.push({ ...product(p), quantity: qty });
        }
        append(doc, items);
      };
    }
    async function search() {
      const id = ++seq;
      more.hidden = true;
      try {
        const rows = await api(templates ? "templates" : "parts", { query: input.value, offset });
        if (id !== seq || !input.isConnected || !$("modal").open) return;
        for (const row of rows) {
          const button = document.createElement("button");
          button.className = "result";
          const title = "#" + row.estimate_id + " · R" + row.revision;
          button.innerHTML = templates
            ? "<span>" +
              title +
              " · " +
              esc(row.vehicle) +
              "<small>" +
              esc(row.brief) +
              "</small></span>"
            : "<span>" +
              esc(row.name) +
              "<small>" +
              esc(row.sku || "No SKU") +
              " · " +
              esc(row.description) +
              "</small></span><strong>" +
              money(row.price) +
              " / " +
              esc(row.unit) +
              " ＋</strong>";
          button.onclick = async () => {
            if (templates) {
              button.disabled = true;
              try {
                const { lines, similar, warning } = await loadTemplate(api, doc, row);
                if (button.isConnected && $("modal").open) {
                  review(doc, lines, title, missing(similar, doc, lines), row, similar);
                  if (warning) message(warning);
                }
              } catch (error) {
                if (button.isConnected) message(error.message);
              } finally {
                button.disabled = false;
              }
            } else if (selected.has(row.external_id)) {
              message("Already selected. Edit the quantity above.");
            } else {
              selected.set(row.external_id, { p: row, qty: "1" });
              basket();
            }
          };
          results.append(button);
        }
        offset += rows.length;
        more.hidden = rows.length < 40;
        if (!offset)
          results.textContent = templates ? "No matching approved exports." : "No matching parts.";
      } catch (error) {
        if (input.isConnected) message(error.message);
      }
    }
    input.oninput = () => {
      seq++;
      offset = 0;
      results.replaceChildren();
      more.hidden = true;
      clearTimeout(timeout);
      timeout = setTimeout(search, 150);
    };
    more.onclick = search;
    input.focus();
    search();
  };
}
