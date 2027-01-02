// Loading past invoices from a QuickBooks file, without a browser. All names and numbers are
// invented. For the builder, `static/quickbooks.js`:
//
// importSteps({ api, draw, saved }) keeps the steps: choose(file), check(), save(). It calls
//   draw(view) at the start and after every change, and saved() after invoices were saved or may
//   have been. open() is for a new window: no file is chosen, and a save that is on its way goes on.
//   The view:
//   file, check, save: whether the file box and the two buttons can be used.
//   button: the text of the second button, such as "Save 3 invoices", while it can be used.
//   working: what is going on, or "". parts: see answerParts. problem: a sentence, or "".
// answerParts(answer, saved) turns the answer to a check, or to a confirmation, into
//   [{ text, items }]: a sentence and the list below it, already cut.
// cut(items) keeps 25 and says how many more there are.
// savedRow(row, money) is the text of one row: { title, about, notes, button, label }.
// savedList({ api, draw, wait, now }) keeps the list: open(), filter(show), older(), newer() and
//   leaveOut(ref, off). Its view: invoices, older, newer (can the buttons be used), place, problem,
//   busy (a change is on its way) and said: what became of the last change, { ref, at, text, failed },
//   where `at` is the place its row had. Before a new list has stood for half a second, leaveOut,
//   older and newer do nothing: a double click must not hit what has moved under the pointer.
//   wait(on) says when they start to do nothing, and when that is over.
//   older and newer resolve to true once there is something new at the top of the list.
// showWaiting(buttons, on) makes buttons look inactive, or active again.
// showParts(box, parts) and showSaved(box, invoices, { money, leaveOut, said }) draw them with
//   createElement and textContent, and never as HTML. Each button has its own click handler. It
//   calls leaveOut(ref, off) with what it changes the invoice to.
//
// `api` is that of app.js. Its errors carry the `status` of the answer. Without one there was none.
import { foundParts, warnings } from "../../src/estimator/workspace/static/removal.js";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

// Loaded late, so that a missing file or function fails only the tests of it.
const page = await import("../../src/estimator/workspace/static/quickbooks.js").catch((error) => {
  if (error.code !== "ERR_MODULE_NOT_FOUND") throw error;
  return {};
});

const nothing = { checked: "mark", new: 0, unchanged: 0, changed: [], paired: [], refused: [], duplicates: [] };
const refs = (count, from = 1) => Array.from({ length: count }, (_, i) => "T-" + (from + i));
const HOSTILE = '<img src=x onerror="alert(1)"> & Example';
const settled = () => new Promise((resolve) => setImmediate(resolve));

// 1. The answer in plain words

test("a long list is cut, and says how many more there are", () => {
  assert.deepEqual(page.cut([]), []);
  assert.deepEqual(page.cut(refs(25)), refs(25));
  assert.deepEqual(page.cut(refs(26)), [...refs(25), "and 1 more"]);
  assert.deepEqual(page.cut(refs(2025)), [...refs(25), "and 2,000 more"]);
});

const reason = "The amounts of its rows don't add up to invoice_subtotal.";
const one = {
  ...nothing,
  new: 1,
  unchanged: 1,
  changed: ["T-2"],
  paired: ["T-3"],
  refused: [{ ref: "T-4", reason }],
  duplicates: [["T-1", "T-5"]],
};
const more = {
  ...nothing,
  new: 1300,
  unchanged: 2,
  changed: ["T-2", "T-6"],
  paired: ["T-3", "T-7"],
  refused: [{ ref: "T-4", reason }, { ref: "", reason: "Rows without an invoice_number: 3. The first is 9." }],
  duplicates: [["T-1", "T-5"], ["T-8", "T-9", "T-10"]],
};

test("one of each is said in the singular", () => {
  assert.deepEqual(page.answerParts(one), [
    { text: "1 new invoice can be saved.", items: [] },
    { text: "1 invoice is already saved and stays as it is.", items: [] },
    { text: "1 saved invoice says something else in this file. The saved one is kept.", items: ["T-2"] },
    { text: "1 invoice is skipped, because it was imported as PDFs.", items: ["T-3"] },
    { text: "1 invoice can't be used.", items: ["T-4: " + reason] },
    {
      text: "1 group of invoices may be the same job twice. Leave out the extra ones in the saved list.",
      items: ["T-1 and T-5"],
    },
  ]);
});

