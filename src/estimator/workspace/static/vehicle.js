// The vehicle as fields. The server checks and compares them, see workspace/vehicle.py.
const boxes = {
  year: ["Year", 4, "2015"],
  make: ["Make", 50, "Ford"],
  model: ["Model", 50, "Mustang"],
  engine: ["Engine and trim", 50, "GT 5.0L"],
};

// The same text as the server writes, or it would drop the fields as typed over.
export const carText = (car) =>
  Object.keys(boxes)
    .map((key) => car?.[key])
    .filter(Boolean)
    .join(" ");

export const carBoxes = (car, esc) =>
  Object.entries(boxes)
    .map(
      ([key, [label, length, example]]) =>
        `<label>${label}<input data-car="${key}" maxlength="${length}" placeholder="${example}" value="${esc(car?.[key])}" autocomplete="off"></label>`,
    )
    .join("");

export const typedCar = (box) =>
  Object.fromEntries(
    [...box.querySelectorAll("[data-car]")].map((el) => [el.dataset.car, el.value.trim()]),
  );

export const yearProblem = ({ year }) =>
  !year || /^(19\d\d|20[0-4]\d)$/.test(year) ? "" : "Enter the year with four digits";

// Year and engine may be left out. Make and model must be there, or no job can be compared.
export const missingVehicle = (car) => !car?.make?.trim() || !car?.model?.trim();

export const NO_VEHICLE_WARNING = "Without make and model this job can't suggest its hours.";

export const vehicleGapText = (n) =>
  n ? n + (n === 1 ? " approved job has" : " approved jobs have") + " no make and model." : "";

// What the server keeps: four empty boxes take the vehicle of our own quote.
export const savedCar = (typed, quoted) => (carText(typed) ? typed : quoted);

export const toVehicle = (modal) => modal.querySelector('[data-car="make"]')?.focus();

// A refused save doesn't ask again. "Go back" does.
export function askOnce(ask) {
  let yes = false;
  return async () => (yes ||= await ask());
}

// Shows a question in place of the form. The form is hidden, not replaced, so everything typed
// is still there afterwards. The window takes no clicks for a moment before and after, so the
// second click of a double click neither answers the question nor reaches the form.
export function askInstead(modal, form, { box, go, back }) {
  const scroll = modal.scrollTop,
    open = new AbortController(),
    on = (el, event, act) => el.addEventListener(event, act, { signal: open.signal });
  let timer,
    answered = false;
  function hold(then) {
    clearTimeout(timer);
    modal.style.pointerEvents = "none"; // not inert: the owner may type right away
    timer = setTimeout(() => {
      modal.style.pointerEvents = "";
      then();
    }, 600);
  }
  for (const el of form) el.hidden = true;
  hold(() => back.focus());
  return new Promise((resolve) => {
    function answer(yes) {
      if (answered) return;
      answered = true;
      box.remove();
      for (const el of form) el.hidden = false;
      modal.scrollTop = scroll;
      if (!yes) toVehicle(modal);
      hold(() => open.abort());
      resolve(yes);
    }
    function goBack(event) {
      event.preventDefault(); // or the window closes and the form is lost
      answer(false);
    }
    on(go, "click", () => answer(true));
    on(back, "click", () => answer(false));
    // Escape, wherever the focus is, and the back gesture of a phone. A browser lets a page stop
    // only the first "cancel", so the key is caught too.
    on(modal, "cancel", goBack);
    on(modal.ownerDocument, "keydown", (event) => event.key === "Escape" && goBack(event));
    on(modal, "close", () => {
      open.abort();
      resolve(false);
    });
  });
}
