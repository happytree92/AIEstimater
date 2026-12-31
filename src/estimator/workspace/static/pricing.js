// Starting values from the shop settings. The server's pricing engine does all the arithmetic.

// Suggest the usual markup only for a part that has a cost but no price of its own.
export const startingMarkup = (line, settings, { cost, markup, price }) =>
  ["part", "material"].includes(line.kind) && !line.catalogue_id && cost && !markup && !price
    ? (settings.markup_percent ?? "")
    : markup;

// More labor is taxed like the labor on the estimate, or else as the shop usually does.
export function laborTaxed(lines, settings) {
  const here = new Set(lines.filter((line) => line?.kind === "labour").map((line) => line.taxable));
  return here.size === 1 ? [...here][0] : (settings.tax_labor ?? true);
}

// Copy the fee onto the estimate, so that changing the settings never alters it.
export const cardFee = (settings, byCard) =>
  byCard && settings.card_fee ? { ...settings.card_fee } : null;

// A fee line typed by hand would be charged on top of the calculated one.
export const feeTyped = (lines) =>
  lines.some((line) => line.kind === "fee" && /\bcard\b/i.test(line.description + " " + line.code));

// Blank means not set. Anything else must be a plain percentage, never silently dropped.
export function percentage(text) {
  const value = text.trim();
  if (value && !/^\d{1,3}(\.\d{1,4})?$/.test(value))
    throw Error("Enter the markup and card fee as percentages, such as 25 or 3.5.");
  return value || null;
}

export function feeSetting(text, base, taxable) {
  const percent = percentage(text);
  return Number(percent) ? { percent, base, taxable } : null;
}