test("more of each is said in the plural", () => {
  assert.deepEqual(page.answerParts(more), [
    { text: "1,300 new invoices can be saved.", items: [] },
    { text: "2 invoices are already saved and stay as they are.", items: [] },
    {
      text: "2 saved invoices say something else in this file. The saved ones are kept.",
      items: ["T-2", "T-6"],
    },
    { text: "2 invoices are skipped, because they were imported as PDFs.", items: ["T-3", "T-7"] },
    {
      text: "2 invoices can't be used.",
      items: ["T-4: " + reason, "Rows without an invoice_number: 3. The first is 9."],
    },
    {
      text: "2 groups of invoices may be the same job twice. Leave out the extra ones in the saved list.",
      items: ["T-1 and T-5", "T-8, T-9 and T-10"],
    },
  ]);
});

test("after saving it says what was saved, and the rest as before", () => {
  const first = (answer) => page.answerParts(answer, true)[0];
  assert.deepEqual(first(one), { text: "1 invoice was saved.", items: [] });
  assert.deepEqual(first(more), { text: "1,300 invoices were saved.", items: [] });
  assert.deepEqual(first(nothing), { text: "No invoices were saved.", items: [] });
  assert.deepEqual(page.answerParts(one, true).slice(1), page.answerParts(one).slice(1));
});

test("what there is none of isn't said, except that nothing is new", () => {
  const none = { text: "There are no new invoices in this file.", items: [] };
  assert.deepEqual(page.answerParts(nothing), [none]);
  assert.deepEqual(page.answerParts({ ...nothing, unchanged: 3 }), [
    none,
    { text: "3 invoices are already saved and stay as they are.", items: [] },
  ]);
});

test("long lists are cut and the counts stay complete", () => {
  const parts = page.answerParts({
    ...nothing,
    changed: refs(30),
    paired: refs(26),
    refused: refs(1025).map((ref) => ({ ref, reason })),
    duplicates: Array.from({ length: 40 }, (_, i) => refs(2, i * 2)),
  });
  const said = parts.slice(1).map(({ text, items }) => [text.split(" ")[0], items.length, items.at(-1)]);
  assert.deepEqual(said, [
    ["30", 26, "and 5 more"],
    ["26", 26, "and 1 more"],
    ["1,025", 26, "and 1,000 more"],
    ["40", 26, "and 15 more"],
  ]);
});

test("a very large group of duplicates is cut too", () => {
  const [, { text, items }] = page.answerParts({ ...nothing, duplicates: [refs(2000)] });
  assert.match(text, /^1 group /);
  assert.deepEqual(items, [refs(25).join(", ") + " and 1,975 more"]);
});

test("text from the file is passed on as it is", () => {
  const { items } = page.answerParts({ ...nothing, refused: [{ ref: HOSTILE, reason: HOSTILE }] })[1];
  assert.deepEqual(items, [HOSTILE + ": " + HOSTILE]);
});

// 2. The steps

// A server that answers when the test says so.
function later() {
  const calls = [];
  const api = (path, body, method) =>
    new Promise((answer, fail) => calls.push({ path, body, method, answer, fail }));
  return { api, calls };
}
const file = (text) => ({ name: "invoices.csv", size: text.length, text: async () => text });
const failed = (status, message = "Request failed. Please retry.") =>
  Object.assign(Error(message), status && { status });
const lost = () => new TypeError("Failed to fetch");

function desk() {
  const { api, calls } = later();
  const views = [];
  const done = { calls, saved: 0 };
  done.steps = page.importSteps({ api, draw: (view) => views.push({ ...view }), saved: () => done.saved++ });
  done.now = () => views.at(-1);
  // The file box, "Check file" and "Save".
  done.can = () => [done.now().file, done.now().check, done.now().save];
  done.answer = async (value, call = calls.at(-1)) => {
    if (value instanceof Error) call.fail(value);
    else call.answer(value);
    await settled();
  };
  done.checked = async (text, answer) => {
    done.steps.choose(file(text));
    done.steps.check();
    await settled();
    await done.answer(answer);
  };
  return done;
}
const [ONLY_FILE, CAN_CHECK, CAN_SAVE, LOCKED] = [
  [true, false, false],
  [true, true, false],
  [true, true, true],
  [false, false, false],
];
const quiet = ({ parts, problem, working }) => assert.deepEqual([parts, problem, working], [[], "", ""]);

