// How the customer's PDF looks: the logo, the terms, how long a quote is valid, and part numbers.
const WIDEST = 600,
  HIGHEST = 240;

// The size that fits, never larger than the picture is.
export function fitted(width, height) {
  const size = Math.min(WIDEST / width, HIGHEST / height, 1);
  return [Math.max(1, Math.round(width * size)), Math.max(1, Math.round(height * size))];
}

// The number of days, or null for a quote without an end date.
export function daysOf(text) {
  const value = text.trim();
  if (!value) return null;
  if (!/^\d{1,3}$/.test(value) || Number(value) < 1 || Number(value) > 365)
    throw Error("Days a quote is valid: enter 1 to 365, or leave it empty.");
  return Number(value);
}

export function looksTools({ $, esc, message }) {
  let logo = "";
  function show() {
    $("logoShown").hidden = $("logoOff").hidden = !logo;
    if (logo) $("logoShown").src = "data:image/png;base64," + logo;
  }
  // Drawn again on white, as a small PNG. So any picture that the browser can open will do.
  async function read(file) {
    if (!file) return;
    if (file.size > 10000000) throw Error("Choose a picture up to 10 MB.");
    let picture;
    try {
      picture = await createImageBitmap(file);
    } catch {
      throw Error("This file is no picture that the browser can open. Try a PNG or JPG.");
    }
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = fitted(picture.width, picture.height);
    const draw = canvas.getContext("2d");
    draw.fillStyle = "white";
    draw.fillRect(0, 0, canvas.width, canvas.height);
    draw.drawImage(picture, 0, 0, canvas.width, canvas.height);
    const made = canvas.toDataURL("image/png").split(",")[1];
    if (made.length > 400000) throw Error("This picture is too detailed for a logo. Try a simpler one.");
    logo = made;
    show();
  }
  return {
    form(p) {
      logo = p.logo ?? "";
      return (
        "<h3>Customer PDF</h3>" +
        '<label>Logo<input id="logoFile" type="file" accept="image/*"></label>' +
        '<img id="logoShown" class="logo" alt="Your logo" hidden>' +
        '<button class="text" id="logoOff" type="button" hidden>Remove logo</button>' +
        '<label>Terms at the end of the PDF<textarea id="terms" rows="4" maxlength="3000">' +
        esc(p.terms ?? "") +
        "</textarea></label>" +
        '<label>Days a quote is valid<input id="validDays" inputmode="numeric" maxlength="3" placeholder="No end date" value="' +
        esc(p.valid_days ?? "") +
        '"></label>' +
        '<label class="choice"><input type="checkbox" id="showCodes" ' +
        ((p.show_codes ?? true) ? "checked" : "") +
        ">Show part numbers to the customer</label>" +
        '<p>Save, then <a href="api/settings/sample" target="_blank" rel="noopener">look at a sample PDF</a>. PDFs that you already made don\'t change.</p>'
      );
    },
    bind() {
      show();
      $("logoFile").onchange = async () => {
        try {
          await read($("logoFile").files[0]);
        } catch (error) {
          $("logoFile").value = "";
          message(error.message);
        }
      };
      $("logoOff").onclick = () => {
        logo = $("logoFile").value = "";
        show();
      };
    },
    values() {
      return {
        logo,
        terms: $("terms").value,
        valid_days: daysOf($("validDays").value),
        show_codes: $("showCodes").checked,
      };
    },
  };
}
