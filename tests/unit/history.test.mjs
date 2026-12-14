import assert from "node:assert/strict";
import test from "node:test";
import { lineKey } from "../../src/estimator/workspace/static/history.js";

test("compact minus signs survive draft checklist comparisons", () => {
  assert.notEqual(lineKey("Wheel ET 35"), lineKey("Wheel ET-35"));
  assert.notEqual(lineKey("Camber 2"), lineKey("Camber-2"));
  assert.equal(lineKey(" KIT-123 "), lineKey("kit  123"));
});
