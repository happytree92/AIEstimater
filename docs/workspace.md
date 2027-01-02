# Estimate workspace

For a first installation use the [Docker pilot guide](pilot.md). The local setup below is for developers.

## Local setup

Follow the [quickstart](../README.md#quickstart). Before starting Compose,
set `ESTIMATOR_WORKSPACE_PASSWORD` in the ignored local environment file
to enable the workspace. Use `ESTIMATOR_ADMIN_PASSWORD` for administrative
access. Generate separate random values of at least 16 characters each.
Omit unused variables. Never reuse service credentials.

Open <http://127.0.0.1:8000/workspace/>. Enter the administrator password to
configure the PDF header, hourly rate, tax percentage and technical guidance.
The owner password allows estimating. Access uses a password per role.
Sessions last up to eight hours in one API process and end on restart.
Keep development local with synthetic data. A private pilot needs HTTPS,
the external access gateway, a single worker and tested database recovery.

## How the customer's PDF looks

Under **Administration → Customer PDF** you set:

- **Logo:** any picture that your browser can open, such as a PNG or JPG. It is made smaller to fit.
- **Terms:** up to 3,000 characters, printed at the end.
- **Days a quote is valid:** the PDF shows the last day, counted from the day that you make it. Empty means no end date.
- **Show part numbers to the customer:** when off, the column is gone and the description has its room. A part
  number that is written in a description stays.

Save, then choose **look at a sample PDF** for an invented quote with your settings. Until you fill these in,
quotes have no logo, no terms and no end date, and part numbers show. PDFs that you already made don't change.

## Follow a revision

Use **Revisions → Branch from R…** to start a separate draft from an exported
revision. Its new number identifies the alternative. The heading points to
the parent. Original work stays intact. Each branch keeps the selected
document and its saved decisions. The assistant can read messages from
ancestors up to each selected export. Exports before 0.7.0 lack this cutoff
and start without inherited messages. Only one final pair across all
branches can be approved. The assistant excludes its own chain when finding
independent historical jobs.

On a chat message, open **Keep for this build**, edit the private decision
and select its purpose. Include it in local matching or record exclusions,
supplied parts, installed work or an open question. Edit the build decisions
to replace obsolete guidance. This action does not send text to a provider
or add a shop-wide rule.

Reopen the same estimate and use **Earlier conversation** to page through
older messages. New messages identify the most recent export. Expand a
change summary to review up to ten scope and line changes since that export.
Earlier exports without saved build notes still support line comparison.
The current draft and current build decisions drive local checks. Previous
messages and deleted work stay out of automatic private matching. Public
context still requires review before sending. A copy starts a new thread.

## Estimate a job

1. In administration, preview a UTF-8 inventory CSV and confirm import.
   Required headers are QuickBooks Item ID, Item Name, Sales Price and Taxable.
   Imports update matching IDs and retain omitted records. An import leaves
   saved quotes unchanged.
2. Start an estimate, enter the year, make, model, engine and job scope, then search inventory
   or add lines manually. Research is optional. Review source links, fitment,
   open questions and alternatives before selecting suggestions.
3. Verify quantities, prices, taxability and hours. Enter cost and markup when
   needed. Resolve missing decisions before export. The pricing engine computes
   the totals. Download the PDF and send it separately.
4. Reopen a draft to revise it. Each export preserves the PDF and the estimate
   as they stood then. Download earlier revisions from the history.

### Markup and card fee

An administrator sets these under **Administration**. Both start empty.

- **Markup on special-order parts.** Open **Details** on a part or material that
  is not in the inventory and enter your cost. The usual markup fills in. Change
  it on any line, or enter a selling price instead. Neither the cost nor the
  markup appears on the PDF.
- **Card fee.** Set the percentage, whether it applies to the total with sales
  tax or the subtotal, and whether the fee is taxed. Ask your accountant which
  is right for you. On an estimate, tick **Customer pays by card** to add it.
  The fee has its own row on screen and on the PDF.

- **Charge sales tax on labor.** On unless you clear the box. It sets the **Taxable** box on new labor
  lines, in the chat and on the page. Labor that you add to an estimate later is taxed like the labor on
  it, so a started estimate stays as it was. Version 0.11.0 and older tax new labor lines, and saving the
  settings there turns this back on.

An estimate keeps the fee it was given. After changing the setting, untick and
tick the box to use the new one.

## Quotes from the chat window

Quotes started in Open WebUI appear in **Estimates** as ordinary drafts. Open
one to make detailed edits, check fitment and export the PDF. The chat uses the
inventory, approved jobs, labor rate, tax, markup and card fee set here. The
chat always shows the latest saved version, including changes made here.

### Paste a parts cart

Fill a cart at RockAuto, then paste it into the chat. The app puts every part on the quote with its number, quantity and
cost, plus your usual markup. Without a quote in that chat, it starts one with the cart's vehicle and asks for the work.

- **Paste the link** that the site gives you for sharing the cart. The app opens that one page once and nothing else. Your
  administrator can turn this off with `ESTIMATOR_OPEN_CART_LINKS` (`PILOT_OPEN_CART_LINKS` in the pilot and Portainer).
- **Or copy the whole page and paste it with Ctrl+Shift+V.** A normal paste loses the quantities.
- **Paste it alone.** Words around it aren't passed on, and an amount or a second vehicle among them refuses the cart.
- **One vehicle, US dollars, no discount.** If anything isn't clear, or the rows don't add up, nothing is added.
- **A line that asks for the same part gets the cart's cost and quantity.** Your own selling price stays. If the app can't
  tell which line it is, the part gets a line of its own, and the reply says what may be on the quote twice.
- **A cart for another car adds nothing.** With another engine the parts are added, and the reply asks you to check.
- **A core charge** is a line of its own, without markup and with tax. In the chat it follows the quantity of its part.
- **Shipping** isn't in the cart. Tell the chat what it costs, without markup, or say “no shipping”.
- **Paste the changed cart again** to update costs and quantities. A part that you took out of the cart stays on the quote, and
  the reply names it.
- **Check that each part fits.** The site's fit notes, such as “with sport package”, aren't copied.

### Answer in your own words

Say prices and hours as you would to a coworker: “kit runs me 285, flywheel's 320 to the customer,
figure 9 hours”. The AI says which line each number is for, and the app takes the number from your words.

- **Price from** shows your whole sentence beside each number. Check it before you say yes.
- **A price or time that the app can't use leaves its line open,** such as “four fifty”, “440 to 460”, “$50
  off”, “10 to 12 hours”, or one price for two parts. The line shows your words, such as “Was
  $450.00, until you wrote …” or “Because you wrote …”, and the quote isn't finished until you settle it.
  Give a clear price, say “cost plus markup”, or say “never mind” or “keep the old price” to go back.
  If you called it a price, your cost alone doesn't finish it.
- **A cost shows as “your cost $285.00, plus 25 % markup”,** so you can see at once if it is on the wrong line.
- **You can give both your cost and your price.** The customer pays your price.
- **“Not used from your message”** below the quote lists a price or time that is on no line. If it names a
  line, that line waits too, also if the AI didn't react to it.
- A name that fits two lines, such as “pads” with front and rear pads, is asked about. Short names such
  as cam, alt, rad and trans are known.
- A price that you typed here is yours. A cost in the chat only goes beside it.
- One price goes on one line, unless you say “each”. For several of a part, say what one costs: “4 plugs at
  12 each”. The app asks about “4 plugs at 12”.
- **If the tax rate, labor rate or markup isn't set, the chat asks for it.** Answer there: “tax is 8.25%”,
  “labor rate 130”, “30% markup”. It counts for this quote only, and the reply shows your words and the rate
  that the app read. Your settings don't change. You can also change a rate for one quote this way.
- **Say a rate on its own.** Several in one message are fine: “tax 8.25%, labor rate 130, 30% markup”. With
  anything else in the message that the app doesn't understand, such as “8% tax, but he's exempt”, it asks
  again. “400 for labor” is no rate per hour. Say “130 an hour”.
- **Give the whole rate, not the change.** “Plus 10 an hour” or “2% more tax” is asked about. Say “the labor
  rate is 130”.
- **“30% markup on all parts” is for the whole quote.** For one line, name it. A line with a markup that you
  typed in the workspace keeps it, and the reply says which line.
- What you said for another car earlier in the chat doesn't count for the current quote.
- **After a discount, a bare number is asked about.** You say “knock 40 off the kit” and then “make it 30”. That can be
  the new price or the amount off, so the line waits. The same goes for a percentage and for hours. Say the whole price,
  such as “the kit is $420”. A number close to the old price, such as “460” for a $508 kit, counts at once. So does what
  is left: “1 hour”, after an hour off a 2-hour job.
- **A number that you reject is no price** in most wordings, such as “never mind the 450” or “450 is too much”. The app
  asks for the new one.
- **The number in a vehicle's name is no price,** such as the 1500 in “water pump on a 2018 Silverado 1500 5.3”. A 1500
  anywhere else still is, also in “Silverado 1500, water pump 1500”. In “water pump 1500 Silverado” and “Silverado
  1500 for the pump” it can be both, so the line waits.
- **Known limit: other words for these.** The app can still take a number for a price if you write the model in another
  way than the quote does, such as “Silverado LT 1500”, “2500” for a 2500HD or “BMW 328” for a 328i, if you write
  only its number, if the model is one digit, such as “Mazda 3”, or if you name another truck. The same goes for a rejection in unusual words. Your words stand beside each such price, and no quote
  goes out without your yes.
- **Known limit: the amount off.** The app doesn't work out a discount. If you answer “the amount off”, it still needs
  the whole price. “30 total” is refused too. Say “the kit is 30”.
- **Known limit: another part.** If you say yes to another part from the list, its list price replaces a price that you
  gave before. Give your price again.
- **Known limits.** Labor can't have a fixed price. It is hours times the shop rate, and with a price
  for it the line asks for the hours. If the AI doesn't react to a price without “$” that looks like a
  year, such as “kit 1999”, or to words without a number, such as “kit is free”, nothing is held. “No tax”
  needs a number: say “tax is 0%”. If you mention a price in passing, such as last year's, the part may wait
  for your answer.

### What the last job had

- **“Not on this quote: … also had …”** below the quote names the parts and materials that the similar past
  job was billed for and this quote lacks. It is the same job that the hours can come from, the newest if
  there are several. Nothing is added by itself. Say which to add, or “no belt”. A part that you say no
  to, or tell the chat to take off, isn't named again. “No” alone is about the parts that you were asked
  about, or that you see there. With two belts on the list, say which one. Saying yes to the whole quote
  also ends it for the parts that it named.
- **“Nothing similar on record”** stands above a new quote when no approved job did such work on the
  same make and model. A past job with several labor rows lends no hours, but this isn't said then.

### Look something up on the web

This needs an OpenAI key. If no past job covers the work, or if you say “look it up”, the chat can
search the web for the parts that the job needs, what fits, or what is often forgotten.

- **You see what it searched for,** word for word, and up to twelve findings with their links, below the
  reply. They are leads, not facts. Each linked page was found in the same search; open it to check,
  because it may not say what stands beside it. Findings are not on the PDF.
- **Only the vehicle and the work go out,** in words that you wrote in the chat and common shop words. If
  they hold anything else, a part number or more than 120 characters, nothing is sent and the reply says so.
  Say the job in a few words and ask again. A second search is for the same job, unless you name the change.
  A new quote in the same chat is searched once you name its job or vehicle, or say that it is another one.
- **Any part of a customer's name, a phone number, an e-mail address or a VIN stops it.** That goes for every
  customer on a quote in this chat, also one that you replaced.
- **What it doesn't recognize,** if you wrote it in the chat and the AI copies it into the job: a name that
  isn't on a quote as the customer, a short or lettered license plate (“8XYZ”, “KLM 48T”, “GR8 CAR”), a
  street or town without a house number, and a gate code with a letter in it (“A71”). Common plates such as
  “ABC 1234”, “12 Oak Street” and a code of digits alone are stopped.
- **Your prices stay here.** An amount you wrote is stopped, also in words. One that looks like a size can
  pass: “5.5”, “3.73” or “.030”, and a number before what it could count or name, such as “6 pads”,
  “95 gears”, “350 engine” or “rebuild 350”.
- **A search never gives a price or hours.** A finding that speaks of money or working time is left
  out, as far as the app recognizes it.
- **“part number from the web, check that it fits”** marks a line with a part number that only a web page
  named. Write the number yourself in the chat and a new line with it has no mark.
- **Limits:** one search in a reply and two for a quote. Each counts against the monthly limit in
  Administration, also if it fails. It can take a minute.
- **If nothing was looked up,** the line below the reply says why, and the quote goes on.
- “Local only” and “Anthropic” as the provider in Administration turn it off.
- **The AI's own words never hold a web address.** The app takes them out, and says “(link left out)”.

- **Trusted sites.** List up to 20 sites under **Administration**, such as a parts maker's. A finding there says
  “a site you trust”, and the search looks there first. Below the findings, the chat names the sites that aren't on
  your list. It never adds one by itself, and a finding from a trusted site is still worth a look.

### The vehicle from a VIN

Write the VIN in the chat and the quote gets its year, model and engine. The app asks NHTSA, the US road safety agency,
which is free. The reply says which vehicle it is, with a link to check it.

- **Only the VIN goes there.** The AI gets the vehicle and never the VIN, and the app doesn't save the VIN.
- **A VIN with a wrong letter or digit isn't sent.** The reply says so.
- **If NHTSA doesn't answer or doesn't know it,** the chat asks for the vehicle. Older cars, before 1981, have no such VIN.
- Your administrator can turn this off with `ESTIMATOR_LOOK_UP_VINS=false` (`PILOT_LOOK_UP_VINS` in the pilot and Portainer).

### Your own manuals in the chat

The chat reads the PDFs that you added under **Administration → Add reference PDF**. The title or a page must name the
model of the quote's vehicle, and a year range in the title must include its year.

- **Ask for a torque, a capacity or a procedure.** The app shows up to three places below the reply, each with a link to
  the page. The link needs the workspace sign-in. The AI doesn't see what the pages say.
- **A number from the AI that a manual has too gets a link to that page** instead of “(not checked)”. The number, its unit
  and the part's name must all stand together there. Any other number stays “(not checked)”. Open the page before you
  rely on it: the app compares words, and can't tell front from rear if the page doesn't.

### Hours and parts from a repair page

Open the quote in the workspace, enter the vehicle with its engine, and choose **Repair page**. Pick the PDF of one page
from your repair information, and tick the rows that the job needs.

- **The page is read on your server.** No AI gets it and nothing keeps it. A ticked row becomes a line of the quote, and the
  AI sees that line if you go on in the chat. **Don't attach such a page in the chat,** because the chat would send it.
- **A page for another year, model or engine is refused.** Rows for another engine are left out.
- **Hours that another operation already includes can't be ticked,** so they aren't on the quote twice.
- **Prices aren't taken.** Rows that the app can't read for certain are counted, so that you know to look at the page.
- **A scan has no text** and can't be read. Check that your provider's terms allow this use.

### Part numbers that look like phone numbers

The app takes phone numbers, email addresses and VINs out of what the AI reads. Ten digits in a row in the
part number column are a part number, so they show. With dashes, dots or spaces they count as a phone
number, and so do ten digits in a description.

### Check the fit

**“Check the fit of …”** below the quote names a part that may not fit this car. There is no PDF until you
say that it fits. The app asks when:

- the part comes from a past job on another year, engine or model, and no job on this car had it. A part that
  the AI picked from the parts list isn't asked about, unless the app doubts that it is that part. Neither
  is a part number that you chose yourself. “Not PB-77” and “PB-77 was the wrong one” don't choose it;
- you change the car in the chat and the part stays on the quote. Adding an engine or a trim is no change,
  unless the job that had the part was on another engine or trim. Premium, XLT, Lariat, SLT and SLE never ask;
- the AI sees something to check. It then says “The assistant says”.

Name the part: “the pilot bearing fits”, or “line 2 fits”. The app writes words that work below the quote. Say
“all parts fit” for all parts from past jobs where nobody entered the car. Name the others one by one, unless
the app just asked about all of them. “It fits” and “yes” work if the last reply asked only about that part. A
question, a “no” or the name of another line settles nothing. If you take the part off and add it again, the
app still asks. “Looks good” counts for the fit too, if the last reply showed the doubt and said nothing else
about a part. Otherwise the app asks once more. Here, give a reason under **Details**, **Fitment check**. **Accept this quote** works after that.
Another car, part number or name on the line asks again.

If you change the car here on a quote from the chat, or a copy of one, your yes no longer counts: accept it again
before the PDF. Another spelling, or filling in an empty engine or trim, keeps your yes.

- **Known limits.** A car that you change here, and not in the chat, asks for a new yes but checks no part by
  itself, so check the parts before you accept. Fluids and
  other materials are never asked about, unless a past job had it as a part. Neither is a part that the customer
  brings. An invoice from QuickBooks on another model counts only if the part number is in its item column. A year range
  in the name of a part, such as “2012-2020 F-150”, doesn't settle its fit.

### Your own job lists

Correct the parts of a big job once, then keep them as a list for the next one. All of it happens in the chat.

- **Save:** say “save this as my cam list”. The reply shows the name, the vehicle, the work and every
  line it saved. If a customer's name is in it, change the quote and save again.
  To correct a list, change the quote and save it again under the same name.
- **Prices and hours are never saved.** Neither is the customer. A quantity that you didn't accept or type is
  saved blank, and the reply says which.
- **A line with an amount, working time, a phone number, an e-mail address, a VIN or the customer in its name
  isn't saved,** and then nothing is. The reply names the line. Rename it and save again. A bare number,
  such as “springs 450”, can pass, so read the list that the reply shows.
- **Use:** a new quote for the same work, make, model and engine starts with the list, and the reply says so.
  The year may differ. If the quote or the list has no engine, or the work is only alike, the reply names
  the lists you have, and you say “use my cam list”.
- **The quote gets today's prices,** or asks for them. Quantities from the list are marked **Suggested**
  until you accept them.
- **What is already on the quote is left out.** If a part may be there under another name too, the reply says
  “may be on the quote twice”.
- **On another vehicle the part numbers are taken off,** and the reply says which vehicle the list was made
  for. That also happens if you correct the vehicle later, in the chat or on the page. Your own prices stay.
  On the page they go once you leave the vehicle boxes. If you close the page while the vehicle is only half
  typed, they stay off, also if you type the same vehicle again later.
- **Two lists with the same name:** the one for the vehicle on the quote is used. Otherwise the chat asks.
  “For the Tahoe” isn't taken for a list that was made for a Camaro.
- **A part number from the web** keeps its “check that it fits” in the list and on the next quote.
- **Forget:** say “forget my cam list”. It isn't used or offered any more. Say nothing
  else in that message, except for which vehicle: “delete the cam list parts” leaves the list alone.
- If a list covers the job, the chat doesn't search the web unless you say “look it up”.

### Sections

- For a big job, say “put the rings and the bearings under Short block”. Or fill in **Section** on a line
  here. Each section has its own subtotal in the chat, here and on the PDF. They add up to the subtotal.
- Lines without a section stand under “Other”. If no line has one, the quote looks as it always did.
- The AI may group a big job by itself, with a plain name.
- “Short block” and “SHORT BLOCK” are one section, spelled as on its first line.
- Lines keep their numbers in the chat when they are grouped. The PDF numbers them as printed.
- Moving a line to another section changes no price and needs no new yes.

### Outside work and several labor lines

- **Outside work** is what another shop does for you. Say “machine shop charges me 1400”, and the line
  gets the usual markup. The line says which markup it has.
- **A markup for one line:** “machine shop charges me 1400, mark it up 10%” or “10% markup on the machine
  shop”. The rest of the quote keeps its own. It works for parts too, and the line shows your words.
- That markup stays when you change the one for the quote, or the cost. “Usual markup on the machine shop”
  takes it back. So does another markup that you type in **Details**.
- “10% off” and “10% more” are asked about. “No markup” means none.
- **Say whose price it is.** “Charges me” is your cost, “bill him” is your price. “Machine shop 1400” can be
  both, so look at the line before you accept.
- **Each job has its own labor line and hours:** “18 hours out and in, 14 to assemble”. A number counts once.
  Later “15 to assemble” changes that line only.
- The PDF shows no cost and no markup.

### Several prices in one message

Write them in a list or with commas: “clutch kit 508, flywheel 349.99, 8 pistons 80 each”. Each price goes to
the line that its words name. One that isn't clear, such as “oil pump 180 or 190”, is asked about, and the
others stay.

### Work that may turn out to be needed

Say “if needed, resurface the flywheel, 85” or “the tensioner only if it's worn”. The line gets its
price like any other. It stands apart as “If needed, not in the total”, in the chat, here and in the
PDF. It is in no subtotal, tax, card fee or total.

- “Include the flywheel” puts it in the total, and “the flywheel only if needed” takes it out again.
  Here, tick **If needed, not in the total** on the line. Either way the quote needs a new yes.
- The AI can't decide this by itself: your words must hold a condition. The line shows those words, so
  check them before you accept.
- Without a price it stops nothing: the quote has a total and can be accepted. The line is left off
  the PDF, and the chat and **Before export** say so.
- A quote needs at least one line that is in the total.
- A part that the customer supplies costs nothing, so it can't be “if needed”.
- A copy and a template keep the mark. A comparison with an invoice doesn't count the line as quoted.

### Two versions and a budget

- Say “make a second version with stock heads”. The chat copies the whole quote, with every price, under a
  new number, and your changes go to the copy. The first one stays as it was and keeps its yes.
- The chat works on the newest version only, and a yes there counts for that one. Open the other one here to
  change it or make its PDF. The list of estimates shows the name of a version.
- Say “his budget is 15 grand”. The reply then shows how much is left after tax, or how much the quote is
  over it. The budget changes no price and is never on the PDF. “Forget the budget” takes it off.

### The PDF in the chat

After your yes, and once the quote has a customer name, the chat shows **Open the PDF**. The link needs no sign-in, so it
opens on a phone too, and works for 24 hours **for everyone who has it**. Write “show the quote” for a new one. A change to
the quote needs a new yes, and then there is a new PDF.

### Accept a quote

A quote from the chat can hold values that nobody typed: hours and prices from past
jobs, and quantities that the AI picked. They count in the total and are marked
**Suggested**, with the job they come from. There is no PDF until you accept the quote.

The app picks the past job itself, and leaves a line open if it isn't sure:

- **Hours** come from an approved job on the same make and model that did the same work, no more and
  no less. “Clutch and flywheel” gives nothing for a clutch alone, and “pads and rotors” nothing for
  pads. “Front brakes” fits either. Front or rear must be the same on both, or named by neither, and
  one side never gets the hours of both.
- **Only a past job with one labor row suggests hours.** They were for everything that the title and
  the row name together. A row that only says “Labor” or “Mechanic rate” names nothing, so then the
  title says it. A shorter name, such as “axle” under “Left front CV axle”, is the same thing. An item such
  as “Diagnostic labor” counts as work too, so call plain labor just that.
- **With several jobs** you get the middle one, and the quote says how many took exactly as long. The
  same engine and the same side come first. If the quote has no engine and the jobs have different ones,
  the app asks.
- **A price** comes from the parts list, then from the last invoice with the same part number, then
  from a part with the same name on the same model and engine. The quote names that vehicle.
- **A part number in the name of a line** finds a price only if the parts list or the newest invoice has
  every other word of the line in its name too. Plural or not is the same, and so is the order.
  - “Bearing PB-77” finds “Pilot bearing”. The number alone is enough, and so is a number in the column
    for it, unless the names share no word at all.
  - A count before the name and the words of the quote's own vehicle don't matter: “8 spark plugs SPK-7”,
    also “8x”, “(8)” or “qty 8”, and “F-150 water pump WP-21”. Neither do “part no.”, “part number”, “P/N”,
    “PN” or “#” right before the number.
  - “For” counts like every other word, so “Gasket for WP-21” doesn't find “Water pump with gasket”. Only
    “for” with the quote's own vehicle at the end doesn't matter: “Spark plugs for my F-150 SPK-7”. With
    “for” right before the number the app always asks.
  - The app asks when the line says more than the record: “Pilot bearing, replaces PB-76”, “Pad clips, fits
    BP-501”, but also “OEM water pump WP-21”, or “Front brake pads BP-501” for “Brake pads”.
  - It asks for two part numbers in one name, unless the record has the second one too, after the same word:
    “PB-90 Pilot bearing, replaces PB-76”, typed as it is listed. An oil grade (5W-30), an engine
    size (5.0L) or a range of years (2011-2017) is no part number.
  - If the line and the record both name an oil grade, it has to be the same one, also for a part that the AI
    picks. “5W30” is the same as “5W-30”. Engine sizes in liters and ranges
    of years work the same way.
  - It also asks when the list or the invoice has only the number and no name, and the line says more
    than the number.
  - A line may say less than the record: “Intake manifold INT-4” finds “Intake manifold gasket set”. The
    number is that part's, and the quote shows the record's own name.
- **A part that the AI picks from the parts list** follows the same rule if the line has a part number.
  If the line says more than the list, it stays open, and the AI asks you which part it is. A name copied
  from the list is fine, and so is a line without a part number.
  - A size or type with a digit in it is fine if the list has it too: “H11 headlight bulb” for “Headlight
    bulb H11”. The line has to say every word that the list has before it. So “Pilot bearing PB-76” is not the
    part listed as “Pilot bearing, replaces PB-76”, and “Water pump WP-21” is not “Gasket for water pump WP-21”.
- **An older price is never used** when the newest invoice for that number has another name.
- **The price of a set**, such as “Spark plugs” or “Engine oil” billed as one, is only for a quantity
  of one, also after you accepted it. With another quantity the app asks. The same goes for a row
  billed as one that only has a part number, or on a job from before the app asked what each row is.
- **Rows that give nothing:** a free part or one that the customer brought, a row with a quantity
  or amount of zero, and a row that is still marked as unknown. A job without its vehicle gives
  neither hours nor a price by name. Enter both in **Review invoice pairs**.
- **Invoices from a QuickBooks file** count as past jobs too, and the quote names them as “Invoice 1042
  (QuickBooks)”. A price by part number doesn't need the vehicle. A price by name and hours need the make
  and model in the file. Hours need one labor row that names the work, because the invoice has no title.
  Its rate has to be from half to one and a half times your labor rate, so “Labor, 1 x 1,100.00” is a price
  and not one hour. Without a labor rate in the settings, none of these invoices gives hours.
  An invoice that shares its estimate with another gives no hours, and neither does one with a note that
  says more than the labor row. A row that only has a part number may be a set. An invoice that you left
  out gives nothing.
- **The newest day comes first.** A pair has the day of the same invoice in the QuickBooks file, if that
  was saved before the pair. Otherwise it has the day of the estimate PDF from this app. A pair of two
  uploaded PDFs has none then, and comes last. An
  invoice in both places counts once, as the pair, unless you rejected the pair. So does a possible duplicate.
- Below the quote you see it when a past job was on another year or engine.
- A suggestion that you cleared stays away until the vehicle or the work changes.
- **Known limits.** Different names for the same work get nothing, such as serpentine belt and
  drive belt. A few short names are known, such as alt, rad and trans. Another word in the title, such as a customer's name, counts
  as more work. Put only the vehicle and the work there. A shorter title is taken as the same thing,
  so with the title “Clutch” and the row “Clutch slave cylinder” the hours count for the cylinder.
  A model name that is also a part, such as Element, counts as the vehicle, so “Filter element” is only
  “Filter” there. “Spark plug, replaces SP-8” gets the price of SP-8 if that is listed as “Spark plug
  (replaces SP-6)”, because every word is there. For the same reason “Clips for brake pads BP-501” gets the
  price of “Brake pads with clips for F-150”.
  A listed name that starts with the number of another part can lend its price to that part: with
  “WP-21 water pump gasket” on the list, whose own number is WG-5, “Water pump WP-21” gets the price of the
  gasket if the AI picks it. The quote then shows the name of the gasket, so check the name before you accept.
  A part that is listed without a price and without its oil grade can get the last price of another grade.

To accept:

- **In the chat,** say “looks good” or “yes” right after the quote is shown. You can also
  accept one line, such as “the hours are fine”. If the last reply didn't show the quote, or
  the quote changed since, it is shown again first. Only a plain yes counts: with a
  question, a change or a condition in the same message nothing is accepted, and accepting
  single lines doesn't accept the quote.
- **Here,** check the marked boxes and press **Accept this quote**. The button works once
  every line has a price. Type over a suggested value to use your own. Ticking **Hours
  confirmed** takes the suggested hours of that line.
- A later change in the chat needs a new yes, except to the customer's name. Your own
  edits here don't, except when a line goes into the total or out of it as “if needed”.
- **Save a copy** always waits for a yes of its own, also when the quote was accepted. A new job
  from history and a branch keep waiting if the quote does. Accepting a copy doesn't accept the
  quote it came from.
- Quotes made in the chat before this version can be exported as before, until the chat
  changes them.

## Estimating assistant

Open **Estimating assistant** in a new or saved job. Opening saves the draft.
Start with a vehicle, the proposed work, what is already installed and
what the customer supplies. For example, try a fictional coupe with a
customer-supplied radiator and ask “What supporting parts should I check?”

1. Choose **Local check only** for private matching. The assistant compares
   approved jobs, inventory wording and reference pages. A wording match
   never proves compatibility.
2. With research enabled, review the editable vehicle, question, context
   and public instructions. Remove any sensitive details. Send the request
   to prepare a proposal. Web search runs at the provider's discretion.
   The reply reports provider activity and any returned citations.
3. OpenAI can request inventory and approved invoice component names. The
   server maps matching descriptions to a fixed vocabulary. A second call
   reviews these categories with web tools disabled. Clear **Allow component
   review** to skip it. Each attempt counts against the monthly limit.
   If the second call fails or exceeds the cap, review the initial answer.
   The last three public exchanges supply editable context. For answers
   refined with local evidence, only the sent question carries forward.
4. Review the proposed group. Duplicate, optional and conflicting items
   can stay unselected. Check the source on each line. Expand local checks
   for inventory alternatives, reference pages and approved history.
   A new reply replaces the current proposal. Confirm historical hours
   separately. Save important constraints in private build decisions.
5. **Preview selected changes** shows the affected lines and totals. An
   incomplete draft shows a priced subtotal when available. Check the box
   for changes to existing lines, then **Apply reviewed changes**. A changed
   draft invalidates the preview. An edit saved in another tab blocks the save.

### Revise a draft

Try “Replace clutch with street clutch” or “Make line 2 customer supplied”.
Separate commands with a semicolon or a new line. Select the affected line
for each change. Local matching understands remove, replace and supply
requests. External research can interpret other phrasing and suggest changes.
It sees the approved question. The workspace identifies possible matches
locally. Unresolved targets stay skipped. Try a line number instead.

A replacement keeps the line type, tax setting and existing fitment checks.
It clears the old code, quantity, pricing, catalogue link and prior fitment
approval. Recheck reference details. Customer-supplied conversions clear
billing inputs. A replacement also drops suggested values. Removing a line removes its details. Only the current
draft changes. Already exported revisions are frozen.

### Private build decisions and memory

Open **Build decisions** to record intended use, installed components,
supplied parts, inclusions, exclusions and open questions. These autosave
with this draft. List separate components with commas. Included work helps
local matching. Open questions and possible scope conflicts appear during
checks and before PDF export. Wording differences can miss a match.

Use **Shop checklist** to confirm a note for future jobs. A preference
appears in the checklist. A standing rule also prompts for review before
export in the workspace. They are reminders for the estimator. An admin
can edit or remove lines in the private checklist. Keep the `[rule]` prefix
to retain a reminder. Use public instructions only for guidance safe to
send to a provider.

The assistant displays the latest 20 saved turns. Copying an estimate
leaves behind build decisions and chat. These stay outside PDF snapshots.
Review selected line descriptions for private information before export.

### Labor recommendations and sourcing

For older pairs without classifications an administrator can mark
invoice rows where quantity represents hours. Save the units. Clear a
checkbox and save again to correct a classification. These labels leave the
original invoice and reviewed amounts intact.

The assistant uses up to three locally matched jobs. At least two distinct
jobs must have the same normalized task description marked as hours. Repeated
task rows within a job are summed. The current estimate and sibling revisions
of the same job cannot provide extra observations. Check the source jobs,
range and median. Select an existing matching labor line or confirm a new
line before applying. The current estimate supplies the hourly rate.

Use **Find supplier options** to preview a public sourcing request.
Check linked pages for fitment, pricing and stock. **Compare supplier quotes**
calculates costs for up to three manually verified offers in the panel.
Enter zero for free shipping. Missing shipping stays unknown. Offer details
are temporary and never set a selling price automatically.

### Administration

The private checklist is displayed locally. Public instructions are visible
to the owner and go to the selected provider. Save changes to apply them.
Load an earlier instruction set from the last ten changes and save to restore.
The packaged [automotive instructions](../src/estimator/workspace/automotive.md)
cover technical judgment. Code controls the data boundary, allowed response
fields, price calculations and export checks.

## Data boundaries

Research sends the approved technical fields and public instructions to the
model provider with public web search available. Use technical details only.
Omit names, contact details, vehicle identifiers and confidential information.
Basic filters cannot detect every identifier. The app does not attach customer
fields or raw catalogue rows. OpenAI component review sends only the fixed
category names described above as local evidence. Model suggestions cannot supply numeric pricing inputs.
Check evidence yourself. Search results may be missing or incomplete.

A parts cart that you paste into the chat isn't sent to the model provider: a note takes its place, without
prices, link or address. The chat window keeps your paste, and whoever has the link can see the cart. Delete
the chat when the quote is done. The quote stays. The estimating assistant here refuses a pasted cart or its
link, also with **Local check only**, and stores nothing of it. A few lines cut out of a cart look like your
own list and are sent as one.

Private drafts, inventory, settings and exports live in the application database.
Keep them and all backups outside Git. Customer share links are unavailable.

## Compare a quote with an invoice

This is about one job at a time, for **Job history**. Hundreds of past invoices without their quotes
[load from one file](#load-past-invoices-from-quickbooks). Job history doesn't show those.

1. Sign in as admin. In **Job history**, choose **Import a QuickBooks pair**.
   To record actuals for a workspace estimate, open its **Revisions** and
   select the exact sent revision. Supply only the final invoice in this case.
2. Use numbered QuickBooks text PDFs, each up to 5 MB and 20 pages. Check
   vehicle and customer against the originals, then label the job by vehicle
   and work. Enter the year, make, model and engine in their boxes. A job from one of
   our own quotes takes the vehicle of that quote if you leave all four empty. Confirm descriptions, quantities, line amounts, subtotals and
   totals. Use the invoice total before payments. Correct extraction errors
   and explain changes. An exported estimate stays frozen.
   The item name or part number has its own field, apart from the description.
   When a document prints no description, the item name fills both. If the two
   columns run together, the item is left blank for you to enter. A quote may
   keep a zero-quantity line for work that was not priced yet.
   A quantity is filled in only when quantity times rate gives the amount.
   Rows with something missing stay in the list with blanks, and cannot be
   saved until you complete them. **Check** notes above the rows name text under
   a row that was left out. A no-charge line may need its quantity entered.
   Each invoice row also gets a type from its wording: part, material, labor
   hours, fixed service or fee. For a pair made from an app estimate, a line
   with the same name keeps its type from that estimate, and labor counts as
   hours only at the quoted hourly rate. Correct what is wrong.
   A labor row reads “Labor: 11 hours”. If it says 1 hour for a flat price,
   choose **Fixed service**. A row that isn't clear stays **Unclassified**.
3. Confirm once. This saves original evidence and reviewed fields in the
   private database. Preview alone does not save anything. Duplicate invoices
   and repeated use of one revision are blocked.
   If the make or the model is empty, the app asks once before it saves or approves:
   "Without make and model this job can't suggest its hours." **Go back** keeps
   everything you typed. **Save anyway** or **Approve anyway** goes on without them. The year
   and the engine may stay empty. The app also asks when the make is only in the model box,
   such as "Ford F-150". Put it in its own box.
4. Open **Job history → Review invoice pairs**. The owner or administrator
   can inspect the saved pair, confirm customer acceptance of that revision
   and approve the final invoice together. A pair with an unclassified row
   can't be approved. Reject a pair to keep it private to this review queue.
   Existing pairs start pending after upgrade.
   The list shows each job's vehicle, and marks a job without one **No make and model**.
   An administrator can enter or correct it here at any time. An approved pair stays approved.
   This list and **Job history** say how many approved jobs have no make and model. Open a
   marked job in **Job history** and choose **Add the vehicle** to fill it in.
5. Search **Job history** by job label or description. The difference is
   billed total minus quoted total. **Check history** in a draft searches
   locally, even without a provider call. It flags invoice descriptions
   missing from similar estimates. Decide whether any apply. Adding a line
   requires choosing a type. Check the description for private text and
   enter fresh quantities and prices before export.

Only one pair per app estimate can guide other jobs. For PDF imports the
estimate reference identifies the chain after trimming and case folding.
Different reference numbers count separately. Withdraw the old approval
before approving a replacement. Withdrawal removes future lookup and reuse.
It does not erase saved lines, previous conversations or exported documents.
Close any open suggestion panels after changing approvals.

### Correct or reprocess a pair

1. In **Job history → Review invoice pairs**, open the pair. If approved,
   withdraw approval first. This immediately stops reuse.
2. As administrator, choose **Correct lines or classifications** to keep
   previous edits or **Reprocess stored PDFs** to run extraction again.
   Compare the new rows with the previous review. Reprocessing sorts the rows
   again by their wording. Closing without saving leaves the last review intact.
3. Mark only quantities billed in hours as **Labor hours**. Use **Fixed
   service** for flat charges. Mark shop charges as **Fee**. A fee never
   appears as missing work or an increased quantity on another job. Choose a
   type for every row, or the pair can't be approved. No category sets a
   price. Enter a reason, verify both documents and save. A conflict requires
   refreshing the pair.
4. Check **Earlier reviews** for the previous values. Approve the new
   review separately. Refresh any open suggestions before using them.

This preview targets Linux and standard, text-based QuickBooks layouts.
Wrapped text is rejoined within a page. A description that continues onto the
next page is cut short, so check the last row of each page. Section subtotals
are skipped. Older pairs hold the item and description together.
Choose **Reprocess stored PDFs** to separate them. Multiple final invoices, credits, OCR and
replacement source files are unsupported. For extraction limits and data
separation, see [ADR-0034](adr/0034-confirmed-job-history.md).

### Check pairs approved earlier

Earlier versions could approve a pair with unclassified rows. Those pairs keep
working, but the chat can't use the hours on those rows. **Review invoice
pairs** shows “To check” on each one. To fix a pair, withdraw approval, choose
**Reprocess stored PDFs**, check the rows, save and approve it again. If you
corrected the pair by hand before, choose **Correct lines or classifications**
instead, because reprocessing starts from the PDFs again. Only an administrator
can do this. Without that sign-in, leave the pair approved.

## Check quantities and fitment

History checks show up to three matching jobs. When both imported estimates
and exported revisions match, at least one of each is shown. Increased
quantities are advisory. Repeated descriptions are grouped within each
document. Check units, wording and job scope before changing a quantity.

In **Details**, expand **Fitment check** to record a technical source, its
part number and any concern. Differences in part numbers (ignoring case
and outer spaces) or an open concern block export. A suggested code with
several inventory matches also starts with an open concern and no price.
Correct the discrepancy or record the reason for accepting the alternate.
The owner makes the fitment decision. A matching number alone cannot
establish compatibility.

Changing the vehicle, item type, description, number, technical reference
or concern requires a fresh decision for an outstanding conflict. Saving a
copy clears overrides. Pricing changes preserve the decision. References
and reasons stay in private drafts and frozen records, outside the customer
PDF and model request. Anyone with estimating access acts as the owner.

## Private technical references

1. Under **Administration**, choose **Add reference PDF**. Supply a title
   and edition. Upload an authorized, unencrypted PDF up to 20 pages and
   5 MB. Check the text page count and confirm. Identical files are rejected.
2. In line **Details**, expand **Fitment check**. Search by part number,
   phrase or document title. A blank query browses recent uploads. Up to
   40 matching pages appear. Download the original to verify diagrams or
   any text lost during extraction. Image-only pages have no OCR.
3. Choose **Use this page** to cite the document and PDF page. Enter the
   number you verified in the source. Check any discrepancy before export.

The library supplements owner judgement. It does not identify compatible
parts automatically. Searches are local. The app never sends reference
pages to the provider. Keep private material out of the external job brief.

When a brief is present, the draft check looks for words from the work
in the job label or original quoted lines. A vehicle match or a word
that appears only in the final invoice is insufficient.

When the draft has a year, make and model in their boxes, only past jobs on the same
vehicle count. A job label is never read as a vehicle, so a job without its own fields
is skipped. Enter them in **Review invoice pairs** if an expected job is missing.

- Capitals, spaces and hyphens don't matter: F-150 is F150. Chevy is Chevrolet, VW is
  Volkswagen and Mercedes is Mercedes-Benz.
- A year or engine that only one side gives doesn't make it another vehicle. Two
  different years or engine sizes do.
- The number must match: an F-150 is not an F-250, and a Silverado 1500 is not a Silverado.
- The trim belongs in the fourth box, such as XLT 5.0L. A common trim behind the model
  counts the same, and so does HD on a 2500. Two different trims are treated like two engines.
- The make may stand in the model box too, such as Ford F-150.
- A longer model name is another version, because it may be another model: Camry and Camry
  Solara, Transit and Transit Connect.
- **Known limits.** An engine in other words is another engine, such as V8 and 5.0L, or a trim
  without an engine and an engine size. Dodge Ram 1500 and Ram 1500 are two makes, and
  3 Series is not 328i. A common trim or a year that only the quote
  or only the past job gives isn't always said, such as Elantra GT and Elantra. Check the job
  shown with each prompt.

Typing in the boxes writes **Vehicle on the quote**. A text that was there before stays until
make and model are filled in. You can still change that text, but
then the boxes are cleared, because the app can't read a vehicle from a text.
**Job history** searches every vehicle. A draft with empty boxes matches on the work alone, except
in the assistant, which needs them to suggest past work. In the chat the AI
also sees jobs on another vehicle, and is told what differs. Values come only from the same model. Matching uses
words and simple plurals. Different names for the same component can
miss. Try another term in **Job history** for a broader search.

Research accepts part identifiers separately from prose. Numeric suggestions
in descriptions or questions are rejected. Enter quantities and hours after
selecting items. Automatic price lookup requires one catalogue item with a
matching name or SKU, preserving punctuation and ignoring case. Verify
unmatched codes manually.

### Automotive terminology

Job history recognizes common performance terms such as gearbox and
transmission, turbo and turbocharger, and FMIC and front-mount intercooler.
Related terms appear with the matching job. Always check the application
and original documentation. A search match never substitutes a part number,
rewrites invoice descriptions or supplies a price.

A matching part number on the quote means the invoice line is not new work,
even when its description changed. The same description with a different part
number is shown as a change. Item names in words, such as Flywheel
resurface, are shown and searched together with the description.

## Testing history suggestions

After confirming at least two different estimates with final invoices, open
**Administration → Test history suggestions**. The admin-only
`POST /workspace/api/history-check` reads up to 50 recent approved pairs
locally and returns counts. It makes no model calls and changes no records.

For each job, the check uses the original quoted descriptions as a stand-in
for the work request. It excludes the job itself and other revisions of the
same app estimate or imports with the same estimate reference. It compares
up to 20 distinct suggestions against the additions on the withheld invoice.
Rows classified as fees are left out of both sides. The check matches on
work only and does not apply the vehicle filter used in a draft.

- **Invoice additions anticipated** shows how many actual additions were suggested.
- **Suggestions that appeared on the invoice** shows how many suggestions were billed.
- **No examples** means the denominator was zero.

Jobs without a similar match still count toward missed additions. Differences
in wording or later scope changes can affect scores. Other jobs may be newer
than the job being checked, so this measures similarity across the sample.
It cannot tell you how often a future quote will be right.

## Assemble a repeat job

- **Find parts** ranks exact SKU and name matches first. Search by code,
  name or description, then use **Show more** beyond 40 matches. Select a
  row to stage it. Change its quantity, search again and add the selection
  together. The import reads units from selling notes such as "sold by the
  quart" in the description or SKU. Anything else is listed as `ea`, so check
  items sold as sets or pairs. The draft opens a warning for repeated part numbers. Confirm
  current availability with the supplier. Inventory import previews count
  omitted IDs so you can check old inventory. Omitted items remain usable.
- **Job templates** searches approved exported revisions by vehicle, job brief or
  estimate number. Export a representative job once to reuse its work.
  Choose a revision, then check just the lines needed. Current inventory
  supplies prices for matching IDs, codes and units. Check all copied text,
  quantities, applicability and tax flags. Unmatched items require review.
  Re-enter manual prices. The current draft retains its customer, vehicle,
  hourly rate and tax rate. Previous hours require fresh confirmation.
- In the template dialog, additional work from similar approved invoices
  is optional. Matching uses the current brief or the source brief when
  blank. Select a type for each addition and supply its quantity and price.
  The source revision and original invoice evidence remain unchanged.
- While inputs are incomplete the checklist shows the subtotal of priced
  lines before tax. Complete all checks for final totals and PDF export.
- A saved draft can be missing its tax rate. It opens and saves, but has no
  total and no PDF until you enter the rate under **Pricing**. In the chat it takes
  the rate from Administration if one is set.

## Import a batch of historical jobs

In **Administration → Import multiple pairs**, select 2–50 PDF files.
Choose an estimate and invoice by filename for each job. Verify the
documents belong together, check extracted lines, and confirm separately.
**Back to queue** preserves pending files and discards the current edits.
After confirmation both files leave the queue. Closing discards pending
selections and keeps all confirmed pairs. Each file has the same size and
page limits as single imports. Use the revision history for app exports.

### Synthetic retry check

In a test stack enable research and set the monthly limit to zero. Start
a fictional job and preview a question. Change the vehicle, rewrite the
question and remove the previous context. Send and check that the limit
message appears with all three edited fields intact. The transcript and
quote must stay unchanged. With a simulated provider, repeat with a failed
response followed by a success. Check that retry sends the edited fields
and that reopening shows the sent question.

## Customer privacy

- **The customer's name stays here.** When you write “for Mike Jones” or “customer: Mike Jones” in the chat, the
  app puts the name on the quote and sends the AI `[name]` instead. Phone numbers, e-mail addresses, VINs and
  street addresses stay here too. You still read the name in the replies.
- **If a name isn't picked up,** write “customer:” and the name. That always works, and it also corrects a name.
  An unusual name somewhere else in a sentence may still be sent.
- **Messages to the AI are deleted after 90 days.** So are the estimating assistant's earlier conversations.
- **Delete a customer** under **Administration → Customer privacy**. Find the name, read what would go, tick the
  box and delete. The quotes stay with their prices, but without the name, address and notes. Finished PDFs, invoice
  pairs, saved invoices that name the customer and their AI messages are deleted for good.
- **Other customers stay.** One with a longer name, such as “Mike Jones Towing”, keeps everything. If another
  customer's quote mentions the name, it goes from that quote, but not from a PDF that you already made for them.
- **Delete one invoice** in the saved list, or one pair under **Review invoice pairs**.
- **What the app can't delete:** older backups, your QuickBooks files, and the chats in the chat window. Delete
  those chats there. If you load the same file again, its invoices come back.
- **Five wrong passwords** block the sign-in to the workspace for 15 minutes. Who is signed in stays signed in. The
  chat window has its own sign-in, without this block.

## Load past invoices from QuickBooks

**Use invented invoices only for now.** A saved invoice can be left out, replaced or deleted for good. Older
backups still have it.

Quotes suggest prices and hours from the saved invoices that you haven't left out. Sign in as admin and
open **Administration**. Below the imports of parts and of PDF pairs is **Past invoices from
QuickBooks**.

1. In QuickBooks Online, open **Reports**, then **Sales by Product/Service Detail**. Choose all dates, and
   export it as CSV. Choose that file here as it is. The app finds the headings by itself and needs the
   number, the date, the amount, and the product or the description. Sales by Customer Detail works too.
   Such an export has no sales tax, so its totals are before tax. The app never keeps anything from the
   customer's column. It does keep the descriptions, so look for names in them. In Sales by Product/Service
   Detail the product stands above its rows. The app uses it only if the customer stands in every row, and
   none has the name of a product. Leave that column in: without it no hours are read.
   A file in the [app's own layout](#layout-of-the-past-invoices-file) works as before. The page has an empty example.
2. Choose **Check file**. The answer says what is new, already saved, different from what is saved,
   imported as PDFs, refused and why, or possibly there twice. Nothing is saved yet. Lists show the
   first 25, the counts are complete.
3. Choose **Save … invoices**. If the connection fails meanwhile, check the file again. It shows
   what was saved.

The page sends a file of any size, and the server refuses one with more than 20 MB.

**Saved invoices** shows them below, the newest day first and 25 at a time, with up to three of the
items with the highest amounts. **Show the rows** opens everything that was read. **Find** looks for words in
the number, rows, notes and vehicle. On the same day numbers are sorted as text, so 1000 comes before 999.

- **Need a look:** an amount isn't quantity times rate, something was removed, the vehicle isn't
  clear, or the estimate number is not of this invoice alone. What is left out isn't listed here.
- **The vehicle** comes from the columns for it, or from a text that names one year, make and model, such as “2015
  Mustang GT”. Years that a part fits, and two vehicles on one invoice, don't count. **Add vehicle** and
  **Change vehicle** correct it. No file changes that again.
- **May be there twice:** another invoice, or a pair of PDFs, may be the same one. Leave out the
  extra one. Then the others no longer name it, and the next check of a file doesn't either.
- **Leave out** keeps an invoice but it no longer counts. **Use again** takes it back. A quote that
  already has a suggestion from it keeps that until you clear it or give your own number. An invoice
  with a total of zero or less starts as left out. Loading a file never changes your choice.
  The buttons are gray and wait for half a second after the list has changed, so a double click
  changes only one.

## Layout of the past invoices file

For whoever prepares the file with past invoices from QuickBooks. It is loaded
[on the page](#load-past-invoices-from-quickbooks) or [by API](api.md#past-invoices). It is a CSV
file in UTF-8 with commas, one row per invoice line, and these headings in the first row, in any
order. An empty file to start from has only this row:

```text
invoice_number,invoice_date,transaction_type,line_number,product_service,description,quantity,rate,amount,invoice_subtotal,invoice_tax,invoice_total,vehicle_year,vehicle_make,vehicle_model,vehicle_engine,vehicle_text,estimate_number
```

- **Needed:** all except `transaction_type`, `estimate_number` and the five about the vehicle.
- **The same on every row of an invoice:** its date, subtotal, tax and total.
- **An invoice number** has at most 21 characters and a digit: letters, digits, `-`, `/`, `.` and
  `#`. A short prefix may stand before it, as in INV 1001. T-1 and t-1 are the same invoice.
- **Empty** in the columns about the vehicle and the estimate is also N/A, NA, NaN, none, null,
  unknown or -.
- **Dates** are YYYY-MM-DD, from 1950 to 2099.
- **Numbers** are plain, such as 1250.00 or -5: no currency sign, no comma, at most 12 digits,
  4 decimals in a quantity and 2 in money. A rate may have 10 decimals and 16 digits.
- **A discount or shipping** has to be a row of its own, or the rows don't add up to the subtotal.
- **A row with a description** and no quantity, rate and amount is a note. It is kept with the
  invoice.
- **Don't open the finished file in Excel and save it.** That changes dates and long numbers.
- **Not read:** every other column, such as those about the customer. Leave them out if you can.
- **Descriptions are kept,** so check them for names. The description and part number of a row that gives a
  price become the name of a line. The AI sees them, and they can be printed on another customer's quote.
  Customer and price columns, notes and invoice numbers don't go to the AI. In a description or about the vehicle, an
  e-mail address, a VIN or a phone number with its area code is replaced by `[removed]`. So is
  a part number of ten digits, which looks the same. Ten digits with a letter right before or
  behind them stay, unless separators stand between all three of their groups. So a phone number
  with only one separator stays if it touches a letter. In `product_service` and
  `estimate_number` only an e-mail address is replaced.

**The whole file is refused** if a needed heading is missing, a heading that is read is there
twice, the columns aren't separated by commas, two files are pasted together, a row has more or
fewer cells than the headings, a quotation mark is out of place, the text isn't UTF-8, or it has
more than 20 MB or 100,000 rows.

**One invoice is refused,** and the others still load, if its rows don't add up to its subtotal, or
subtotal and tax to its total. The same goes for a line number that is there twice, a missing or
unreadable date or number, a `transaction_type` other than Invoice, more than 500 rows, or a text
that is too long: 4,000 characters in a description or about the vehicle, 160 in the others.

A row is only marked if quantity times rate isn't its amount, or if one of them is negative or
zero. An invoice is marked if its vehicle isn't clear or another one has the same estimate number.

**You can load a file again,** also a longer one. Invoices that are already saved stay as they are.
If one says something else now, it is listed, and **Replace** takes the new one. Your vehicle and what you left out stay. If an earlier version of the app
read it in another way, only its date, subtotal, tax and total are compared, so a changed
description isn't listed. An invoice that you already imported as a pair of PDFs is skipped, also if
you rejected that pair. An invoice dated in the future is refused.
