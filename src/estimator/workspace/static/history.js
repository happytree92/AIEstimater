// Keep dimensions distinct using the same comparison as history.description_key.
export const lineKey = (text) =>
  text
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/(^| )kit-(?=[0-9])/g, "$1kit ");

// Keep unconfirmed PDFs confined to the open review. Do not use browser storage.
export function jobHistory({ api, show, field, esc, money, message }) {
  const $ = (id) => document.getElementById(id);
  const origin = (row) =>
    row.estimate_id ? "Export #" + row.estimate_id + " · R" + row.revision : "QuickBooks";
  const summary = (row) =>
    "<span>" +
    esc(row.label) +
    "<small>" +
    origin(row) +
    " · " +
    money(row.estimate) +
    " → " +
    money(row.invoice) +
    "</small></span><strong>" +
    money(row.variance) +
    "</strong>";
  const table = (doc) =>
    "<div>" +
    doc.lines
      .map(
        (line) =>
          '<div class="result"><span>' +
          esc(line.description) +
          "<small>Qty " +
          esc(line.quantity) +
          "</small></span><strong>" +
          money(line.amount) +
          "</strong></div>",
      )
      .join("") +
    "</div>";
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
  async function approvals(admin, before = "") {
    show(
      "Review invoice pairs",
      '<button class="text" id="historyBack">← Approved jobs</button><p>Only approved pairs can guide other estimates. Review each estimate and its final invoice together.</p><div id="queuePairs"></div>',
    );
    withErrors($("historyBack"), () => list(admin));
    const box = $("queuePairs");
    const rows = await api("approvals" + (before ? "?before=" + before : ""));
    if (!box.isConnected) return;
    box.innerHTML =
      rows
        .map(
          (r) =>
            `<button class="result"><span>${esc(r.label)}<small>${origin(r)} · ${esc(r.estimate)} → ${esc(r.invoice)}</small></span><strong>${esc(r.status)}</strong></button>`,
        )
        .join("") || "<p>No more pairs.</p>";
    [...box.children].forEach((button, i) => {
      if (!rows[i]) return;
      withErrors(button, async () => {
        const path = "approvals/" + rows[i].id;
        const { pair, review } = await api(path);
        if (!button.isConnected || !$("modal").open) return;
        show(
          "Review for reuse",
          `<button id="backQueue" class="text">← Invoice pairs</button>
        <h3>${esc(pair.label)}</h3><p>${origin(pair)} · ${esc(pair.status)}</p>
        <h3>Estimate ${esc(pair.estimate)} · ${money(review.estimate.total)}</h3>${table(review.estimate)}
        <h3>Invoice ${esc(pair.invoice)} · ${money(review.invoice.total)}</h3>${table(review.invoice)}
        <p>${esc(review.note || "")}</p>
        ${pair.status !== "approved" ? '<label class="choice"><input type="checkbox" id="acceptedPair">The customer accepted this estimate revision and I approve this final invoice for future jobs.</label><button class="primary" id="approvePair">Approve pair</button>' : ""}
        ${pair.status !== "rejected" ? '<button class="plain" id="rejectPair">' + (pair.status === "approved" ? "Withdraw approval" : "Reject pair") + "</button>" : ""}`,
        );
        withErrors($("backQueue"), () => approvals(admin, before));
        async function decide(action) {
          if (action === "approve_pair" && !$("acceptedPair").checked)
            throw Error("Confirm both documents first.");
          const back = $("backQueue");
          await api(path, { action, version: pair.version }, "PUT");
          if (back.isConnected && $("modal").open) await approvals(admin, before);
        }
        if ($("approvePair")) withErrors($("approvePair"), () => decide("approve_pair"));
        if ($("rejectPair")) withErrors($("rejectPair"), () => decide("reject"));
      });
    });
    if (rows.length === 25) {
      const more = document.createElement("button");
      more.textContent = "Older pairs";
      box.append(more);
      withErrors(more, () => approvals(admin, rows.at(-1).id));
    }
  }
  async function list(admin, query = "") {
    show(
      "Job history",
      "<p>Compare billed totals with quotes. A positive difference means more was invoiced.</p>" +
        (admin ? '<button class="primary" data-act="pair">Import a QuickBooks pair</button>' : "") +
        '<button class="plain" id="reviewQueue">Review invoice pairs</button>' +
        field("lookup", "Find approved jobs", query, "Vehicle, job or part") +
        '<div id="pairs"></div>',
    );
    withErrors($("reviewQueue"), () => approvals(admin));
    const input = $("lookup"),
      box = $("pairs");
    let seq = 0,
      delay;
    async function search() {
      const request = ++seq;
      const rows = await api("comparisons", { query: input.value });
      if (request !== seq || !box.isConnected) return;
      box.innerHTML =
        rows.map((r) => '<button class="result">' + summary(r) + "</button>").join("") ||
        '<p class="blank">No matching approved jobs.</p>';
      [...box.children].forEach((button, i) => {
        if (!rows[i]) return;
        withErrors(button, async () => {
          const item = await api("comparisons/" + rows[i].id);
          const hoursPath = "comparisons/" + rows[i].id + "/hours";
          const units = admin ? await api(hoursPath) : null;
          if (!button.isConnected || !$("modal").open) return;
          show(
            "Quoted vs. billed",
            '<button class="text" id="backPairs">← Job history</button><h3>' +
              esc(item.label) +
              '</h3><p class="hint">' +
              origin(rows[i]) +
              " · Difference " +
              money(item.variance) +
              "</p>" +
              ["estimate", "invoice"]
                .map(
                  (k) =>
                    "<h3>" +
                    (k === "invoice" ? "Invoice " : "Estimate ") +
                    esc(item[k].ref) +
                    " · " +
                    money(item[k].total) +
                    "</h3>" +
                    table(item[k]),
                )
                .join("") +
              (item.note ? "<p>Review note · " + esc(item.note) + "</p>" : "") +
              (units
                ? `<details><summary>Confirm invoice labour hours</summary><p>Mark only quantities billed in hours. Parts and fixed fees must stay unchecked.</p>
              ${item.invoice.lines.map((line, j) => `<label class="choice"><input type="checkbox" data-hour="${j}" ${units.rows.includes(j) ? "checked" : ""}>${esc(line.description)} · ${esc(line.quantity)} h</label>`).join("")}
              <button id="saveHours">Save confirmed units</button></details>`
                : ""),
          );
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
          const matches = lines.filter(
            (l) => l.description.trim().replace(/\s+/g, " ").toLowerCase() === change.description,
          );
          const current =
            matches.map((l) => l.quantity || "pending").join(" + ") || "no matching line";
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
          review(pair, parsed, (confirmed) => {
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
      review(pair, parsed);
    });
  }
  function entry(line = {}) {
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
      col("Description", line.description, 500) +
      col("Qty", line.quantity, 16) +
      col("Amount", line.amount, 14) +
      '<button class="icon" aria-label="Remove row" type="button">×</button></div>'
    );
  }
  const cents = (value) =>
    /^\d{1,10}(\.\d{1,2})?$/.test(value)
      ? BigInt(value.split(".")[0] + (value.split(".")[1] || "").padEnd(2, "0"))
      : null;
  function collect(kind) {
    const lines = Array.from($(kind + "Rows").children, (el) => {
      const [description, quantity, amount] = [...el.querySelectorAll("input")].map((input) =>
        input.value.trim(),
      );
      if (!description || !(Number(quantity) > 0) || cents(amount) === null)
        throw Error("Check the " + kind + " descriptions, quantities and amounts.");
      return { description, quantity, amount };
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
  function review(pair, parsed, next) {
    const locked = (k) => k === "estimate" && !pair.original;
    show(
      "Check extracted work",
      "<p>Compare every line and both totals with the originals. Correct any missing or wrapped text. Use invoice total before payments.</p>" +
        field("jobLabel", "Vehicle and work performed", "", "Searchable job label") +
        ["estimate", "invoice"]
          .map((k) => {
            const doc = parsed[k];
            return (
              "<h3>" +
              (k === "estimate" ? "Estimate" : "Invoice") +
              "</h3>" +
              (locked(k)
                ? "<p>" +
                  esc(doc.ref) +
                  " · " +
                  money(doc.total) +
                  " · Frozen revision</p>" +
                  table(doc)
                : field(k + "Ref", "Document number", doc.ref) +
                  '<div><div class="past-line"><small>Description</small><small>Qty</small><small>Amount</small></div><div id="' +
                  k +
                  'Rows">' +
                  doc.lines.map(entry).join("") +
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
      $(k + "Add").onclick = () => rows.insertAdjacentHTML("beforeend", entry());
      rows.onclick = (e) => {
        if (e.target.closest("button")) e.target.closest(".past-line").remove();
      };
    }
    const save = $("commitPair");
    if (next) {
      save.insertAdjacentHTML(
        "afterend",
        '<button class="plain" id="skipPair">Back to queue</button>',
      );
      $("skipPair").onclick = () => {
        if (!save.disabled) next(false);
      };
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
      const saved = await api("pairs", { ...pair, confirmation });
      if (!save.isConnected || !$("modal").open) return;
      if (next) next(true);
      else await list(true);
      message("Pending approval · Difference " + money(saved.variance));
    });
  }
  return { batch, start, list, references, read };
}
