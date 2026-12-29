// Likely values that nobody accepted yet. The server decides what counts, see documents.py.

// Whether the PDF waits for the owner to accept the quote.
export const waits = (doc) => !!doc.needs_acceptance || doc.lines.some((line) => line.suggested);

// Whether the line is in the total. An "if needed" line has a price and is counted nowhere.
export const counts = (line) => !line.if_needed || line.kind === "customer_supplied";

// The "if needed" lines with their amounts, to show apart from the total.
export const linesApart = (lines, priced) =>
  lines.flatMap((line, i) =>
    counts(line) ? [] : [{ number: i + 1, name: line.description, amount: priced?.[i]?.amount ?? null }],
  );

export const quantityOf = (line) => line.quantity ?? line.suggested?.quantity ?? null;

// The owner's own value replaces a suggested one for good, also if they clear it again.
export function dropSuggested(line, key) {
  if (!line.suggested) return;
  line.suggested = { ...line.suggested, [key]: null };
  if (line.suggested.quantity == null && line.suggested.unit_price == null) delete line.suggested;
}

// The price of a whole set is not the price of each, also after a yes. The server does the same.
export function dropSetPrice(line) {
  const count = quantityOf(line);
  if (!line.one_set || count == null || Number(count) === 1) return false;
  dropSuggested(line, "unit_price");
  // A price that the owner typed has no such source, and stays.
  if (line.source?.startsWith("Last charged on")) {
    line.unit_price = null;
    delete line.source;
  }
  delete line.one_set;
  return true;
}

export function suggestedNote({ kind, suggested }) {
  if (!suggested) return "";
  const { quantity, unit_price, source, jobs, differs } = suggested;
  const notes = [];
  if (unit_price != null || kind === "labour") {
    const about = [differs, jobs > 1 ? jobs + " jobs agree" : ""].filter(Boolean).join("; ");
    notes.push("Suggested" + (source ? " from " + source : "") + (about ? ` (${about})` : ""));
  }
  if (quantity != null && kind !== "labour") notes.push("Quantity suggested");
  return notes.join(" · ");
}
