// The page where the owner loads past invoices from a QuickBooks file, see past_invoices.py.

const PATH = "past-invoices";
const PAGE = 25;
const SETTLED = 500; // milliseconds
const FAILED = "The connection or the server failed. ";
const FLAGS = {
  amount: "An amount isn't quantity times rate",
  removed: "A phone number, e-mail address or VIN was removed",
  vehicle: "The vehicle isn't clear",
  estimate: "Another invoice has the same estimate number, or this one has several",
};

const number = (value) => value.toLocaleString("en-US");
const named = (count) => number(count) + (count === 1 ? " invoice" : " invoices");

export function cut(items) {
  const more = items.length - PAGE;
  return more > 0 ? [...items.slice(0, PAGE), "and " + number(more) + " more"] : items;
}

function together(refs) {
  if (refs.length < 2) return refs.join();
  const parts = cut(refs);
  return parts.slice(0, -1).join(", ") + (refs.length > PAGE ? " " : " and ") + parts.at(-1);
}

// 1. The answer to a check, or to a confirmation, in plain words

function firstSentence(count, saved) {
  if (!count) return saved ? "No invoices were saved." : "There are no new invoices in this file.";
  if (saved) return named(count) + (count === 1 ? " was saved." : " were saved.");
  return number(count) + (count === 1 ? " new invoice" : " new invoices") + " can be saved.";
}

export function answerParts(answer, saved = false) {
  const parts = [{ text: firstSentence(answer.new, saved), items: [] }];
  const add = (count, one, more, items = []) => {
    const text = number(count) + " " + (count === 1 ? one : more);
    if (count) parts.push({ text, items: cut(items) });
  };
  const { unchanged, changed, paired, refused, duplicates } = answer;
  add(
    unchanged,
    "invoice is already saved and stays as it is.",
    "invoices are already saved and stay as they are.",
  );
  add(
    changed.length,
    "saved invoice says something else in this file. The saved one is kept.",
    "saved invoices say something else in this file. The saved ones are kept.",
    changed,
  );
  add(
    paired.length,
    "invoice is skipped, because it was imported as PDFs.",
    "invoices are skipped, because they were imported as PDFs.",
    paired,
  );
  add(
    refused.length,
    "invoice can't be used.",
    "invoices can't be used.",
    refused.map(({ ref, reason }) => (ref ? ref + ": " : "") + reason),
  );
  const twice = "of invoices may be the same job twice. Leave out the extra ones in the saved list.";
  add(duplicates.length, "group " + twice, "groups " + twice, duplicates.map(together));
  return parts;
}

// What the server refused, in its own words. Without a clear answer nobody knows what happened.
const refused = ({ status }) => status < 500;
const sentence = (error, next) => (refused(error) ? error.message : FAILED + next);

// 2. Choose, check, save

export function importSteps({ api, draw, saved }) {
  let chosen, checked, view;
  let latest = 0; // the answer to an earlier file must not count for the next one
  let unclear = false; // whether the last save may have worked
  const show = (more) => {
    const usable = { file: true, check: !!chosen, save: false, button: "" };
    draw((view = { ...usable, working: "", parts: [], problem: "", ...more }));
  };

  function choose(file) {
    chosen = file;
    latest++;
    show();
  }

  function open() {
    chosen = undefined;
    // While it saves, the box is locked and the new window waits for the answer too.
    if (view.file) choose();
    else draw(view);
  }

  async function check() {
    if (!view.check) return;
    const mine = ++latest;
    show({ check: false, working: "Checking the file…" });
    let content;
    try {
      content = await chosen.text();
    } catch {
      if (mine !== latest) return;
      chosen = undefined;
      return show({ problem: "This file can't be read. Choose it again." });
    }
    if (mine !== latest) return;
    try {
      const answer = await api(PATH, { content });
      if (mine !== latest) return;
      checked = { content, checked: answer.checked };
      const button = answer.new ? "Save " + named(answer.new) : "";
      show({ save: !!button, button, parts: answerParts(answer) });
      if (unclear) saved();
      unclear = false;
    } catch (error) {
      if (mine === latest) show({ problem: sentence(error, "Check the file again.") });
    }
  }

  async function save() {
    if (!view.save) return;
    show({ file: false, check: false, working: "Saving the invoices…" });
    try {
      show({ parts: answerParts(await api(PATH, checked), true) });
    } catch (error) {
      const problem =
        error.status === 409
          ? "This is not the file you checked. Check it again."
          : sentence(error, "Check the file again to see what was saved.");
      show({ problem });
      if (refused(error)) return;
      unclear = true;
    }
    saved();
  }

  show();
  return { open, choose, check, save };
}