test("the buttons follow the steps, and only the second one saves", async () => {
  const at = desk();
  assert.deepEqual(at.can(), ONLY_FILE);
  quiet(at.now());
  at.steps.choose(file("a file"));
  assert.deepEqual(at.can(), CAN_CHECK);
  quiet(at.now());
  assert.equal(at.calls.length, 0, "choosing sends nothing");

  at.steps.check();
  await settled();
  assert.deepEqual(at.can(), ONLY_FILE);
  assert.ok(at.now().working, "a large file takes a while");
  assert.equal(at.calls.length, 1);
  const [check] = at.calls;
  assert.deepEqual([check.path, check.body], ["past-invoices", { content: "a file" }]);
  assert.ok([undefined, "POST"].includes(check.method));

  await at.answer({ ...one, new: 3 });
  assert.deepEqual(at.can(), CAN_SAVE);
  assert.equal(at.now().button, "Save 3 invoices");
  assert.deepEqual(at.now().parts, page.answerParts({ ...one, new: 3 }));
  assert.equal(at.now().working, "");
  assert.equal(at.calls.length, 1, "an answer alone saves nothing");
  assert.equal(at.saved, 0);

  at.steps.save();
  await settled();
  assert.deepEqual(at.can(), LOCKED, "or nobody would see what was saved");
  assert.ok(at.now().working);
  assert.equal(at.calls.length, 2);
  assert.deepEqual(at.calls[1].body, { content: "a file", checked: "mark" });

  await at.answer({ ...one, new: 2, unchanged: 2 });
  assert.deepEqual(at.can(), CAN_CHECK);
  assert.deepEqual(at.now().parts, page.answerParts({ ...one, new: 2, unchanged: 2 }, true));
  assert.deepEqual([at.now().problem, at.now().working], ["", ""]);
  assert.equal(at.saved, 1, "the list below is read again");
});

test("the second button says how many it saves", async () => {
  for (const [count, says] of [
    [1, "Save 1 invoice"],
    [2, "Save 2 invoices"],
    [1300, "Save 1,300 invoices"],
  ]) {
    const at = desk();
    await at.checked("a file", { ...nothing, new: count });
    assert.equal(at.now().button, says);
  }
});

test("there is nothing to save without a new invoice", async () => {
  const at = desk();
  await at.checked("a file", { ...one, new: 0 });
  assert.deepEqual(at.can(), CAN_CHECK);
  assert.deepEqual(at.now().parts, page.answerParts({ ...one, new: 0 }));
});

test("a button that can't be used does nothing", async () => {
  const at = desk();
  at.steps.check();
  at.steps.save();
  await settled();
  at.steps.choose(file("a file"));
  at.steps.save();
  await settled();
  assert.equal(at.calls.length, 0);
  at.steps.check();
  at.steps.check(); // a double click
  await settled();
  at.steps.check();
  at.steps.save();
  await settled();
  assert.equal(at.calls.length, 1);
  await at.answer({ ...nothing, new: 1 });
  at.steps.save();
  at.steps.save();
  await settled();
  at.steps.save();
  at.steps.check();
  await settled();
  assert.equal(at.calls.length, 2);
  await at.answer({ ...nothing, new: 1 });
  at.steps.save();
  await settled();
  assert.equal(at.calls.length, 2, "it is saved");
});

test("another file, or none, clears the answer", async () => {
  const at = desk();
  await at.checked("a file", { ...one, new: 3 });
  at.steps.choose(file("another file"));
  assert.deepEqual(at.can(), CAN_CHECK);
  quiet(at.now());
  await at.checked("a third file", failed(400, "There are no invoices in this file."));
  assert.ok(at.now().problem);
  at.steps.choose(undefined); // the owner closed the window for choosing one
  assert.deepEqual(at.can(), ONLY_FILE);
  quiet(at.now());
});

for (const [name, first] of [
  ["answer", { ...one, checked: "first", new: 3 }],
  ["refusal", failed(400, "There are no invoices in this file.")],
  ["lost connection", lost()],
])
  test(`a late ${name} about the first file doesn't count for the second`, async () => {
    const at = desk();
    at.steps.choose(file("first"));
    at.steps.check();
    await settled();
    at.steps.choose(file("second"));
    assert.deepEqual(at.can(), CAN_CHECK, "no need to wait for the first");
    await at.answer(first);
    assert.deepEqual(at.can(), CAN_CHECK);
    quiet(at.now());

    // Now the first answer comes while the second is on its way.
    const other = desk();
    other.steps.choose(file("first"));
    other.steps.check();
    await settled();
    other.steps.choose(file("second"));
    other.steps.check();
    await settled();
    await other.answer(first, other.calls[0]);
    assert.deepEqual(other.can(), ONLY_FILE);
    assert.deepEqual([other.now().parts, other.now().problem], [[], ""]);
    assert.ok(other.now().working);
    await other.answer({ ...nothing, checked: "second", new: 1 }, other.calls[1]);
    other.steps.save();
    await settled();
    assert.deepEqual(other.calls[2].body, { content: "second", checked: "second" });
  });

test("a second file chosen while the first is still being read wins too", async () => {
  const at = desk();
  let read;
  at.steps.choose({ ...file(""), text: () => new Promise((resolve) => (read = resolve)) });
  at.steps.check();
  at.steps.choose(file("second"));
  read("first");
  await settled();
  assert.deepEqual(at.can(), CAN_CHECK);
  quiet(at.now());
});

