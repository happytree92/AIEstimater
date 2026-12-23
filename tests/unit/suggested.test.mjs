import assert from "node:assert/strict";
import test from "node:test";
import { stage } from "../../src/estimator/workspace/static/revisions.js";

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
