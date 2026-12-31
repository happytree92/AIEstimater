import { lineKey } from "./history.js";
import { revisionTools } from "./revisions.js";
import { notebook, wireNotes } from "./notebook.js";
export function assistantTools({
  $,
  esc,
  api,
  flush,
  remembered,
  message,
  money,
  types,
  missing,
  prompts,
  jobs,
  shop,
  apply,
  active,
}) {
  const revisions = revisionTools({ api, esc, money, types, message, shop });
  function settings(p, info) {
    return `<h3>Estimating assistant</h3><div class="pair">
    <label>Research provider<select id="provider">${["auto", "local", "anthropic", "openai"].map((v) => `<option ${v === p.provider ? "selected" : ""}>${v}</option>`).join("")}</select></label>
    <label>Monthly calls · UTC<input id="cap" type="number" min="0" max="10000" value="${p.monthly_calls}"></label></div>
    <p>Saved mode · ${esc(info.provider)} · ${info.used} attempts this month · ${info.tokens} reported input and output tokens</p>
    <button data-act="testAI" ${info.provider === "local" ? "disabled" : ""}>Test saved provider · uses a paid call</button>
    <label>Private shop checklist · stays local<textarea id="knowledge" maxlength="1200" rows="3">${esc(p.knowledge)}</textarea></label>
    <label>Public instructions · sent with research, visible to owner<textarea id="guidance" maxlength="1200" rows="3" placeholder="Public technical preferences only">${esc(p.guidance)}</textarea></label>
    ${info.history.length ? `<label>Load previous instructions · save to restore<select id="restore"><option value="">Choose previous version</option>${info.history.map((h, i) => `<option value="${i}">Before ${new Date(h.saved).toLocaleString()}</option>`).join("")}</select></label>` : ""}`;
  }
  function renderTurn(t) {
    return `<article>${t.after_revision == null ? "" : `<small>${(t.baseline_job || t.origin ? "#" + Number(t.baseline_job || t.origin) + " · " : "") + (t.after_revision ? "After R" + Number(t.after_revision) : "Before first export")}</small><br>`}${t.shared && t.message !== t.shared ? `<b>Private note</b> · ${esc(t.message)}<p><b>Sent question</b> · ${esc(t.shared)}</p>` : `<b>You</b> · ${esc(t.message)}`}<p><b>${esc(t.activity || t.provider)}</b> · ${esc(t.answer)}</p>
    <details><summary>Keep for this build</summary>
    <label>Private decision<textarea maxlength="1200" rows="2" data-note>${esc(t.message)}</textarea></label>
    <select aria-label="Decision type" data-bucket><option value="include">Include in local checks</option><option value="exclude">Exclude</option><option value="supplied">Customer supplied</option><option value="installed">Already installed</option><option value="pending">Open question</option></select>
    <button class="plain" data-keep>Add to build decisions</button></details>
    ${t.change_count ? `<details><summary>Since R${Number(t.after_revision)} · ${Number(t.change_count)} scope or line changes</summary>${t.revision_changes.map((text) => `<p>${esc(text)}</p>`).join("")}${t.change_count > 10 ? "<p>Showing the first ten changes.</p>" : ""}</details>` : ""}
    ${t.questions.map((q) => `<p>${esc(q)}</p>`).join("")}
    ${t.sources.map((s) => `<a target="_blank" rel="noreferrer" href="${esc(s)}">${esc(s)}</a>`).join(" ") || (t.provider === "local" ? "" : "<p>No web citations returned. Verify fitment independently.</p>")}</article>`;
  }
  async function open(state) {
    const doc = state.document,
      path = "estimates/" + state.id + "/conversation";
    let edits = state.edits,
      generation = state.generation;
    const [info, turns] = await Promise.all([api("assistant"), api(path)]);
    const valid = () => active(state) && state.edits === edits && state.generation === generation;
    if (!valid()) throw Error("Draft changed. Reopen the assistant.");
    const panel = $("copilot");
    panel.hidden = false;
    $("app").classList.add("working");
    panel.innerHTML = `<div class="section-title"><h2>Assistant</h2><button data-act="hideAI">Close</button></div>
    <button class="text" id="earlierTurns" ${turns.length < 20 ? "hidden" : ""}>Earlier conversation</button>
    <div id="chat">${turns.map(renderTurn).join("")}</div>
    <label>What are we building or checking?<textarea maxlength="1200" id="ask" rows="3" placeholder="Describe work or try “Replace clutch with street clutch; remove line 3”"></textarea></label>
    <p>Conversation stays with this estimate. Only selected lines go into the draft.</p>
    <button id="local">Local check only</button>
    ${info.provider === "local" ? "<p>Local lookup only. Enable a provider for AI chat and web research.</p>" : `<button id="sourceParts">Find supplier options</button><button class="primary" id="previewAI">Prepare estimate with ${esc(info.provider)}</button>`}
    <div id="approval"></div><p id="progress" role="status"></p>
    <div id="reviewLines"></div>
    ${notebook(state, info, esc)}`;
    wireNotes({ $, api, message, remembered });
    const chat = $("chat"),
      ask = $("ask"),
      approval = $("approval"),
      results = $("reviewLines"),
      progress = $("progress"),
      local = $("local"),
      preview = $("previewAI");
    chat.scrollTop = chat.scrollHeight;
    panel.scrollTop = 0;
    ask.focus({ preventScroll: true });
    let proposed = "", customized = false;
    const visible = () => chat.isConnected && !panel.hidden && valid();
    chat.onclick = async (event) => {
      const button = event.target.closest("[data-keep]");
      if (!button || !active(state)) return;
      const section = button.closest("details");
      const note = section.querySelector("[data-note]").value.trim();
      const key = section.querySelector("[data-bucket]").value;
      const target = panel.querySelector('[data-build="' + key + '"]');
      if (!note || target.value.split("\n").includes(note)) return message("Enter a new decision.");
      const next = [target.value, note].filter(Boolean).join("\n");
      if (next.length > target.maxLength)
        return message("Shorten this entry or edit the build decisions.");
      target.value = next;
      target.dispatchEvent(new Event("input", { bubbles: true }));
      section.open = false;
      target.closest("details").open = true;
      button.disabled = true;
      try {
        await flush();
        if (chat.isConnected) message("Build decision saved privately.");
      } catch (error) {
        message(error.message);
      } finally {
        button.disabled = false;
      }
    };
    const older = $("earlierTurns");
    let cursor = turns[0]?.cursor;
    older.onclick = async () => {
      older.disabled = true;
      try {
        const earlier = await api(path + "?before=" + cursor);
        if (!visible()) return;
        const height = chat.scrollHeight;
        chat.insertAdjacentHTML("afterbegin", earlier.map(renderTurn).join(""));
        chat.scrollTop += chat.scrollHeight - height;
        cursor = earlier[0]?.cursor;
        older.hidden = earlier.length < 20;
      } catch (error) {
        message(error.message);
      } finally {
        older.disabled = false;
      }
    };
    const question = () => $("sendBrief")?.value.trim() || ask.value.trim() || "Review the planned work and suggest missing items.";

    state.invalidate = () => {
      if (!chat.isConnected) return;
      if (preview) { preview.hidden = false; ask.closest("label").hidden = false; }
      approval.replaceChildren();
      results.replaceChildren();
      progress.textContent = "Draft changed. Ask again to refresh suggestions.";
    };
    if (preview)
      preview.onclick = () => {
        const context = (
          turns
            .filter((t) => t.provider === info.provider)
            .slice(-3)
            .map((t) => t.reviewed?.length ? t.shared : [t.shared, t.answer, ...t.questions].join("\n"))
            .join("\n") +
          "\n" +
          proposed
        ).slice(-3000);
        preview.hidden = true;
        ask.closest("label").hidden = true;
        approval.innerHTML = `<h3>Public technical request</h3><p>Review before sending. Keep identifiers, shop records and prices out. Web search may run. ${info.provider === "openai" ? "OpenAI may review matching inventory and approved history categories in a second call without web access." : ""}</p>
      <label>Vehicle<input id="sendVehicle" maxlength="160" value="${esc(doc.vehicle)}"></label>
      <label>Technical question<textarea rows="4" id="sendBrief" maxlength="1200">${esc([...new Set([doc.brief.trim(), question()].filter(Boolean))].join("\n"))}</textarea></label>
      <details><summary>Earlier public context and instructions</summary><label>Earlier public context<textarea id="sendContext" rows="3" maxlength="3000">${esc(context)}</textarea></label>
      <p>Public instructions · ${esc(info.guidance || "None")}</p></details>
      ${info.provider === "openai" ? '<label class="choice"><input type="checkbox" id="componentReview" checked>Allow component review · up to two calls total</label>' : ""}
      <button id="approve" class="primary">Send to ${esc(info.provider)} &amp; prepare proposal</button>`;
        $("approve").onclick = () => {
          const brief = $("sendBrief").value.trim(),
            vehicle = $("sendVehicle").value.trim();
          if (!vehicle || !brief || brief.length > 1200)
            return message(
              "Enter a vehicle and shorten the public question to 1200 characters or fewer.",
            );
          send({
            provider: info.provider,
            component_review: $("componentReview")?.checked ?? false,
            vehicle,
            brief,
            context: $("sendContext").value,
            guidance: info.guidance,
          });
        };
      };
    if (preview) {
      preview.click();
      $("sendBrief").value = doc.brief.trim();
      $("sendBrief").focus({ preventScroll: true });
    }
    if (preview)
      $("sourceParts").onclick = () => {
        if (preview.disabled) return;
        if (!$("sendBrief")) preview.click();
        const field = $("sendBrief");
        field.value =
          field.value +
          "\nSearch preferred suppliers first. Compare exact product listings, availability and shipping terms. Cite pages for current prices.";
        field.focus();
      };
    local.onclick = () => send(null);
    async function send(shared) {
      if (!chat.isConnected || !active(state)) return;
      const start = state.edits;
      local.disabled = ask.disabled = true;
      if (preview) preview.disabled = true;
      approval.inert = results.inert = true;
      try {
        await flush();
      } catch (err) {
        message(err.message);
        return;
      } finally {
        local.disabled = ask.disabled = approval.inert = results.inert = false;
        if (preview) preview.disabled = false;
      }
      if (!chat.isConnected || start !== state.edits || !active(state)) return;
      edits = start;
      generation = state.generation;
      if (customized && (
        results.querySelector("[data-choice]:checked") ||
        Array.from(results.querySelectorAll("select")).some((el) => el.value)
      )) {
        if (!confirm("A new reply replaces these selections. Continue without adding them?"))
          return;
      }
      const payload = { generation, message: question(), public: shared };
      local.disabled = ask.disabled = true;
      if (preview) preview.disabled = true;
      approval.inert = results.inert = true;
      progress.textContent = shared
        ? "Researching and checking local records…"
        : "Checking local records…";
      try {
        const result = await api(path, payload);
        if (!visible()) return;
        ask.value = "";
        turns.push(result.turn);
        chat.insertAdjacentHTML("beforeend", renderTurn(result.turn));
        chat.scrollTop = chat.scrollHeight;
        progress.textContent = "";
        if (shared && result.turn.provider !== "local")
          proposed = !result.turn.reviewed?.length && result.items.length
            ? "Previous public suggestions · " + result.items.map((l) => l.description).join(", ")
            : "";
        if (preview && result.turn.provider !== "local") {
          preview.onclick();
          $("sendBrief").value = "";
          if (shared) {
            $("sendVehicle").value = shared.vehicle;
            if ($("componentReview")) $("componentReview").checked = shared.component_review;
          }
          $("sendBrief").placeholder = "Continue this estimate or describe a correction";
        }
        const past = missing(result.comparisons, doc, result.items);
        const lines = [...result.items, ...result.catalogue];
        const choices = (items, offset) =>
          items.map((l, i) =>
            `<label class="choice"><input type="checkbox" data-choice="${offset + i}"><span><b>${esc(l.description)}</b>${esc([types[l.kind], l.code, l.optional ? "Optional" : "", result.reasons[offset + i] || "Local inventory", l.catalogue_id ? "Catalogue · " + money(l.unit_price) : "", l.concern].filter(Boolean).join(" · "))}</span></label>`
          ).join("");
        const details =
          result.checks.map((c) => `<p class="hint">${esc(c)}</p>`).join("") +
          result.pages.map((p) =>
            `<p><a href="api/references/${p.id}">Local reference · ${esc(p.label)} · page ${p.page}</a> · ${esc(p.excerpt)}</p>`
          ).join("") +
          jobs.references(result.comparisons, doc.lines) +
          choices(result.catalogue, result.items.length) + prompts(past);
        results.innerHTML =
          revisions.render(doc, result) +
          (result.items.length
            ? '<h3>Proposed additions</h3><p>Review the selected group. Confirm quantities, hours and application before export.</p><button id="requiredLines">Select required items</button>' + choices(result.items, 0)
            : "") +
          (details ? `<details ${result.turn.provider === "local" ? "open" : ""}><summary>Local checks · ${result.catalogue.length} inventory candidates · ${result.comparisons.length} approved jobs · ${result.pages.length} reference pages</summary>${details}</details>` : "") +
          (lines.length || past.length || result.changes.length || result.labour.length
            ? '<button class="primary" id="applyAI">Preview selected changes</button><div data-summary></div>'
            : "");
        customized = false;
        results.onchange = (event) => {
          customized = true;
          if (!event.target.closest("[data-summary]"))
            results.querySelector("[data-summary]")?.replaceChildren();
        };
        if ($("requiredLines"))
          $("requiredLines").onclick = () => {
            const seen = new Set(
              doc.lines.map((line) =>
                line.kind === "labour"
                  ? lineKey(line.description)
                  : lineKey(line.code || line.description),
              ),
            );
            const descriptions = new Set(doc.lines.map((l) => lineKey(l.description)));
            result.items.forEach((line, index) => {
              const key =
                line.kind === "labour"
                  ? lineKey(line.description)
                  : lineKey(line.code || line.description);
              if (!line.optional && !seen.has(key) && !descriptions.has(lineKey(line.description))) {
                descriptions.add(lineKey(line.description));
                results.querySelector('[data-choice="' + index + '"]').checked = true;
                seen.add(key);
              }
            });
            results.querySelector("[data-summary]").replaceChildren();
          };
        $("requiredLines")?.click();
        for (const select of results.querySelectorAll("[data-change]"))
          if (select.options.length === 2) select.selectedIndex = 1;
        if ($("applyAI"))
          $("applyAI").onclick = async () => {
            results.inert = approval.inert = local.disabled = ask.disabled = true;
            if (preview) preview.disabled = true;
            try {
              await revisions.review(results, doc, result, lines, past, visible, (after) =>
                apply(
                  state,
                  after,
                  generation,
                  result.comparisons.map(({ id, edition }) => ({ id, edition })),
                ),
              );
            } catch (err) {
              message(err.message);
            } finally {
              results.inert = approval.inert = local.disabled = ask.disabled = false;
              if (preview) preview.disabled = false;
            }
          };
      } catch (err) {
        if (visible()) progress.textContent = err.message;
      } finally {
        local.disabled = ask.disabled = approval.inert = results.inert = false;
        if (preview) preview.disabled = false;
      }
    }
  }
  return { open, settings };
}