// 3. When something goes wrong

test("a refused file gets the sentence of the server", async () => {
  for (const [status, message] of [
    [400, "Row 1 must hold the headings. Missing: quantity."],
    [401, "Sign in to continue."],
    [403, "Administrator access required."],
    [422, "Check content."],
  ]) {
    const at = desk();
    await at.checked("a file", failed(status, message));
    assert.equal(at.now().problem, message);
    assert.deepEqual(at.now().parts, []);
    assert.deepEqual(at.can(), CAN_CHECK);
    assert.equal(at.now().working, "");
  }
});

test("another file than the checked one has to be checked again", async () => {
  const at = desk();
  await at.checked("a file", { ...one, new: 3 });
  at.steps.save();
  await settled();
  await at.answer(failed(409, "This is not the file that was checked. Check it again."));
  assert.equal(at.now().problem, "This is not the file you checked. Check it again.");
  assert.deepEqual(at.now().parts, []);
  assert.deepEqual(at.can(), CAN_CHECK);
  assert.equal(at.saved, 0);
});

test("without a clear answer nobody claims that nothing was saved", async () => {
  // A proxy answers 502 or 504 while the server may still be saving.
  for (const error of [lost(), failed(500), failed(502), failed(504)]) {
    const at = desk();
    await at.checked("a file", { ...one, new: 3 });
    at.steps.save();
    await settled();
    await at.answer(error);
    assert.ok(at.now().problem.endsWith("Check the file again to see what was saved."), at.now().problem);
    assert.doesNotMatch(at.now().problem, /nothing|not saved|wasn't|weren't|retry|fetch/i);
    assert.deepEqual(at.now().parts, [], "the first answer is out of date");
    assert.deepEqual(at.can(), CAN_CHECK);
    assert.equal(at.now().working, "");
    assert.equal(at.saved, 1, "the list may have changed");
    at.steps.save();
    await settled();
    assert.equal(at.calls.length, 2, "only after another check");
    at.steps.check();
    await settled();
    await at.answer(error);
    assert.equal(at.saved, 1, "still nobody knows");
    at.steps.check();
    await settled();
    await at.answer({ ...nothing, unchanged: 3 });
    assert.equal(at.now().problem, "");
    assert.equal(at.saved, 2, "the server may have saved them only now");
    at.steps.check();
    await settled();
    await at.answer({ ...nothing, unchanged: 3 });
    assert.equal(at.saved, 2, "once is enough");
  }
});

test("a save goes on when its window is closed, and a new window shows it", async () => {
  for (const answer of [{ ...nothing, new: 3 }, lost()]) {
    const at = desk();
    await at.checked("a file", { ...one, new: 3 });
    at.steps.save();
    at.steps.open();
    assert.deepEqual(at.can(), LOCKED);
    assert.ok(at.now().working);
    await at.answer(answer);
    assert.deepEqual(at.can(), ONLY_FILE, "the new window has no file yet");
    assert.ok(at.now().problem || at.now().parts.length);
    assert.equal(at.saved, 1);
    // Also when nobody saw how it ended.
    at.steps.open();
    assert.deepEqual(at.can(), ONLY_FILE);
    quiet(at.now());
    await at.checked("a file", { ...nothing, unchanged: 3 });
    assert.equal(at.saved, answer instanceof Error ? 2 : 1);
  }
});

test("a check without an answer can simply be repeated", async () => {
  for (const error of [lost(), failed(502)]) {
    const at = desk();
    await at.checked("a file", error);
    assert.match(at.now().problem, /Check the file again\.$/);
    assert.doesNotMatch(at.now().problem, /fetch|saved/i, "a check saves nothing");
    assert.deepEqual(at.can(), CAN_CHECK);
    at.steps.check();
    await settled();
    assert.equal(at.now().problem, "", "while it is checked again");
    await at.answer({ ...nothing, new: 1 });
    assert.deepEqual(at.can(), CAN_SAVE);
  }
});

test("a file that can't be read isn't a lost connection", async () => {
  // A browser refuses to read a file that was changed after it was chosen.
  const at = desk();
  at.steps.choose({ ...file(""), text: async () => { throw new DOMException("Gone", "NotReadableError"); } });
  at.steps.check();
  await settled();
  assert.equal(at.now().problem, "This file can't be read. Choose it again.");
  assert.equal(at.calls.length, 0);
  assert.equal(at.now().working, "");
});

