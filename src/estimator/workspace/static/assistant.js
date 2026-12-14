export function assistantTools({
  $,
  esc,
  api,
  show,
  message,
  money,
  types,
  missing,
  prompts,
  jobs,
  apply,
  active,
}) {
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
    return `<article>${t.shared ? `<b>Private note</b> · ${esc(t.message)}<p><b>Sent question</b> · ${esc(t.shared)}</p>` : `<b>You</b> · ${esc(t.message)}`}<p><b>${esc(t.provider)}</b> · ${esc(t.answer)}</p>
    ${t.questions.map((q) => `<p>${esc(q)}</p>`).join("")}
    ${t.sources.map((s) => `<a target="_blank" rel="noreferrer" href="${esc(s)}">${esc(s)}</a>`).join(" ") || (t.provider === "local" ? "" : "<p>No web citations returned. Verify fitment independently.</p>")}</article>`;
  }
  async function open(state) {
    const doc = state.document,
      path = "estimates/" + state.id + "/conversation",
      edits = state.edits,
      generation = state.generation;
    const [info, turns] = await Promise.all([api("assistant"), api(path)]);
    const valid = () => active(state) && state.edits === edits && state.generation === generation;
    if (!valid()) throw Error("Draft changed. Reopen the assistant.");
    show(
      "Estimating assistant",
      `<div id="chat">${turns.map(renderTurn).join("")}</div>
    <label>What are we building or checking?<textarea maxlength="1200" id="ask" rows="3" placeholder="Describe the build, correct an assumption or ask what is missing…"></textarea></label>
    <p>Conversation stays with this estimate. Only selected lines go into the draft.</p>
    <button id="local">Check draft &amp; shop records</button>
    ${info.provider === "local" ? "<p>Local lookup only. Enable a provider for AI chat and web research.</p>" : `<button class="primary" id="previewAI">Ask ${esc(info.provider)} · preview</button>`}
    <div id="approval"></div><p id="progress" role="status"></p>
    ${info.knowledge ? `<h3>Shop checklist</h3><p class="internal">${esc(info.knowledge)}</p>` : ""}
    <div id="results"></div>`,
    );
    const chat = $("chat"),
      ask = $("ask"),
      approval = $("approval"),
      results = $("results"),
      progress = $("progress"),
      local = $("local"),
      preview = $("previewAI");
    chat.scrollTop = chat.scrollHeight;
    ask.focus();
    const visible = () => chat.isConnected && $("modal").open && valid();
    const question = () => ask.value.trim() || "Review the planned work and suggest missing items.";
    ask.oninput = () => approval.replaceChildren();
    if (preview)
      preview.onclick = () => {
        const context = turns
          .filter((t) => t.provider === info.provider)
          .slice(-3)
          .map((t) => [t.shared, t.answer, ...t.questions].join("\n"))
          .join("\n")
          .slice(-3000);
        approval.innerHTML = `<h3>Public technical request</h3><p>Check every field. Remove private details, VINs and shop data. The provider may use web search. Standard automotive instructions also apply.</p>
      <label>Vehicle<input id="sendVehicle" maxlength="160" value="${esc(doc.vehicle)}"></label>
      <label>Technical question<textarea rows="4" id="sendBrief" maxlength="1200">${esc([doc.brief, question()].filter(Boolean).join("\n"))}</textarea></label>
      <label>Earlier public context<textarea id="sendContext" rows="3" maxlength="3000">${esc(context)}</textarea></label>
      <p>Public instructions · ${esc(info.guidance || "None")}</p>
      <button id="approve" class="primary">Send to ${esc(info.provider)}</button>`;
        $("approve").onclick = () => {
          const brief = $("sendBrief").value.trim(),
            vehicle = $("sendVehicle").value.trim();
          if (!vehicle || !brief || brief.length > 1200)
            return message(
              "Enter a vehicle and shorten the public question to 1200 characters or fewer.",
            );
          send({
            provider: info.provider,
            vehicle,
            brief,
            context: $("sendContext").value,
            guidance: info.guidance,
          });
        };
      };
    local.onclick = () => send(null);
    async function send(shared) {
      if (!visible()) return message("Reopen the assistant for this draft.");
      if (
        results.querySelector("[data-choice]:checked") ||
        Array.from(results.querySelectorAll("[data-past]")).some((el) => el.value)
      ) {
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
        approval.replaceChildren();
        ask.value = "";
        turns.push(result.turn);
        chat.insertAdjacentHTML("beforeend", renderTurn(result.turn));
        chat.scrollTop = chat.scrollHeight;
        progress.textContent = "";
        const past = missing(result.comparisons, doc, result.items);
        const lines = [...result.items, ...result.catalogue];
        results.innerHTML =
          result.checks.map((c) => `<p class="hint">${esc(c)}</p>`).join("") +
          result.pages
            .map(
              (p) =>
                `<p><a href="api/references/${p.id}">${esc(p.label)} · page ${p.page}</a> · ${esc(p.excerpt)}</p>`,
            )
            .join("") +
          jobs.references(result.comparisons, doc.lines) +
          (lines.length
            ? "<h3>Suggested additions</h3><p>Confirm fitment, quantities, current prices and tax. Select only what applies.</p>"
            : "") +
          lines
            .map(
              (l, i) =>
                `<label class="choice"><input type="checkbox" data-choice="${i}"><span><b>${esc(l.description)}</b>${esc([types[l.kind], l.code, l.optional ? "Optional" : "", l.concern, i >= result.items.length ? "Inventory candidate" : "Research", l.catalogue_id ? "Catalogue · " + money(l.unit_price) : ""].filter(Boolean).join(" · "))}</span></label>`,
            )
            .join("") +
          prompts(past) +
          (lines.length || past.length
            ? '<button class="primary" id="applyAI">Add selected to draft</button>'
            : "");
        if ($("applyAI"))
          $("applyAI").onclick = async () => {
            const selected = Array.from(
              results.querySelectorAll("[data-choice]:checked"),
              (el) => lines[el.dataset.choice],
            );
            for (const el of results.querySelectorAll("[data-past]"))
              if (el.value)
                selected.push({ kind: el.value, description: past[el.dataset.past].description });
            if (!selected.length) return message("Select items to add.");
            if (selected.length + doc.lines.length > 500)
              return message("Draft limit is 500 lines.");
            try {
              approval.inert = results.inert = local.disabled = ask.disabled = true;
              if (preview) preview.disabled = true;
              const saved = await api("estimates/" + state.id);
              if (!visible()) return;
              if (saved.generation !== generation)
                return message("Draft changed elsewhere. Reload before applying.");
              const used = new Set(doc.lines.map(key));
              for (const l of selected) {
                if (
                  used.has(key(l)) &&
                  !confirm("Possible duplicate · " + l.description + ". Add anyway?")
                )
                  return;
                used.add(key(l));
              }
              apply(selected);
            } catch (err) {
              if (visible()) message(err.message);
            } finally {
              approval.inert = results.inert = local.disabled = ask.disabled = false;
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
  function key(line) {
    return (line.code || line.description).trim().toLowerCase();
  }
  return { open, settings };
}
