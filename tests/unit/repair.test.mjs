import assert from "node:assert/strict";
import test from "node:test";
import { pageQuestion, rowNotes, writeChanges } from "../../src/estimator/workspace/static/repair.js";

const row = { hours: null, quantity: null, unit: "", code: "", new_each_time: false, includes: [], included_in: [], blocked: "", line: null };

test("a row of a repair page says what it holds and what it does", () => {
  const clutch = { ...row, name: "Clutch, replace", hours: "4.6", includes: ["bleed clutch"], line: 2 };
  assert.deepEqual(rowNotes(clutch, []), ["4.6 hr", "includes bleed clutch", "fills in line 2"]);
  const bleed = { ...row, hours: "0.5", included_in: [0] };
  assert.deepEqual(rowNotes(bleed, [clutch]), ["0.5 hr", "already included in Clutch, replace"]);
  const bolts = { ...row, quantity: "8", code: "QVX-1", new_each_time: true };
  assert.deepEqual(rowNotes(bolts, []), ["8 needed", "QVX-1", "use new ones"]);
});

test("the server hears about no customer and no price", () => {
  const line = { line_id: "a", kind: "part", description: " Disc ", quantity: "1", unit_price: "9", code: "" };
  const asked = pageQuestion("pdf", { customer: "Pat Example", car: { year: 2015 }, lines: [line] }, [0]);
  assert.deepEqual(asked, {
    pdf: "pdf",
    car: { year: 2015 },
    chosen: [0],
    lines: [{ line_id: "a", kind: "part", description: "Disc", code: "", counted: true }],
  });
});

test("the server's values go on a line that is there, or on a new one", () => {
  const added = [];
  const lines = [
    { line_id: "a", suggested: { quantity: "11", unit_price: null }, held: {}, said: {}, description: "Replace clutch" },
  ];
  writeChanges(
    lines,
    [
      { line_id: "a", kind: "labour", values: { quantity: "4.6", hours_confirmed: true } },
      { line_id: null, kind: "part", values: { code: "QVX-1", quantity: null } },
    ],
    (kind, values) => added.push([kind, values]),
  );
  assert.deepEqual(lines[0], { line_id: "a", description: "Replace clutch", quantity: "4.6", hours_confirmed: true });
  assert.deepEqual(added, [["part", { code: "QVX-1", quantity: null }]]);
});