test("the errors of app.js say what the server answered, or that it didn't", async () => {
  // app.js needs a whole page to start, so only this function is taken from it.
  const app = readFileSync(new URL("../../src/estimator/workspace/static/app.js", import.meta.url), "utf8");
  const [source] = app.match(/^async function api\([^]*?^}/m);
  const answers = (fetch) =>
    new Function("fetch", "hideNotes", "modal", "$", source + "\nreturn api;")(
      fetch, () => {}, { close() {} }, () => ({}),
    );
  for (const status of [400, 401, 409, 500]) {
    const answer = async () => Response.json({ detail: "A sentence." }, { status });
    await assert.rejects(answers(answer)("past-invoices", {}), { message: "A sentence.", status });
  }
  const badGateway = async () => new Response("<h1>Bad gateway</h1>", { status: 502 });
  await assert.rejects(answers(badGateway)("past-invoices", {}), { status: 502 });
  const none = answers(async () => { throw lost(); })("past-invoices", {});
  assert.equal((await none.catch((error) => error)).status, undefined);
});

// 4. The saved list

const money = (value) => "$" + value;
const row = (more = {}) => ({
  ref: "T-1",
  day: "2026-03-04",
  total: "1504.10",
  rows: 3,
  items: ["Shop labor", "QVX-30110"],
  off: false,
  flags: [],
  duplicates: [],
  ...more,
});

test("a row names the invoice, and its button says what it does", () => {
  assert.deepEqual(page.savedRow(row(), money), {
    title: "Invoice T-1 · 2026-03-04 · $1504.10",
    about: "3 rows · Shop labor, QVX-30110",
    notes: [],
    button: "Leave out",
    label: "Leave out invoice T-1",
  });
  const out = page.savedRow(row({ off: true, rows: 1, items: [] }), money);
  assert.equal(out.about, "1 row");
  assert.deepEqual(out.notes, ["Left out"]);
  assert.deepEqual([out.button, out.label], ["Use again", "Use invoice T-1 again"]);
});

test("a row says in words why it may need a look", () => {
  const notes = (more) => page.savedRow(row(more), money).notes;
  const flags = ["amount", "removed", "vehicle", "estimate"];
  const words = notes({ flags });
  assert.equal(new Set(words).size, flags.length);
  words.forEach((text, i) => {
    assert.match(text, /^[A-Z].* .* /, "a few words");
    assert.deepEqual(notes({ flags: [flags[i]] }), [text]);
  });
  assert.deepEqual(notes({ duplicates: ["T-5"] }), ["May be the same as T-5"]);
  assert.deepEqual(notes({ duplicates: refs(3, 5) }), ["May be the same as T-5, T-6 and T-7"]);
  assert.deepEqual(notes({ duplicates: refs(30) }), [
    "May be the same as " + refs(25).join(", ") + " and 5 more",
  ]);
});

// Unless a test keeps the time, nobody clicks twice within half a second.
function shelf(now = ((time) => () => (time += 1000))(0)) {
  const { api, calls } = later();
  const views = [];
  let waiting = false;
  const wait = (on) => (waiting = on);
  const list = page.savedList({ api, draw: (view) => views.push({ ...view }), wait, now });
  const asked = (call = calls.at(-1)) => {
    const [path, query] = call.path.split("?");
    assert.equal(path, "past-invoices");
    assert.equal(call.method ?? "GET", "GET");
    const { show = "all", page = "1" } = Object.fromEntries(new URLSearchParams(query));
    return [show, page];
  };
  const answer = async (count, from, call = calls.at(-1)) => {
    call.answer({ count, invoices: refs(Math.max(0, Math.min(25, count - from + 1)), from).map((ref) => row({ ref })) });
    await settled();
  };
  const current = () => {
    const { invoices, older, newer, place, problem } = views.at(-1);
    return { shown: invoices.map(({ ref }) => ref), older, newer, place, problem };
  };
  const said = () => views.at(-1).said;
  return { list, calls, asked, answer, now: current, said, view: () => views.at(-1), waiting: () => waiting };
}

test("the list turns its pages from newer to older and back", async () => {
  const at = shelf();
  at.list.open();
  assert.deepEqual(at.asked(), ["all", "1"]);
  await at.answer(1060, 1);
  const first = { shown: refs(25), older: true, newer: false, place: "1 to 25 of 1,060", problem: "" };
  assert.deepEqual(at.now(), first);
  at.list.older();
  assert.deepEqual(at.asked(), ["all", "2"]);
  await at.answer(1060, 26);
  assert.deepEqual(at.now(), { ...first, shown: refs(25, 26), newer: true, place: "26 to 50 of 1,060" });
  at.list.newer();
  assert.deepEqual(at.asked(), ["all", "1"]);
  await at.answer(1060, 1);
  assert.deepEqual(at.now(), first);
});

