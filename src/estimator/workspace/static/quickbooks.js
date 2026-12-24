// The page where the owner loads past invoices from a QuickBooks file, see past_invoices.py.

const PATH = "past-invoices";
const PAGE = 25;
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

export function savedList({ api, draw }) {
  let shown = { show: "all", page: 1 },
    asked = shown,
    latest = 0,
    view = { ...shown, invoices: [], older: false, newer: false, place: "", problem: "" };
  const show = (more) => draw((view = { ...view, ...more }));
  const failed = (error) => show({ show: shown.show, problem: sentence(error, "Try again.") });

  async function read(next) {
    const mine = ++latest;
    asked = next;
    try {
      const { count, invoices } = await api(PATH + "?" + new URLSearchParams(next));
      if (mine !== latest) return;
      if (!invoices.length && next.page > 1) return read({ ...next, page: next.page - 1 });
      shown = next;
      show({
        show: next.show,
        invoices,
        older: next.page * PAGE < count,
        newer: next.page > 1,
        place: placeOf(next.page, invoices.length, count),
        problem: "",
      });
    } catch (error) {
      if (mine !== latest) return;
      asked = shown;
      failed(error);
    }
  }

  async function leaveOut(ref, off) {
    try {
      await api(PATH, { ref, off }, "PUT");
    } catch (error) {
      return failed(error);
    }
    return read(asked);
  }

  return {
    open: () => read({ ...asked, page: 1 }),
    filter: (show) => read({ show, page: 1 }),
    older: () => read({ ...asked, page: asked.page + 1 }),
    newer: () => read({ ...asked, page: Math.max(1, asked.page - 1) }),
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

export function showSaved(box, invoices, { money, leaveOut }) {
  box.replaceChildren(
    ...invoices.map((invoice) => {
      const { title, about, notes, button, label } = savedRow(invoice, money);
      const text = element("span", title),
        change = element("button", button, "plain"),
        row = element("div", "", "result");
      text.append(element("small", about), ...notes.map((note) => element("small", note, "note")));
      change.setAttribute("aria-label", label);
      change.onclick = () => leaveOut(invoice.ref, !invoice.off);
      row.append(text, change);
      return row;
    }),
  );
}

// Made once. A save goes on when its window is closed, and the next window shows how it ended.
export function pastInvoices({ api, show, money }) {
  const $ = (id) => document.getElementById(id);
  let page; // the elements of the last window
  const list = savedList({ api, draw: (view) => drawList(page, view, { money, list }) });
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
    page.savedOlder.onclick = list.older;
    page.savedNewer.onclick = list.newer;
    steps.open();
    return list.filter("all");
  };
}

const IDS = [
  "pastFile", "pastCheck", "pastSave", "pastWorking", "pastProblem", "pastAnswer",
  "savedShow", "savedProblem", "savedInvoices", "savedPlace", "savedNewer", "savedOlder",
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

function drawList(page, view, { money, list }) {
  const saved = page.savedInvoices,
    buttons = () => [...saved.querySelectorAll("button")];
  const at = buttons().indexOf(document.activeElement);
  showSaved(saved, view.invoices, { money, leaveOut: list.leaveOut });
  // The button that was pressed is a new one now, or its row is gone.
  if (at >= 0) (buttons()[at] ?? buttons().at(-1) ?? page.savedShow).focus();
  page.savedShow.value = view.show;
  page.savedPlace.textContent = view.place;
  page.savedOlder.disabled = !view.older;
  page.savedNewer.disabled = !view.newer;
  page.savedProblem.textContent = view.problem;
}
