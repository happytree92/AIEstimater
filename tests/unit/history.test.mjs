import "./repair.test.mjs"; // CI runs only this file
import "./suggested.test.mjs";
import "./quickbooks.test.mjs";
import { loadTemplate, rowOf } from "../../src/estimator/workspace/static/assembly.js";
import assert from "node:assert/strict";
import test, { mock } from "node:test";
import { draftKeys, draftNames, hoursText, lineKey } from "../../src/estimator/workspace/static/history.js";

test("compact minus signs survive draft checklist comparisons", () => {
  assert.notEqual(lineKey("Wheel ET 35"), lineKey("Wheel ET-35"));
  assert.notEqual(lineKey("Camber 2"), lineKey("Camber-2"));
  assert.equal(lineKey(" KIT-123 "), lineKey("kit  123"));
});

test("a flat price typed as quantity 1 shows as one hour", () => {
  assert.equal(hoursText("11"), "Labor: 11 hours");
  assert.equal(hoursText("1.0"), "Labor: 1.0 hour");
  assert.equal(hoursText("0.5"), "Labor: 0.5 hours");
  assert.equal(hoursText(""), "Labor hours", "nothing to read yet");
});

test("quantity hints find a draft line by either name", () => {
  const line = { code: "Belt", description: "Drive  belt" };
  assert.deepEqual(draftNames(line), ["drive belt", "belt: drive belt", "drive belt (belt)"]);
  assert.equal(draftNames({ description: "Hose" })[0], "hose");
  const keys = draftKeys([{ code: "QVX-2", description: "Clutch kit" }]);
  assert.ok(keys.has(lineKey("Clutch kit (QVX-2)")));
  assert.ok(!keys.has(lineKey("Clutch kit (QVX-3)")));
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

test("template history checks send the draft vehicle as fields", async () => {
  const sent = [];
  const api = async (path, body) => {
    if (path === "checks") sent.push(body);
    return [];
  };
  const car = { year: 2015, make: "Demo", model: "Coupe", engine: "" };
  const doc = { brief: "Fit hose", vehicle: "2015 Demo Coupe", car };
  await loadTemplate(api, doc, { estimate_id: 1, revision: 2, brief: "" });
  assert.deepEqual(sent, [
    { query: "2015 Demo Coupe Fit hose", scope: "Fit hose", car },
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
  const task = { kind: "labour", description: "Fit hose KIT 123", quantity: "4", source: "old" };
  assert.equal(lineKey(task.description), lineKey("Fit  hose kit-123"));
  const next = stage({ lines: [task] }, [], [{ action: "hours", index: 0, hours: "10" }]);
  assert.equal(next.lines.length, 1);
  assert.equal(next.lines[0].quantity, "10");
  assert.equal(next.lines[0].hours_confirmed, true);
  assert.equal(next.lines[0].source, undefined);
  assert.equal(task.quantity, "4");
});

import {
  cardFee,
  feeSetting,
  feeTyped,
  laborTaxed,
  percentage,
  startingMarkup,
} from "../../src/estimator/workspace/static/pricing.js";

test("the usual markup starts only an unpriced special-order part", () => {
  const settings = { markup_percent: "12.5" };
  const typed = { cost: "10", markup: "", price: "" };
  assert.equal(startingMarkup({ kind: "part" }, settings, typed), "12.5");
  assert.equal(startingMarkup({ kind: "part" }, {}, typed), "");
  for (const line of [{ kind: "service" }, { kind: "part", catalogue_id: "1" }])
    assert.equal(startingMarkup(line, settings, typed), "");
  assert.equal(startingMarkup({ kind: "part" }, settings, { ...typed, markup: "5" }), "5");
  assert.equal(startingMarkup({ kind: "part" }, settings, { ...typed, price: "9" }), "");
});

test("more labor is taxed like the labor on the estimate, or else as the shop does", () => {
  const labor = (taxable) => ({ kind: "labour", taxable });
  const untaxed = { tax_labor: false };
  assert.equal(laborTaxed([], {}), true, "settings from before the choice");
  assert.equal(laborTaxed([{ kind: "part", taxable: true }], untaxed), false);
  assert.equal(laborTaxed([labor(true)], untaxed), true);
  assert.equal(laborTaxed([labor(false), null], {}), false);
  assert.equal(laborTaxed([labor(true), labor(false)], untaxed), false);
  const added = stage({ lines: [] }, [{ kind: "labour" }, { kind: "part" }], [], untaxed);
  assert.deepEqual(added.lines.map((line) => line.taxable), [false, true]);
});

test("the card fee is copied, optional and never misread", () => {
  const settings = { card_fee: { percent: "2", base: "total", taxable: true } };
  const chosen = cardFee(settings, true);
  settings.card_fee.percent = "9";
  assert.equal(chosen.percent, "2");
  assert.equal(cardFee(settings, false), null);
  assert.equal(cardFee({}, true), null);
  assert.deepEqual(feeSetting(" 3.5 ", "subtotal", false), {
    percent: "3.5",
    base: "subtotal",
    taxable: false,
  });
  assert.ok(feeTyped([{ kind: "fee", description: "Card processing fee" }]));
  assert.ok(!feeTyped([{ kind: "fee", description: "Disposal" }, { kind: "part", description: "Card" }]));
  assert.equal(feeSetting("", "total", true), null);
  assert.equal(feeSetting("0", "total", true), null);
  for (const bad of ["3%", "abc", "-1", "3,5"]) assert.throws(() => percentage(bad), /percentages/);
});

import { carText, yearProblem } from "../../src/estimator/workspace/static/vehicle.js";

test("the page writes the vehicle like the server does", () => {
  const car = { year: "2015", make: "Ford", model: "Mustang GT", engine: "5.0L" };
  assert.equal(carText(car), "2015 Ford Mustang GT 5.0L");
  assert.equal(carText({ year: null, make: "Ford", model: "F-150", engine: "" }), "Ford F-150");
  assert.equal(carText(null), "");
  for (const year of ["", null, "1932", "2027"]) assert.equal(yearProblem({ year }), "");
  for (const year of ["15", "201", "2099", "abcd"]) assert.ok(yearProblem({ year }), year);
});

import * as vehicle from "../../src/estimator/workspace/static/vehicle.js";

test("a vehicle without a make or a model is missing something", () => {
  const whole = { year: "", make: "Ford", model: "F-150", engine: "" };
  assert.equal(vehicle.missingVehicle(whole), false, "year and engine may be left out");
  for (const car of [
    null,
    undefined,
    {},
    { ...whole, make: "" },
    { ...whole, model: "" },
    { ...whole, make: null },
    { ...whole, model: "  " },
    { year: "2016", make: "", model: "", engine: "5.0L" },
  ])
    assert.equal(vehicle.missingVehicle(car), true, JSON.stringify(car));
});

test("the page says in plain words what a job without a vehicle can't do", () => {
  assert.equal(
    vehicle.NO_VEHICLE_WARNING,
    "Without make and model this job can't suggest its hours.",
  );
  assert.equal(vehicle.vehicleGapText(0), "");
  assert.equal(vehicle.vehicleGapText(1), "1 approved job has no make and model.");
  assert.equal(vehicle.vehicleGapText(3), "3 approved jobs have no make and model.");
});

test("empty boxes take the vehicle of our own quote, so nothing is asked", () => {
  const empty = { year: "", make: "", model: "", engine: "" };
  const quoted = { year: 2016, make: "Ford", model: "F-150", engine: "5.0L" };
  assert.equal(vehicle.missingVehicle(vehicle.savedCar(empty, quoted)), false);
  assert.equal(vehicle.missingVehicle(vehicle.savedCar(empty, null)), true, "two files");
  const typed = { ...empty, year: "2016" };
  assert.equal(vehicle.savedCar(typed, quoted), typed, "the server keeps what was typed");
  assert.equal(vehicle.missingVehicle(vehicle.savedCar(typed, quoted)), true);
});

test("only a yes is remembered, so a refused save doesn't ask twice", async () => {
  const answers = [false, true];
  const sure = vehicle.askOnce(async () => answers.shift());
  assert.deepEqual([await sure(), await sure(), await sure()], [false, true, true]);
  assert.equal(answers.length, 0);
});

// Stand-ins for the elements. That pointerEvents stops a click is up to the browser.
function question(t) {
  mock.timers.enable({ apis: ["setTimeout"] });
  t.after(() => mock.timers.reset());
  const element = (more) =>
    Object.assign(new EventTarget(), { hidden: false, focused: 0, focus() { this.focused++; } }, more);
  const make = element();
  const window = { style: { pointerEvents: "" }, scrollTop: 80, querySelector: () => make };
  const page = { make, modal: element({ ...window, ownerDocument: new EventTarget() }) };
  page.form = [element({ value: "Job A" }), element({ value: "F-150" })];
  page.box = element({ gone: false, remove() { this.gone = true; } });
  page.go = element();
  page.back = element();
  page.answers = [];
  const { modal, form, box, go, back } = page;
  vehicle.askInstead(modal, form, { box, go, back }).then((yes) => page.answers.push(yes));
  const stopped = (target, event) => !target.dispatchEvent(event);
  page.cancel = () => stopped(modal, new Event("cancel", { cancelable: true }));
  page.press = (key) =>
    stopped(modal.ownerDocument, Object.assign(new Event("keydown", { cancelable: true }), { key }));
  return page;
}
const click = (button) => button.dispatchEvent(new Event("click"));
const settled = () => new Promise((resolve) => setImmediate(resolve));

test("the question can't be answered by the second click of a double click", (t) => {
  const page = question(t);
  assert.ok(page.form.every((el) => el.hidden));
  mock.timers.tick(599);
  assert.equal(page.modal.style.pointerEvents, "none");
  mock.timers.tick(1);
  assert.equal(page.modal.style.pointerEvents, "");
  assert.equal(page.back.focused, 1);
});

for (const [name, yes, choose] of [
  ["Go back", false, (page) => click(page.back)],
  ["Escape", false, (page) => assert.equal(page.press("Escape"), true, "the window stays open")],
  ["The back gesture", false, (page) => assert.equal(page.cancel(), true)],
  ["Save anyway", true, (page) => click(page.go)],
])
  test(name + " shows the form as it was, out of reach for a moment", async (t) => {
    const page = question(t);
    mock.timers.tick(600);
    page.modal.scrollTop = 0;
    choose(page);
    await settled();
    assert.deepEqual(page.answers, [yes]);
    assert.ok(page.box.gone);
    assert.deepEqual(page.form.map((el) => [el.value, el.hidden]), [["Job A", false], ["F-150", false]]);
    assert.equal(page.modal.scrollTop, 80);
    assert.equal(page.make.focused, yes ? 0 : 1);
    assert.equal(page.press("F"), false, "typing works at once");
    assert.equal(page.modal.style.pointerEvents, "none", "a second click reaches nothing");
    assert.equal(page.press("Escape"), true, "nor does a second Escape");
    mock.timers.tick(600);
    assert.equal(page.modal.style.pointerEvents, "");
    assert.deepEqual([page.press("Escape"), page.cancel()], [false, false], "closes again");
    assert.deepEqual(page.answers, [yes]);
  });

test("closing the window ends the question without saving", async (t) => {
  const page = question(t);
  mock.timers.tick(600);
  page.modal.dispatchEvent(new Event("close"));
  await settled();
  assert.deepEqual(page.answers, [false]);
  assert.deepEqual([page.press("Escape"), page.cancel()], [false, false]);
});

test("labor from a job template is taxed as the setting says", () => {
  const row = { kind: "labour", quantity: "2", description: "Clutch", code: "", unit: "hr" };
  const labor = rowOf({ ...row, taxable: true, review: true });
  assert.ok(!("taxable" in labor));
  const added = stage({ lines: [] }, [labor], [], { tax_labor: false });
  assert.equal(added.lines[0].taxable, false);
  assert.equal(rowOf({ ...row, kind: "part", taxable: false }).taxable, false);
});