test("the last page has nothing older, also when it is full", async () => {
  const at = shelf();
  at.list.open();
  await at.answer(25, 1);
  assert.deepEqual([at.now().older, at.now().newer, at.now().place], [false, false, "1 to 25 of 25"]);
  at.list.open();
  await at.answer(1, 1);
  assert.equal(at.now().place, "1 of 1");
  at.list.open();
  await at.answer(0, 1);
  assert.deepEqual(at.now(), { shown: [], older: false, newer: false, place: "No invoices", problem: "" });
});

test("turning a page says whether there is something new at the top", async () => {
  const at = shelf();
  at.list.open();
  await at.answer(60, 1);
  const turned = at.list.older();
  assert.equal(await at.list.older(), false, "one at a time");
  await at.answer(60, 26);
  assert.equal(await turned, true);
  const lostOne = at.list.newer();
  at.calls.at(-1).fail(lost());
  assert.equal(await lostOne, true, "the problem is said there");
});

test("a filter starts at its first page, and a late answer to the one before doesn't count", async () => {
  const at = shelf();
  at.list.open();
  await at.answer(60, 1);
  at.list.older();
  const late = at.calls.at(-1);
  at.list.filter("duplicates");
  assert.deepEqual(at.asked(), ["duplicates", "1"]);
  await at.answer(2, 1);
  await at.answer(60, 26, late);
  assert.deepEqual([at.now().shown, at.now().place], [refs(2), "1 to 2 of 2"]);
});

test("leaving one out tells the server and reads the same page again", async () => {
  const at = shelf();
  at.list.filter("flagged");
  await at.answer(60, 1);
  at.list.older();
  await at.answer(60, 26);
  for (const off of [true, false]) {
    at.list.leaveOut("T-30", off);
    const { path, body, method } = at.calls.at(-1);
    assert.deepEqual([path, body, method], ["past-invoices", { ref: "T-30", off }, "PUT"]);
    at.calls.at(-1).answer({ ref: "T-30", off });
    await settled();
    assert.deepEqual(at.asked(), ["flagged", "2"]);
    await at.answer(60, 26);
    assert.equal(at.now().place, "26 to 50 of 60");
  }
});

test("a last page that has become empty gives way to the one before", async () => {
  const at = shelf();
  at.list.filter("off");
  await at.answer(26, 1);
  at.list.older();
  await at.answer(26, 26);
  at.list.leaveOut("T-26", false);
  at.calls.at(-1).answer({ ref: "T-26", off: false });
  await settled();
  await at.answer(25, 26);
  assert.deepEqual(at.asked(), ["off", "1"]);
  await at.answer(25, 1);
  assert.deepEqual(at.now(), { shown: refs(25), older: false, newer: false, place: "1 to 25 of 25", problem: "" });
});

test("the list keeps what it shows if the server refuses or doesn't answer", async () => {
  const at = shelf();
  at.list.open();
  await at.answer(60, 1);
  at.list.leaveOut("T-9", true);
  at.calls.at(-1).fail(failed(404, "There is no saved invoice with this number."));
  await settled();
  assert.equal(at.now().problem, "There is no saved invoice with this number.");
  assert.deepEqual(at.now().shown, refs(25));
  at.list.older();
  at.calls.at(-1).fail(lost());
  await settled();
  assert.ok(at.now().problem);
  assert.doesNotMatch(at.now().problem, /fetch/i);
  assert.deepEqual([at.now().shown, at.now().place], [refs(25), "1 to 25 of 60"]);
  at.list.older();
  assert.deepEqual(at.asked(), ["all", "2"], "the page that didn't come, not the one after it");
  await at.answer(60, 26);
  assert.equal(at.now().problem, "");
});

test("a second click does nothing until the new list has stood for half a second", async () => {
  let time = 0;
  const at = shelf(() => time);
  const sent = () => at.calls.length;
  const nothingHappens = async () => {
    const before = sent();
    at.list.leaveOut("T-2", true);
    at.list.older();
    at.list.newer();
    await settled();
    assert.equal(sent(), before);
  };
  at.list.open();
  await nothingHappens();
  await at.answer(80, 1);
  await nothingHappens();
  time += 499;
  await nothingHappens();
  time += 1;
  at.list.leaveOut("T-1", true);
  assert.deepEqual(at.calls.at(-1).body, { ref: "T-1", off: true });
  assert.equal(at.view().busy, true);
  time += 60_000;
  await nothingHappens(); // the change is on its way
  at.calls.at(-1).answer({ ref: "T-1", off: true });
  await settled();
  await nothingHappens(); // and now the new list
  await at.answer(79, 2);
  assert.equal(at.view().busy, false);
  time += 250;
  await nothingHappens();
  time += 250;
  at.list.older();
  assert.deepEqual(at.asked(), ["all", "2"]);
  at.list.filter("off"); // never waits, and what was asked before doesn't count
  assert.deepEqual(at.asked(), ["off", "1"]);
  await at.answer(1, 1);
  time += 500;
  at.list.leaveOut("T-1", false);
  at.calls.at(-1).fail(lost());
  await settled();
  at.list.leaveOut("T-1", false); // nothing has moved, so it can be tried again at once
  assert.equal(at.calls.at(-1).method, "PUT");
  at.calls.at(-1).answer({ ref: "T-1", off: false });
  await settled();
  at.calls.at(-1).fail(lost());
  await settled();
  // It worked, so its button now does the opposite, although the list couldn't be read again.
  await nothingHappens();
  time += 499;
  await nothingHappens();
  time += 1;
  at.list.leaveOut("T-1", true);
  assert.deepEqual(at.calls.at(-1).body, { ref: "T-1", off: true });
});

