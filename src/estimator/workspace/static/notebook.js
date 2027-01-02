const fields = {
  purpose: "Intended use",
  installed: "Already installed",
  supplied: "Customer supplied",
  include: "Include",
  exclude: "Exclude",
  pending: "Open questions",
};
// The chat looks things up with OpenAI only. Another saved choice stays until the box is changed.
const looksUp = (provider) => ["auto", "openai"].includes(provider);
export const lookUpSetting = (provider, ticked) =>
  ticked === looksUp(provider) ? provider : ticked ? "auto" : "local";

export function noteSettings(p, info, esc) {
  return `<h3>Web look-ups in the chat</h3>
    <label class="choice"><input type="checkbox" id="lookUp" ${looksUp(p.provider) ? "checked" : ""}>The chat may look up a job on the web · needs an OpenAI key</label>
    <label>Look-ups a month · UTC<input id="cap" type="number" min="0" max="10000" value="${esc(p.monthly_calls)}"></label>
    <p>${esc(info.used)} used this month · ${esc(info.tokens)} reported input and output tokens</p>
    <h3>Shop checklist</h3>
    <label>Private · shown before a PDF made here<textarea id="knowledge" maxlength="1200" rows="3">${esc(p.knowledge)}</textarea></label>
    ${info.history.length ? `<label>Load a previous checklist · save to restore<select id="restore"><option value="">Choose previous version</option>${info.history.map((h, i) => `<option value="${i}">Before ${new Date(h.saved).toLocaleString()}</option>`).join("")}</select></label>` : ""}`;
}

export function notebook(decisions, knowledge, esc) {
  return `<div class="section-title"><h2>Build notes</h2><button data-act="hideNotes">Close</button></div>
  <details open><summary>Build decisions · private</summary>
  <p>Use commas between components. The app checks supplied and excluded items before a PDF made here. The chat doesn't show these notes.</p>
  ${Object.entries(fields)
    .map(
      ([key, label]) =>
        `<label>${label}<textarea data-build="${key}" rows="2" maxlength="${key === "purpose" ? 160 : 1200}">${esc(decisions?.[key])}</textarea></label>`,
    )
    .join("")}</details>
  <details ${knowledge ? "open" : ""}><summary>Shop checklist · private</summary>
    <p id="shopNotes" class="internal">${esc(knowledge)}</p>
    <label>Remember for future estimates<input id="noteText" maxlength="300"></label>
    <select aria-label="Scope" id="noteScope"><option value="preference">Preference</option><option value="rule">Standing rule</option></select>
    <button id="remember">Confirm shop note</button>
  </details>
  <details><summary>Compare supplier quotes · private</summary>
    <p>Check product pages for the same part. Enter verified prices and shipping below. Use zero for free shipping.</p>
    ${[1, 2, 3]
      .map(
        (i) => `<fieldset data-offer><legend>Supplier ${i}</legend>
    <input placeholder="Supplier" aria-label="Supplier ${i}" maxlength="80">
    <div class="pair"><input placeholder="Price" aria-label="Price ${i}" inputmode="decimal">
    <input placeholder="Shipping" aria-label="Shipping ${i}" inputmode="decimal"></div>
    <input placeholder="Availability and date" aria-label="Availability ${i}" maxlength="160"></fieldset>`,
      )
      .join("")}
    <button id="compareOffers">Compare delivered costs</button><p id="costs"></p>
  </details>`;
}

export function wireNotes({ $, api, message, remembered }) {
  const notes = $("shopNotes"),
    note = $("noteText"),
    save = $("remember"),
    costs = $("costs");
  save.onclick = async () => {
    const text = note.value.trim(),
      scope = $("noteScope").value;
    if (!text || !confirm("Save this private " + scope + " for every estimate?\n" + text)) return;
    save.disabled = true;
    try {
      const data = await api("remember", { scope, note: text });
      notes.textContent = data.knowledge;
      remembered(data.knowledge);
      if (note.value.trim() === text) note.value = "";
    } catch (err) {
      message(err.message);
    } finally {
      save.disabled = false;
    }
  };
  const compare = $("compareOffers");
  let version = 0;
  compare.parentElement.oninput = () => {
    version++;
    costs.textContent = "";
  };
  compare.onclick = async () => {
    const seq = ++version;
    const offers = Array.from(compare.parentElement.querySelectorAll("[data-offer]"), (row) => {
      const [supplier, price, shipping, availability] = Array.from(
        row.querySelectorAll("input"),
        (el) => el.value.trim(),
      );
      return { supplier, price, shipping: shipping || null, availability };
    }).filter((row) => Object.values(row).some(Boolean));
    try {
      const rows = await api("offers", { offers });
      if (seq === version)
        costs.textContent = rows
          .map(
            (r) =>
              r.supplier +
              " · " +
              (r.delivered === null ? "Shipping missing" : "$" + r.delivered) +
              " " +
              r.availability,
          )
          .join("\n");
    } catch {
      if (seq === version) costs.textContent = "Enter a name and valid price for each supplier.";
    }
  };
}
