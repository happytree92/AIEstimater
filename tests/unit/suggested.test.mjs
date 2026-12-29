import assert from "node:assert/strict";
import test from "node:test";
import { stage } from "../../src/estimator/workspace/static/revisions.js";
import {
  counts,
  dropSetPrice,
  dropSuggested,
  linesApart,
  quantityOf,
  suggestedNote,
  waits,
} from "../../src/estimator/workspace/static/suggested.js";

const part = () => ({
  line_id: "L1",
  kind: "part",
  description: "Pilot bearing",
  code: "PB-77",
  quantity: null,
  unit_price: null,
  taxable: true,
  suggested: { quantity: "2", unit_price: "10.00", source: "Example job", jobs: 1 },
});
const other = () => ({ ...part(), line_id: "L2", description: "Flywheel" });
const change = (action, extra = {}) => {
  const doc = { needs_acceptance: true, lines: [part(), other()] };
  return stage(doc, [], [{ index: 0, action, ...extra }]);
};

test("a replaced line keeps nothing that was suggested for the old one", () => {
  const after = change("replace", { replacement: "Throwout bearing" });
  assert.equal(after.lines[0].description, "Throwout bearing");
  assert.ok(!after.lines[0].suggested);
});

test("a part that the customer supplies keeps no suggested price", () => {
  const after = change("supply");
  assert.equal(after.lines[0].kind, "customer_supplied");
  assert.ok(!after.lines[0].suggested?.unit_price);
});

test("other lines and the wait for a yes stay as they were", () => {
  const after = change("replace", { replacement: "Throwout bearing" });
  assert.deepEqual(after.lines[1], other());
  assert.equal(after.needs_acceptance, true);
});

test("the owner's own value replaces only the suggested one it is for", () => {
  const line = part();
  dropSuggested(line, "unit_price");
  assert.equal(line.suggested.unit_price, null);
  assert.equal(quantityOf(line), "2");
  dropSuggested(line, "quantity");
  assert.ok(!("suggested" in line), "nothing is left to accept");
  assert.equal(quantityOf(line), null);
  dropSuggested(line, "quantity");
});

test("each line says what is suggested and where it comes from", () => {
  assert.equal(suggestedNote(part()), "Suggested from Example job · Quantity suggested");
  const hours = { quantity: "11", unit_price: null, source: "Example job", jobs: 3 };
  const labor = { kind: "labour", suggested: hours };
  assert.equal(suggestedNote(labor), "Suggested from Example job (3 jobs agree)");
  hours.differs = "2014, not 2016";
  assert.match(suggestedNote(labor), /Example job \(2014, not 2016; 3 jobs agree\)$/);
  const picked = { kind: "part", suggested: { quantity: "2", source: "", jobs: 0 } };
  assert.equal(suggestedNote(picked), "Quantity suggested");
  assert.equal(suggestedNote({ kind: "part" }), "");
});

test("the page asks for a yes while anything waits for one", () => {
  const settled = { lines: [{ line_id: "L1" }] };
  assert.equal(waits(settled), false);
  assert.equal(waits({ ...settled, needs_acceptance: true }), true);
  assert.equal(waits({ lines: [part()] }), true);
});

test("the price of a whole set goes away when the line is for more than one", () => {
  const line = (values) => ({ ...part(), one_set: true, ...values });
  for (const quantity of ["1", "1.0", null])
    assert.equal(dropSetPrice(line({ quantity, suggested: undefined })), false);
  assert.equal(dropSetPrice({ ...part(), quantity: "8" }), false, "the price of each");

  const open = line({ quantity: "8", suggested: { quantity: null, unit_price: "96.00" } });
  assert.equal(dropSetPrice(open), true);
  assert.ok(!("suggested" in open));

  const accepted = { quantity: "8", unit_price: "96.00", suggested: undefined };
  const said = line({ ...accepted, source: "Last charged on Example job" });
  assert.equal(dropSetPrice(said), true, "a yes doesn't make it the price of each");
  assert.equal(said.unit_price, null);
  assert.equal(dropSetPrice(said), false);

  const typed = line(accepted);
  dropSetPrice(typed);
  assert.equal(typed.unit_price, "96.00", "the owner's own price stays");
});

test("an if-needed line stands apart from the total, also without a price", () => {
  const lines = [
    { kind: "part", description: "Kit" },
    { kind: "service", description: "Flywheel", if_needed: {} },
    { kind: "part", description: "Seal", if_needed: { words: "if needed" } },
    { kind: "customer_supplied", description: "Belt", if_needed: {} },
  ];
  assert.deepEqual(lines.map(counts), [true, false, false, true]);
  const priced = [{ amount: "450.00" }, { amount: "85.00" }, null, { amount: "0.00" }];
  assert.deepEqual(linesApart(lines, priced), [
    { number: 2, name: "Flywheel", amount: "85.00" },
    { number: 3, name: "Seal", amount: null },
  ]);
  assert.equal(linesApart(lines, undefined)[0].amount, null, "while the prices are checked");
});

test("a revised line keeps the mark, unless the customer supplies the part", () => {
  const doc = { lines: [{ ...part(), if_needed: {} }] };
  const [replaced] = stage(doc, [], [{ index: 0, action: "replace", replacement: "Seal" }]).lines;
  assert.ok(replaced.if_needed);
  const [supplied] = stage(doc, [], [{ index: 0, action: "supply" }]).lines;
  assert.ok(!("if_needed" in supplied));
});