// 3. The saved list

export function savedRow({ ref, day, total, rows, items, off, flags, duplicates }, money) {
  const about = [number(rows) + (rows === 1 ? " row" : " rows"), items.join(", ")],
    notes = flags.map((flag) => FLAGS[flag]);
  if (off) notes.unshift("Left out");
  if (duplicates.length) notes.push("May be the same as " + together(duplicates));
  return {
    title: "Invoice " + ref + " · " + day + " · " + money(total),
    about: about.filter(Boolean).join(" · "),
    notes,
    button: off ? "Use again" : "Leave out",
    label: off ? "Use invoice " + ref + " again" : "Leave out invoice " + ref,
  };
}

function placeOf(page, shown, count) {
  if (!count) return "No invoices";
  const first = (page - 1) * PAGE + 1,
    last = first + shown - 1;
  return number(first) + (last > first ? " to " + number(last) : "") + " of " + number(count);
}

export function savedList({ api, draw, wait, now = () => performance.now() }) {
  let shown = { show: "all", page: 1 },
    asked = shown,
    latest = 0,
    reading = false, // the list that was asked for last
    busy = false, // with a change
    since = -Infinity, // when the list was drawn
    timer,
    view = { invoices: [], older: false, newer: false, place: "", problem: "", said: null };
  const show = (more) => {
    draw((view = { ...view, show: asked.show, busy, ...more }));
    tellWaiting();
  };
  // The second click of a double click must not hit what has moved under the pointer meanwhile.
  const tooEarly = () => reading || busy || now() - since < SETTLED;

  // The buttons look inactive for exactly as long as they are.
  function tellWaiting() {
    clearTimeout(timer);
    const early = tooEarly();
    wait(early);
    // Asked again then, because a timer may be a little early too.
    if (early && !reading && !busy) timer = setTimeout(tellWaiting, Math.ceil(since + SETTLED - now()));
  }

  // Whether there is something new to look at.
  async function read(next, said = null) {
    const mine = ++latest;
    asked = next;
    reading = true;
    tellWaiting();
    try {
      const { count, invoices } = await api(PATH + "?" + new URLSearchParams(next));
      if (mine !== latest) return false;
      if (!invoices.length && next.page > 1) return read({ ...next, page: next.page - 1 }, said);
      shown = next;
      reading = false;
      since = now();
      show({
        invoices,
        older: next.page * PAGE < count,
        newer: next.page > 1,
        place: placeOf(next.page, invoices.length, count),
        problem: "",
        said,
      });
    } catch (error) {
      if (mine !== latest) return false;
      asked = shown;
      reading = false;
      since = now(); // the button of a change that worked does the opposite now
      show({ problem: sentence(error, "Try again."), said });
    }
    return true;
  }

  async function turn(pages) {
    return tooEarly() ? false : read({ ...asked, page: Math.max(1, asked.page + pages) });
  }

  async function leaveOut(ref, off) {
    if (tooEarly()) return;
    const at = view.invoices.findIndex((invoice) => invoice.ref === ref),
      list = asked;
    // Another list that was asked for meanwhile has no such place.
    const said = (text, failed) => (asked === list ? { ref, at, text, failed } : null);
    busy = true;
    show();
    try {
      await api(PATH, { ref, off }, "PUT");
    } catch (error) {
      busy = false;
      const problem = sentence(error, "Try again.");
      return show({ problem, said: said(problem, true) });
    }
    busy = false;
    // In case the list can't be read again.
    const invoices = view.invoices.map((old) => (old.ref === ref ? { ...old, off } : old));
    view = { ...view, invoices };
    const text = "Invoice " + ref + (off ? " is left out." : " is used again.");
    await read(asked, said(text, false));
  }

  return {
    open: () => read({ ...asked, page: 1 }),
    filter: (show) => read({ show, page: 1 }),
    older: () => turn(1),
    newer: () => turn(-1),
    leaveOut,
  };
}

// 4. On the page. Everything from the file or the server goes in as text.

function element(name, text, className = "") {
  const made = document.createElement(name);
  made.textContent = text;
  made.className = className;
  return made;
}

