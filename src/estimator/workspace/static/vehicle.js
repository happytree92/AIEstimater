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
