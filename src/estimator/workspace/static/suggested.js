// Likely values that nobody accepted yet. The server decides what counts, see documents.py.

// Whether the PDF waits for the owner to accept the quote.
export const waits = (doc) => !!doc.needs_acceptance || doc.lines.some((line) => line.suggested);

// Why the PDF waits, beside the button. `total` is null until the quote is finished, and `inDoubt`
// has the numbers of the lines that may not fit. The server takes no yes while there are any.
export function acceptNote(total, inDoubt) {
  if (!total) return "No PDF yet. Finish the quote first. “Before export” says what is missing.";
  if (inDoubt.length) {
    const lines = (inDoubt.length > 1 ? "lines " : "line ") + inDoubt.join(", ");
    return `No PDF yet. Check that the part on ${lines} fits, under Details. Then accept this quote.`;
  }
  return total.suggested
    ? "No PDF yet. Check the lines marked “Suggested”, then accept this quote."
    : "No PDF yet. Check this quote, then accept it.";
}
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

// When the vehicle is another, the server takes off the part numbers of a job list, and the prices
// that came with them. The same line objects change, because a window may have one open.
export function takeBack(lines, saved) {
  const found = new Map(saved.map((line) => [line.line_id, line]));
  let changed = false;
  for (const line of lines) {
    const now = found.get(line.line_id);
    if (!line.listed || line.listed.cleared || !now?.listed?.cleared) continue;
    for (const key of Object.keys(line)) delete line[key];
    Object.assign(line, now);
    changed = true;
  }
  return changed;
}

// What the line should say after a window: the fields that were changed in it, and for the others
// what the line says now, not what the window showed when it opened.
export const onlyTouched = (opened, now, line) =>
  Object.fromEntries(
    Object.keys(opened).map((key) => [
      key,
      now[key] === opened[key] ? (line[key] ?? "") : now[key],
    ]),
  );

// A copy is a new offer, often for another car or customer. The yes to the old one isn't for it.
export function copyOf(doc) {
  const copy = structuredClone(doc);
  for (const line of copy.lines) line.decision = null;
  copy.needs_acceptance = true;
  return copy;
}