export function showParts(box, parts) {
  box.replaceChildren(
    ...parts.flatMap(({ text, items }) => {
      const list = element("ul", "");
      list.append(...items.map((item) => element("li", item)));
      return [element("p", text), ...(items.length ? [list] : [])];
    }),
  );
}

function saidElement({ text, failed }) {
  const made = element("small", text, failed ? "said danger" : "said");
  made.tabIndex = -1;
  return made;
}

export function showSaved(box, invoices, { money, leaveOut, said }) {
  const rows = invoices.map((invoice) => {
    const { title, about, notes, button, label } = savedRow(invoice, money);
    const text = element("span", title),
      change = element("button", button, "plain"),
      row = element("div", "", "result");
    text.append(element("small", about), ...notes.map((note) => element("small", note, "note")));
    if (said?.ref === invoice.ref) text.append(saidElement(said));
    change.setAttribute("aria-label", label);
    change.onclick = () => leaveOut(invoice.ref, !invoice.off);
    row.append(text, change);
    return row;
  });
  if (said && !invoices.some(({ ref }) => ref === said.ref)) {
    const row = element("div", "", "result");
    row.append(saidElement(said));
    rows.splice(said.at, 0, row);
  }
  box.replaceChildren(...rows);
}

// A disabled button would lose the focus, and with it the place of whoever uses the keyboard.
export function showWaiting(buttons, on) {
  buttons.forEach((button) => button.setAttribute("aria-disabled", on));
}

// Made once. A save goes on when its window is closed. A window that is opened before it ends shows
// how it ended, a later one only the list.
export function pastInvoices({ api, show, money }) {
  const $ = (id) => document.getElementById(id);
  let page; // the elements of the last window
  const list = savedList({
    api,
    draw: (view) => drawList(page, view, { money, list }),
    wait: (on) => showWaiting([...buttonsIn(page.savedInvoices), page.savedNewer, page.savedOlder], on),
  });
  const steps = importSteps({ api, saved: list.open, draw: (view) => page && drawSteps(page, view) });

  return function open() {
    show("Past invoices from QuickBooks", "");
    $("status").before($("pastInvoices").content.cloneNode(true));
    page = Object.fromEntries(IDS.map((id) => [id, $(id)]));
    page.pastFile.onclick = () => {
      // Otherwise the browser says nothing when a corrected file with the same name is chosen.
      page.pastFile.value = "";
      steps.choose();
    };
    page.pastFile.onchange = () => steps.choose(page.pastFile.files[0]);
    page.pastCheck.onclick = steps.check;
    page.pastSave.onclick = steps.save;
    page.savedShow.onchange = () => list.filter(page.savedShow.value);
    const turned = async (turning) => (await turning) && page.savedTop.scrollIntoView();
    page.savedOlder.onclick = () => turned(list.older());
    page.savedNewer.onclick = () => turned(list.newer());
    steps.open();
    return list.filter("all");
  };
}

const IDS = [
  "pastFile", "pastCheck", "pastSave", "pastWorking", "pastProblem", "pastAnswer",
  "savedTop", "savedShow", "savedProblem", "savedInvoices", "savedPlace", "savedNewer", "savedOlder",
];

function drawSteps(page, view) {
  page.pastFile.disabled = !view.file;
  page.pastCheck.disabled = !view.check;
  page.pastSave.disabled = !view.save;
  page.pastSave.textContent = view.button || "Save invoices";
  page.pastWorking.textContent = view.working;
  page.pastProblem.textContent = view.problem;
  showParts(page.pastAnswer, view.parts);
}

const buttonsIn = (box) => [...box.querySelectorAll("button")];

function drawList(page, view, { money, list }) {
  const saved = page.savedInvoices,
    at = buttonsIn(saved).indexOf(document.activeElement),
    { said } = view;
  showSaved(saved, view.invoices, { money, leaveOut: list.leaveOut, said });
  saved.setAttribute("aria-busy", view.busy);
  // Every button is a new one now. After a change its row may be gone, so the message gets the
  // focus: pressing Enter again must not leave out the next invoice.
  buttonsIn(saved)[at]?.focus();
  if (said && !said.failed && said !== page.said) saved.querySelector(".said").focus();
  page.said = said;
  page.savedShow.value = view.show;
  page.savedPlace.textContent = view.place;
  page.savedOlder.disabled = !view.older;
  page.savedNewer.disabled = !view.newer;
  page.savedProblem.textContent = view.problem;
}
