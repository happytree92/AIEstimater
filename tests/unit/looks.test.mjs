import assert from "node:assert/strict";
import test from "node:test";
import { daysOf, fitted } from "../../src/estimator/workspace/static/looks.js";

test("a logo is made smaller to fit, and never larger", () => {
  assert.deepEqual(fitted(1200, 300), [600, 150]);
  assert.deepEqual(fitted(480, 480), [240, 240]);
  assert.deepEqual(fitted(100, 50), [100, 50]);
  assert.deepEqual(fitted(6000, 2), [600, 1]);
});

test("the days are a whole number from 1 to 365, or nothing", () => {
  assert.equal(daysOf(" 30 "), 30);
  assert.equal(daysOf(""), null);
  for (const wrong of ["0", "366", "a month", "1.5", "-3"]) assert.throws(() => daysOf(wrong));
});