test("the buttons look inactive for exactly as long as they are", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let time = 0.4; // the clock and the timers of a browser don't agree on fractions
  const pass = (ms) => {
    time += ms;
    t.mock.timers.tick(ms);
  };
  const at = shelf(() => time);
  const waits = async (expected) => {
    assert.equal(at.waiting(), expected);
    const before = at.calls.length;
    at.list.leaveOut("T-2", true);
    assert.equal(at.calls.length, before + !expected);
  };
  at.list.open();
  await waits(true);
  await at.answer(3, 1);
  pass(499);
  await waits(true);
  pass(1);
  await waits(false); // and T-2 is changed
  pass(60_000);
  await waits(true);
  at.calls.at(-1).answer({ ref: "T-2", off: true });
  await settled();
  pass(60_000);
  await waits(true);
  at.calls.at(-1).fail(lost());
  await settled();
  await waits(true);
  pass(500);
  assert.equal(at.waiting(), false, "a button must not stay dead");
  at.list.filter("off");
  await waits(true);
  await at.answer(3, 1);
  pass(300);
  at.list.open(); // the time starts anew
  await at.answer(3, 1);
  pass(300);
  await waits(true);
  pass(200);
  await waits(false);
  at.calls.at(-1).fail(lost());
  await settled();
  assert.equal(at.waiting(), false, "nothing has moved");
});

test("the row that was changed says what became of it", async () => {
  const at = shelf();
  at.list.filter("duplicates");
  await at.answer(3, 1);
  assert.equal(at.said(), null);
  at.list.leaveOut("T-2", true);
  at.calls.at(-1).answer({ ref: "T-2", off: true });
  await settled();
  await at.answer(1, 3);
  assert.deepEqual(at.said(), { ref: "T-2", at: 1, text: "Invoice T-2 is left out.", failed: false });
  at.list.filter("off");
  await at.answer(3, 1);
  assert.equal(at.said(), null, "it was about the other list");
  at.list.leaveOut("T-3", false);
  at.calls.at(-1).answer({ ref: "T-3", off: false });
  await settled();
  await at.answer(2, 1);
  assert.deepEqual(at.said(), { ref: "T-3", at: 2, text: "Invoice T-3 is used again.", failed: false });
  at.list.leaveOut("T-1", false);
  at.calls.at(-1).fail(lost());
  await settled();
  const { text, ...where } = at.said();
  assert.deepEqual(where, { ref: "T-1", at: 0, failed: true });
  assert.equal(text, at.now().problem);
  assert.match(text, /Try again\.$/);
});

test("a change that worked is shown, also if the list can't be read afterwards", async () => {
  const at = shelf();
  at.list.open();
  await at.answer(2, 1);
  at.list.leaveOut("T-2", true);
  at.calls.at(-1).answer({ ref: "T-2", off: true });
  await settled();
  at.calls.at(-1).fail(lost());
  await settled();
  assert.deepEqual(at.view().invoices.map(({ off }) => off), [false, true]);
  assert.equal(at.said().text, "Invoice T-2 is left out.");
  assert.ok(at.now().problem);
  assert.equal(at.view().busy, false);
});

// 5. On the page

// Stand-ins for the elements. Setting HTML fails, because text from a file could be in it.
class Element extends EventTarget {
  constructor(tagName) {
    super();
    Object.assign(this, { tagName, childNodes: [], attributes: {}, dataset: {}, hidden: false, disabled: false });
  }
  get ownerDocument() { return PAGE; }
  get children() { return this.childNodes.filter((node) => node instanceof Element); }
  get textContent() { return this.childNodes.map((node) => node.textContent ?? node).join(""); }
  set textContent(text) { this.childNodes = text === "" ? [] : [String(text)]; }
  append(...nodes) { this.childNodes.push(...nodes); }
  appendChild(node) { this.append(node); return node; }
  replaceChildren(...nodes) { this.childNodes = nodes; }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  set ariaLabel(value) { this.setAttribute("aria-label", value); }
  set innerHTML(_) { assert.fail("innerHTML"); }
  set outerHTML(_) { assert.fail("outerHTML"); }
  insertAdjacentHTML() { assert.fail("insertAdjacentHTML"); }
  all() { return this.children.flatMap((child) => [child, ...child.all()]); }
  click() {
    if (this.disabled) return;
    this.onclick?.({ target: this, currentTarget: this });
    this.dispatchEvent(new Event("click"));
  }
}
const PAGE = { createElement: (name) => new Element(name.toUpperCase()), createTextNode: (text) => String(text) };
function box(t) {
  const before = globalThis.document;
  globalThis.document = PAGE;
  t.after(() => (globalThis.document = before));
  return new Element("DIV");
}
const texts = (element) => element.all().map((el) => el.textContent);

