import { loadTemplate } from "../../src/estimator/workspace/static/assembly.js";
import assert from "node:assert/strict";
import test from "node:test";
import { draftNames, lineKey } from "../../src/estimator/workspace/static/history.js";

test("compact minus signs survive draft checklist comparisons", () => {
  assert.notEqual(lineKey("Wheel ET 35"), lineKey("Wheel ET-35"));
  assert.notEqual(lineKey("Camber 2"), lineKey("Camber-2"));
  assert.equal(lineKey(" KIT-123 "), lineKey("kit  123"));
});

test("quantity hints find a draft line by either name", () => {
  const line = { code: "Belt", description: "Drive  belt" };
  assert.deepEqual(draftNames(line), ["drive belt", "belt: drive belt"]);
  assert.equal(draftNames({ description: "Hose" })[0], "hose");
});

test("history failure preserves the template while a failed revision stops reuse", async () => {
  const doc = { brief: "", vehicle: "Example" };
  const row = { estimate_id: 1, revision: 2, brief: "Install intake" };
  const lines = [{ description: "Filter" }];
  const api = async (path) => {
    if (path === "templates/1/2") return lines;
    throw Error("Unavailable");
  };
  const result = await loadTemplate(api, doc, row);
  assert.equal(result.lines, lines);
  assert.deepEqual(result.similar, []);
  assert.match(result.warning, /History unavailable/);
  await assert.rejects(loadTemplate(api, doc, { ...row, revision: 3 }), /Unavailable/);
});

test("template history checks name the draft vehicle", async () => {
  const sent = [];
  const api = async (path, body) => {
    if (path === "checks") sent.push(body);
    return [];
  };
  const doc = { brief: "Fit hose", vehicle: "Demo coupe" };
  await loadTemplate(api, doc, { estimate_id: 1, revision: 2, brief: "" });
  assert.deepEqual(sent, [
    { query: "Demo coupe Fit hose", scope: "Fit hose", vehicle: "Demo coupe" },
  ]);
});

import { stage } from "../../src/estimator/workspace/static/revisions.js";

test("grouped changes leave the source intact and clear invalid prices", () => {
  const line = {
    kind: "part",
    code: "KIT1",
    description: "Original",
    line_id: "a",
    quantity: "2",
    unit_price: "8",
    unit_cost: "3",
    decision: {},
    expected_code: "KIT1",
  };
  const doc = { lines: [line, { ...line, line_id: "b" }, { ...line, line_id: "c" }] };
  const updated = stage(
    doc,
    [],
    [
      { index: 0, action: "supply" },
      { index: 1, action: "remove" },
      { index: 2, action: "replace", replacement: "Cooling kit" },
    ],
  );
  assert.equal(doc.lines.length, 3);
  assert.equal(line.unit_price, "8");
  assert.equal(updated.lines.length, 2);
  assert.equal(updated.lines[0].kind, "customer_supplied");
  assert.equal(updated.lines[1].description, "Cooling kit");
  assert.equal(updated.lines[1].code, "");
  assert.equal(updated.lines[1].expected_code, "KIT1");
  for (const item of updated.lines) {
    assert.equal(item.unit_price, null);
    assert.equal(item.unit_cost, null);
    assert.equal(item.decision, null);
  }
  assert.throws(() =>
    stage(
      doc,
      [],
      [
        { index: 0, action: "remove" },
        { index: 0, action: "supply" },
      ],
    ),
  );
  assert.throws(() => stage(doc, [], [{ index: 0, action: "hours", hours: "5" }]));
});

test("confirmed hours update the matched draft task without adding a line", () => {
  const task = { kind: "labour", description: "Fit hose KIT 123", quantity: "4" };
  assert.equal(lineKey(task.description), lineKey("Fit  hose kit-123"));
  const next = stage({ lines: [task] }, [], [{ action: "hours", index: 0, hours: "10" }]);
  assert.equal(next.lines.length, 1);
  assert.equal(next.lines[0].quantity, "10");
  assert.equal(next.lines[0].hours_confirmed, true);
  assert.equal(task.quantity, "4");
});
