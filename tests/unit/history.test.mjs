import { loadTemplate } from "../../src/estimator/workspace/static/assembly.js";
import assert from "node:assert/strict";
import test from "node:test";
import { lineKey } from "../../src/estimator/workspace/static/history.js";

test("compact minus signs survive draft checklist comparisons", () => {
  assert.notEqual(lineKey("Wheel ET 35"), lineKey("Wheel ET-35"));
  assert.notEqual(lineKey("Camber 2"), lineKey("Camber-2"));
  assert.equal(lineKey(" KIT-123 "), lineKey("kit  123"));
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
