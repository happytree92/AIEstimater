// Rows that the server read on a page of repair information (workspace/repair_page.py).
import { dropSuggested } from "./suggested.js";

export const chosenRows = (box) =>
  [...box.querySelectorAll("input:checked")].map((input) => Number(input.value));

// What the server needs to know of the quote. No customer and no price.
export const pageQuestion = (pdf, { car, lines }, chosen) => ({
  pdf,
  car,
  chosen,
  lines: lines.map(({ line_id, kind, description, code, quantity }) => ({
    line_id,
    kind,
    description: description.trim(),
    code: (code || "").trim(),
    counted: quantity != null && quantity !== "",
  })),
});

// What stands below the name of a row, in plain words.
export function rowNotes(row, rows) {
  const notes = [];
  if (row.hours != null) notes.push(row.hours + " hr");
  if (row.quantity != null) notes.push(row.quantity + (row.unit ? " " + row.unit : " needed"));
  if (row.code) notes.push(row.code);
  if (row.new_each_time) notes.push("use new ones");
  if (row.includes.length) notes.push("includes " + row.includes.join(", "));
  if (row.blocked) return [...notes, row.blocked];
  if (row.included_in.length)
    notes.push("already included in " + row.included_in.map((i) => rows[i].name).join(", "));
  if (row.line) notes.push("fills in line " + row.line);
  return notes;
}

// On a line that the quote has, or as a new one. The values come from the server as they are.
export function writeChanges(lines, changes, add) {
  for (const { line_id, kind, values } of changes) {
    const line = lines.find((one) => one.line_id === line_id);
    if (!line) {
      add(kind, values);
      continue;
    }
    Object.assign(line, values);
    if (values.quantity != null) {
      dropSuggested(line, "quantity");
      delete line.held;
      delete line.said;
    }
  }
}
