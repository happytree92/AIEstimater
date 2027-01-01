// Delete a customer for good, see removal.py. Everything from the server goes in as text.

const counted = (count, one, more) => count + " " + (count === 1 ? one : more);

// What the server found, in plain words. Empty if nothing is saved.
export function foundParts({ quotes, mentions = [], pdfs, pairs, invoices, messages }) {
  const numbers = (items) => " (" + items.map((item) => "#" + item).join(", ") + ")";
  return [
    quotes.length &&
      counted(quotes.length, "quote", "quotes") + numbers(quotes) + " will lose the name, address and notes. The lines and prices stay.",
    mentions.length &&
      counted(mentions.length, "quote", "quotes") + numbers(mentions) + " of another customer will lose this name where it is mentioned. Their own details and PDFs stay.",
    pdfs && counted(pdfs, "finished PDF", "finished PDFs") + " will be deleted.",
    pairs.length &&
      counted(pairs.length, "invoice pair", "invoice pairs") + numbers(pairs) + " will be deleted, and no longer guide new quotes.",
    invoices.length &&
      counted(invoices.length, "saved invoice names", "saved invoices name") + " this customer and will be deleted: " + invoices.join(", ") + ".",
    messages && counted(messages, "saved AI message", "saved AI messages") + " will be deleted.",
  ].filter(Boolean);
}

export function warnings({ unread, others = [], whole_name: whole }) {
  return [
    !whole &&
      "This name is a single word, so PDFs and saved invoices weren't searched for it. Check those yourself.",
    others.length && "These are other customers, and everything of theirs stays: " + others.join(", ") + ".",
    unread.length &&
      "These pairs have a PDF that can't be searched. Check them yourself: " + unread.map((id) => "#" + id).join(", ") + ".",
    "This can't be undone. Older backups and your QuickBooks files still have these details, and the chat window keeps its own chats: delete those there.",
  ].filter(Boolean);
}

export function customerRemoval({ api, show, message }) {
  const withErrors = (made, action) => {
    made.onclick = async () => {
      made.disabled = true;
      try {
        await action();
      } catch (error) {
        message(error.message);
      } finally {
        made.disabled = false;
      }
    };
  };
  const $ = (id) => document.getElementById(id);
  const paragraph = (text, className = "") => Object.assign(document.createElement("p"), { textContent: text, className });
  const button = (text, className, action) => {
    const made = Object.assign(document.createElement("button"), { textContent: text, className });
    withErrors(made, action);
    return made;
  };

  async function look(name) {
    const box = $("customerFound");
    const found = await api("customers/saved", { name });
    if (!box.isConnected) return;
    const parts = foundParts(found);
    if (!parts.length) {
      box.replaceChildren(paragraph("Nothing is saved about “" + name + "”."));
      return;
    }
    const sure = Object.assign(document.createElement("input"), { type: "checkbox", id: "sureToDelete" });
    const label = Object.assign(document.createElement("label"), { className: "choice" });
    label.append(sure, "Delete all of this for good.");
    const go = button("Delete " + name, "danger", async () => {
      if (!sure.checked) throw Error("Tick the box first. This can't be undone.");
      await api("customers/delete", { name, check: found.check });
      if (!box.isConnected) return;
      $("customerName").value = "";
      const done = paragraph("“" + name + "” is deleted.");
      done.tabIndex = -1;
      box.replaceChildren(done);
      done.focus();
    });
    const title = Object.assign(document.createElement("h3"), { textContent: name });
    box.replaceChildren(
      title,
      ...parts.map((text) => paragraph(text)),
      ...warnings(found).map((text) => paragraph(text, "hint")),
      label,
      go,
    );
  }

  return function open() {
    show(
      "Delete a customer",
      `<p>Find the customer, look at what is saved, then delete it.</p>
      <label>Customer's name<input id="customerName" maxlength="160" autocomplete="off"></label>
      <button class="plain" id="findCustomer">Find</button><div id="customerFound" aria-live="polite"></div>`,
    );
    withErrors($("findCustomer"), async () => {
      const name = $("customerName").value.trim();
      if (name.length < 2) throw Error("Type the name first.");
      const box = $("customerFound");
      const rows = await api("customers", { query: name });
      if (!box.isConnected) return;
      const names = rows.map((row) => row.name);
      // The name may stand only in an invoice.
      if (!names.some((known) => known.toLowerCase() === name.toLowerCase())) names.push(name);
      if (names.length === 1) return look(names[0]);
      box.replaceChildren(paragraph("Which one?"), ...names.map((known) => button(known, "result", () => look(known))));
    });
  };
}