test("the answer is drawn as text, each entry on its own, in place of the last one", (t) => {
  const at = box(t);
  page.showParts(at, [{ text: "2 invoices can't be used.", items: [HOSTILE, "T-2: Example"] }]);
  for (const text of ["2 invoices can't be used.", HOSTILE, "T-2: Example"])
    assert.ok(texts(at).includes(text), text);
  page.showParts(at, [{ text: "1 invoice was saved.", items: [] }]);
  assert.equal(at.textContent, "1 invoice was saved.");
  page.showParts(at, []);
  assert.equal(at.textContent, "");
});

test("the saved list is drawn as text, with a button on each row", (t) => {
  const at = box(t);
  const asked = [];
  const invoices = [row({ ref: HOSTILE, items: [HOSTILE], duplicates: [HOSTILE] }), row({ off: true })];
  const draw = () => page.showSaved(at, invoices, { money, leaveOut: (...choice) => asked.push(choice) });
  draw();
  draw();
  const buttons = at.all().filter((el) => el.tagName === "BUTTON");
  assert.deepEqual(buttons.map((el) => el.textContent), ["Leave out", "Use again"], "drawn once");
  assert.deepEqual(
    buttons.map((el) => el.attributes["aria-label"]),
    ["Leave out invoice " + HOSTILE, "Use invoice T-1 again"],
  );
  for (const invoice of invoices) {
    const { title, about, notes } = page.savedRow(invoice, money);
    for (const text of [title, about, ...notes]) assert.ok(at.textContent.includes(text), text);
  }
  buttons.forEach((button) => button.click());
  assert.deepEqual(asked, [[HOSTILE, true], ["T-1", false]]);
});

test("buttons that wait say so and keep the focus", (t) => {
  const at = box(t);
  page.showSaved(at, [row(), row({ ref: "T-2" })], { money, leaveOut() {} });
  const buttons = at.all().filter((el) => el.tagName === "BUTTON");
  for (const on of [true, false]) {
    page.showWaiting(buttons, on);
    assert.deepEqual(buttons.map((el) => el.attributes["aria-disabled"]), [String(on), String(on)]);
    assert.ok(!buttons.some((el) => el.disabled), "the browser takes the focus from a disabled one");
  }
});

test("the message stands in the row that was changed, or where it was", (t) => {
  const at = box(t);
  const text = "Invoice T-2 is left out.";
  const rowsWith = (refs, said) => {
    const invoices = refs.map((ref) => row({ ref }));
    page.showSaved(at, invoices, { money, leaveOut() {}, said });
    return at.children.map((el) => el.textContent.includes(text));
  };
  const said = { ref: "T-2", at: 1, text, failed: false };
  assert.deepEqual(rowsWith(["T-1", "T-2", "T-3"], said), [false, true, false]);
  assert.deepEqual(rowsWith(["T-1", "T-3"], said), [false, true, false]);
  assert.equal(at.children[1].textContent, text);
  assert.deepEqual(rowsWith([], said), [true]);
  assert.deepEqual(rowsWith(["T-1", "T-3"], null), [false, false]);
});

test("what is saved about a customer is told in plain words", () => {
  const none = { quotes: [], pdfs: 0, pairs: [], invoices: [], messages: 0 };
  assert.deepEqual(foundParts(none), []);
  const [quote, pdfs, pair, invoice, messages] = foundParts({
    quotes: [4], pdfs: 2, pairs: [1, 2], invoices: ["T-1"], messages: 1,
  });
  assert.match(quote, /^1 quote \(#4\) will lose the name/);
  assert.equal(pdfs, "2 finished PDFs will be deleted.");
  assert.match(pair, /^2 invoice pairs \(#1, #2\) will be deleted/);
  assert.match(invoice, /and will be deleted: T-1\.$/);
  assert.equal(messages, "1 saved AI message will be deleted.");
  assert.match(warnings({ unread: [7], whole_name: false }).join(" "), /single word.*#7.*can't be undone/);
});
