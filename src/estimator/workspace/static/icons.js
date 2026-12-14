const paths = {
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M18 6L6 18",
  arrow: "M4 12h16m-7-7 7 7-7 7",
  pen: "M4 20l4-1L20 7l-3-3L5 16zM14 7l3 3M12 20h8",
  box: "M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5",
  list: "M6 4h13v17H5V4h1M9 2h6v4H9zM9 11h6m-6 5h6",
  settings:
    "M9 5l1-3h4l1 3 3 1 2 3-1 3 1 3-2 3-3 1-1 3h-4l-1-3-3-1-2-3 1-3-1-3 2-3zM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  logout: "M10 4H4v16h6M9 12h12m-5-5 5 5-5 5",
  menu: "M3 6h18M3 12h18M3 18h18",
  history: "M4 10a8.5 8.5 0 1 1 1 7M4 4v6h6M12 7v5l4 2",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  copy: "M9 8h12v13H9zM5 16H3V3h12v2",
  car: "M3 10l3-6h12l3 6v8H3zM3 10h18M6 14h2m8 0h2M5 18v2m14-2v2",
  chev: "M6 9l6 6 6-6",
  spark: "M10 4l2.2 6.7L19 13l-6.8 2.2L10 22l-2.2-6.8L1 13l6.8-2.3zM19 2v6m-3-3h6",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2",
  sliders: "M3 7h3m4 0h11M3 17h11m4 0h3M6 5h4v4H6zM14 15h4v4h-4z",
  check: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M8 12l3 3 5-6",
  warn: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v6m0 3v.2",
  save: "M4 3h13l4 4v14H4zM8 3v6h8V3M8 21v-8h9v8",
};
export const icon = (key) =>
  '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="' + paths[key] + '"/></svg>';
document.querySelectorAll("[data-icon]").forEach((el) => (el.innerHTML = icon(el.dataset.icon)));
