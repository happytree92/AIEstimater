// Private sources use same-origin requests. No PDF text is sent for model research.
export function library({ api, show, message, esc, read, field }) {
  const $ = (id) => document.getElementById(id);
  function upload() {
    show(
      "Add technical reference",
      "<p>Choose a PDF you can use in this shop. Up to 20 pages and 5 MB. Search runs locally. Images require manual review.</p>" +
        field("refLabel", "Title and edition", "", "Manual or supplier bulletin", 100) +
        '<label>Technical PDF<input type="file" accept=".pdf" id="refFile"></label><p id="refSummary"></p><button class="primary" id="refSave">Check PDF</button>',
    );
    const file = $("refFile"),
      label = $("refLabel"),
      save = $("refSave");
    let checked = false;
    file.onchange = label.oninput = () => {
      checked = false;
      save.textContent = "Check PDF";
      $("refSummary").textContent = "";
    };
    save.onclick = async () => {
      if (!label.value.trim()) return message("Enter a title.");
      save.disabled = file.disabled = label.disabled = true;
      try {
        const data = await api("references", {
          label: label.value,
          pdf: await read(file.files[0]),
          confirm: checked,
        });
        if (!save.isConnected || !$("modal").open) return;
        if (checked) {
          $("modal").close();
          message("Technical reference saved. Search it from line details.");
          return;
        }
        $("refSummary").textContent =
          data.searchable +
          " of " +
          data.count +
          " pages have text. Confirm to keep this PDF in the private library.";
        checked = true;
        save.textContent = "Confirm upload";
      } catch (error) {
        message(error.message);
      } finally {
        save.disabled = file.disabled = label.disabled = false;
      }
    };
  }
  function bind() {
    const input = $("refQuery"),
      box = $("refHits"),
      button = $("refSearch");
    let seq = 0;
    input.oninput = () => {
      seq++;
      box.replaceChildren();
    };
    button.onclick = async () => {
      const request = ++seq;
      button.disabled = true;
      try {
        const rows = await api("references/search", { query: input.value });
        if (request !== seq || !box.isConnected || !$("modal").open) return;
        box.innerHTML =
          rows
            .map(
              (r, i) =>
                '<div class="ref-hit"><b>' +
                esc(r.label) +
                " · p. " +
                r.page +
                "</b><p>" +
                esc(r.excerpt || "No searchable text. Check the PDF.") +
                '</p><button class="text" data-cite="' +
                i +
                '">Use this page</button> · <a target="_blank" rel="noopener" href="api/references/' +
                r.id +
                '">Open PDF</a></div>',
            )
            .join("") || "<p>No matching pages. Try the document title or part number.</p>";
        box.onclick = (e) => {
          const button = e.target.closest("[data-cite]");
          if (!button) return;
          const row = rows[button.dataset.cite];
          const cite = "#" + row.id + " · " + row.label + " · p. " + row.page;
          if ($("reference").value !== cite) {
            $("reference").value = cite;
            $("reference").dispatchEvent(new Event("input"));
          }
          box.replaceChildren();
          $("expected").focus();
        };
      } catch (error) {
        message(error.message);
      } finally {
        button.disabled = false;
      }
    };
  }
  return { upload, bind };
}
