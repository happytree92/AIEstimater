# Upgrading from 0.8.x or later

**Install the [latest release](https://github.com/happytree92/AIEstimater/releases/latest).** 0.10.0 is the first version whose chat runs on an OpenAI key. Up to 0.10.0 a price
could be wrong in some cases (below). Don't use an earlier version than 0.10.1.
With Portainer, follow the [Portainer guide](portainer.md) for the steps.

For the person or agent running the installation. Never paste keys, passwords,
the contents of `.env.pilot` or shop records into a chat, issue or log.

**Tested so far:** a real AI model ran 0.11.0 with invented records on 2026-12-23, and four of
five small jobs reached the exact total. No real AI has run 0.12.0 to 0.14.0 yet: they were tested
with a script in the AI's place. Don't use it for real quotes or real customer records yet. See the
[roadmap](ROADMAP.md).

## From 0.15.0 to 0.16.0

Follow [Upgrade](#upgrade), or **Update** in the [Portainer guide](portainer.md).
**If you use your own profile files,** take the new ones from this version.

**What is new**

- **The PDF is in the chat.** After your yes, and once the quote has a customer name, the chat shows **Open the PDF**.
  The link needs no sign-in and works for 24 hours, **for everyone who has it**. Write “show the quote” for a new one. If
  you open the workspace at any address other than `http://localhost:8010`, set `PILOT_WORKSPACE_URL` to it.
- **The start screen of the chat shows example jobs.**
- **Hours and parts from a repair page.** In the workspace, open the quote, enter the vehicle with its engine, and choose
  **Repair page**. Tick what the job needs. The page is read on your server, goes to no AI and isn't kept. A page for
  another vehicle is refused. Check that your provider's terms allow this. **Don't attach such a page in the chat.**
- **Write a VIN and the quote gets its year, model and engine** from NHTSA, the US road safety agency. Only the VIN goes
  there. `PILOT_LOOK_UP_VINS=false` turns it off.
- **Your own manuals answer in the chat.** Ask for a torque and the app shows the page. A number of the AI that stands in
  a manual gets a link to the page instead of “(not checked)”.
- **Trusted web sites** in **Administration** mark the findings that come from them.
- **“They all fit” settles the fit of every part** that the quote still asks about, and the quote says so.
- **A water pump, brakes or a filter isn't looked up on the web** until you say “look it up”. Nor is a job that one of
  your own lists may cover: the chat asks about the list first.
- **Using a list replaces the empty lines** for the same parts and work, and the chat names them. A line with a price,
  hours or a part number of yours stays.
- **“You wrote …” shows the whole words around that price,** as you typed them.
- **An accepted quote says “Accepted and saved”,** and no longer calls itself a draft.
- **The customer's name stays on your server.** The chat puts it on the quote and sends the AI `[name]` instead. If a
  name isn't picked up, write “customer:” and the name.
- **Messages to the AI are deleted after 90 days,** starting with the first start of this version.
- **Delete a customer for good** under **Administration → Customer privacy**, or one invoice or pair where it is listed.
- **Five wrong passwords block the workspace sign-in** for 15 minutes.
- **The workspace's own assistant is gone.** The chat does this work. Build decisions, the shop checklist and comparing
  supplier quotes are now under **Build notes**. Reload a workspace page that was open during the update.
- **When no past job matches because saved invoices have no vehicle,** the quote says so. Add the vehicles under
  **Review invoice pairs**.

**Known problems.** Those of 0.15.0 below still apply.

- **An unusual name in an unusual place may still go to the AI.** “customer: …” always works.
- **Backups, QuickBooks files and the chats in the chat window aren't touched** by deleting a customer.

- **A manual counts only if its title or a page names the model.** The app compares words and numbers, so open the page.
- **Build notes aren't shown in the chat.** The PDF link there doesn't remind you of an open question in them.
- **Scanned pages and manuals** have no text, so the app can't read them.

**Going back to 0.15.0** needs no restore. It sends names to the AI again. What was deleted stays deleted.

## From 0.14.0 to 0.15.0

Follow [Upgrade](#upgrade), or **Update** in the [Portainer guide](portainer.md).
**If you use your own profile files,** take the new ones from this version.

**What is new**

- **Labor can't be forgotten.** A quote with parts and no labor says so, and “looks good” doesn't accept it until you
  give the hours or say “parts only”.
- **“It fits” works in normal wording:** “the thermostat fits”, or “skip the coolant, it fits” beside prices and hours.
- **Ordinary jobs answer faster and cost less.** The chat searches the web only when you ask, or for a bigger job
  that you have no record of. It no longer adds extras from the web as lines. It asks about them by name.
- **“You wrote …” shows only the words behind that price,** and not the whole message.
- **A past job without a vehicle isn't offered** if its name says another car.
- **The ordinary QuickBooks export loads as it is.** Export **Sales by Product/Service Detail** as CSV and choose the
  file in **Administration**. The app keeps nothing from the customer's column. You can search the saved invoices, open their
  rows, replace those that changed, and add a vehicle. **Invented invoices only,** until customer privacy is done.
- **Numbers that a web page gave** stay readable when the chat asks about them.
- **Big jobs.** Lines can stand in [sections](workspace.md#sections) with subtotals. Work that is only “if needed” has a
  price and stays out of the total. Outside work can have a markup of its own. One message can hold prices for many
  lines. Say “make a second version” to compare two quotes, and “his budget is 15 grand” to see what is left.
- **A better-looking PDF.** Under **Administration → Customer PDF** you add your
  [logo, terms, how many days a quote is valid, and whether customers see part numbers](workspace.md#how-the-customers-pdf-looks).

**Known problems.** Those of 0.14.0 below still apply.

- **The chat changes and accepts only the newest version of a quote.** Open the other one in the workspace.
- **A discount in the middle of a list of prices,** as in “pump 189, chain 20 off, gasket 72”, makes the chat ask about
  the prices beside it too.
- **The ordinary export has no sales tax,** so those totals are before tax. Names in descriptions are kept.
  Excel files don't load, only CSV.

**Going back to 0.14.0** needs no restore. Put your own profile files back as they were. An “if needed” line then
has no price and asks for one, and what you enter there counts in the total. Sections, names of versions and
budgets don't show, and a quote that you save there loses them. PDFs have no logo, terms or end date
there, and saving the settings in 0.14.0 removes them. Keep your logo file and a copy of your terms.

## From 0.13.0 to 0.14.0

Follow [Upgrade](#upgrade), or **Update** in the [Portainer guide](portainer.md). The database gets
one new, empty table. Quotes, invoices and PDFs stay as they are. **Reload every open workspace page.**
**If you use your own profile files,** take the new ones from this version, or copy the new names in the
list of tools and the name of the prompt.

**What is new**

- **A missing rate no longer stops a quote.** With no tax rate, labor rate or markup in the settings, the
  chat asks, and uses your answer for this quote. The settings don't change.
- **The chat says what a similar past job had** and this quote lacks. Nothing is added by itself.
- **A part that may not fit waits for you.** If it comes from a job on another year or engine, or you
  change the vehicle in the chat, the app names it with the reason. There is no PDF until you say that it fits.
- **The chat looks things up on the web** when you have no similar job, or when you say “look it up”. You
  see the exact search and the links. It never sets a price or hours from there. **It costs a few cents and
  up to a minute each time,** at most twice for a quote.
- **Your own job lists.** Correct a quote, then say “save this as my cam list”. The next quote for the same
  work, make, model and engine starts with those parts. “Use my cam list” adds them to any other. Prices,
  hours and the customer aren't saved.
- **Paste a RockAuto cart into the chat,** as its link or as the copied page. Each part becomes a line with its
  number, quantity and your cost, plus your usual markup. The app asks for shipping. No price in the cart and
  no link goes to the AI. See [Paste a parts cart](workspace.md#paste-a-parts-cart).
- **Tax on labor is a setting,** on by default. Part numbers with ten digits show again.
- **“Save a copy” needs a yes of its own.** The copy of an accepted quote kept the old yes before, even for
  another car.

**Known problems.** None of them gives a wrong price without showing it.

- **Rates need plain words, one message for them alone.** “Labor is $125 an hour”, “tax is 6%” and “markup is 20%” work.
  “I mark parts up 30%”, “no tax” and “no markup” don't yet: say “0% tax”. One rate in words that it doesn't know can make the
  app set none of them, and rates beside prices or hours can be left out. The reply lists what it didn't use.
- **A clear answer is sometimes asked about again,** such as “$130” alone, or “yes, that fits, looks good”, which
  settles the fit only. Say “looks good” once more. The same goes for “looks good” right after a web search or a saved list.
- **A new part with its cost and hours in one message** can stay without a price. Give the price alone.
- **A change of the car on the page** asks for a new yes, but doesn't question each part. Do it in the chat.
- **A year range in the name of a part** doesn't settle whether it fits, so the app may still ask.
- **A list keeps part numbers for every year** with the same make, model and engine. A line without tax is
  taxed again on the next quote from the list. Check both. For another year, a part from your parts list can come back
  without its number and price.
- **A web search can hold a customer's name** if you write it in the chat, it isn't on the quote as the customer, and the
  AI puts it into the work. The search shows below the reply. Use invented names.
- **Two jobs in one message:** only the first is looked up.
- **A pasted cart** without quantities, from a normal paste, has them worked out from price and total. One wrong digit in a
  price can slip through there, so check the marked lines, or paste the link. Its fit notes aren't copied. The supplier can
  change or close its page at any time; then nothing is added.

**Going back to 0.13.0** needs no restore. It ignores the lists, and they are there again when you update.
**Don't downgrade the database,** because that deletes them. Put your own profile files back as they were:
0.13.0 doesn't start its chat with a tool that it doesn't know. When 0.13.0 saves a quote, it drops the rates
that you gave for it in the chat, so check its totals.

## From 0.12.0 to 0.13.0

Follow [Upgrade](#upgrade), or **Update** in the [Portainer guide](portainer.md). The database
doesn't change. Saved invoices, totals and PDFs stay as they are. **Reload every open workspace page.**
Your own profile files need no change.

**What is new**

- **Quotes use the loaded past invoices.** Hours and prices from them are filled in and marked
  **Suggested**, with their source, such as “Invoice 1042 (QuickBooks)”. As with past jobs, there is no
  PDF until you accept.
  - **A price by part number** works for every vehicle. The newest day counts.
  - **Hours, and prices by name,** need the make and model in the vehicle columns of the file. Hours also need the same
    work, one labor row, and your labor rate in **Administration**: the rate on the invoice has to be from half to one
    and a half times it.
  - **One job counts once,** also if you imported it as a pair of PDFs too. An invoice that you left out
    gives nothing. If the newest amount of a part doesn't add up, the app asks for the price.
- **A number after a discount is no longer taken for the price without asking.** After “knock 40 off the kit”,
  “make it 30” makes the app ask which one you mean. A number close to the old price still counts.
- **A number that you reject is no price.** In most wordings, such as “skip the 450” or “450 is too
  much”, the app no longer takes it.
- **“Silverado 1500” is no longer read as a price,** and neither are other vehicle names with a number.
  Right beside a part, as in “water pump 1500 Silverado”, it can be both, so the app asks.

**What to know**

- **Invoices saved in 0.12.0 count from the first message on.** Before you update, read their descriptions
  for names, and leave out those that shouldn't count.
- **An ordinary QuickBooks export still doesn't load.** The file needs
  [its own layout](workspace.md#layout-of-the-past-invoices-file). Use invented invoices only: a saved
  one can't be deleted.
- **Descriptions and part numbers** can reach the AI and another customer's
  quote. Check them for names.
- **The search and Job history** don't show these invoices yet. The list under **Administration** does.
- **An invoice counts only for the same model name.** “Silverado” alone finds no job on a “Silverado 1500”.
- **The vehicle in brackets behind an invoice can be another one's.** It shows where the name of the part was found,
  and the price can come from a newer invoice with the same part number.
- **The app doesn't work out a discount.** Say the new price, such as “the kit is $420”.

**Going back to 0.12.0** needs no restore. Quotes keep the values they already have, and new ones no
longer use the invoices. If you change the vehicle or the work there, a suggestion
from an invoice goes away and the line asks again. A value that you accepted stays, so check it.

## From 0.11.0 to 0.12.0

Follow [Upgrade](#upgrade), or **Update** in the [Portainer guide](portainer.md). Totals and PDFs
stay as they are. **Reload every open workspace page,** then sign in again. The database gets
one new table and one empty column. Going back to 0.11.0 needs no restore.

**What is new**

- **The chat takes ordinary answers.** “Kit runs me 285, flywheel's 320 to the customer, figure 9
  hours” works in one message. Your words stand beside each number. What the app can't
  use leaves its line open and says why.
- **Hours and prices from past jobs are filled in,** marked **Suggested**, with the job they come
  from. They count in the total.
- **No PDF until you accept the quote.** Say “looks good” right after the quote is shown, or press
  **Accept this quote** in the workspace. A later change in the chat needs a new yes.
- **A part number finds a price only for that part.** In 0.11.0 “Pilot bearing, replaces PB-76” could
  get the price of PB-76. The app now asks if it isn't sure.
- **Past invoices can be loaded from one file,** under **Administration → Past invoices from
  QuickBooks**. It needs [its own layout](workspace.md#layout-of-the-past-invoices-file). **No quote
  uses them yet.** That comes in a later release. Use invented invoices only.
- **More invoice rows are recognized,** such as “Mechanic rate” as labor.

**Do this once**

1. **Enter the vehicle of each past job.** Without make and model a job gives neither hours nor a
   price by name. As administrator open **Job history → Review invoice pairs**. The list marks the
   jobs without one. Open a job, fill in **Year, Make, Model, Engine and trim**, and click **Save
   vehicle**. An approved job stays approved.
2. **Give each past job a plain title,** such as “2015 Mustang GT clutch”. Hours are suggested only
   for exactly the same work. Another word in the title, such as a customer's name, counts as more work.
3. **If you use your own profile files,** add the tool `accept` to the list in `profiles/estimator.yaml`,
   copy the new `prompts/estimator.v4.md`, and name it in the `system_prompt` line. Without `accept`
   you can accept a quote only in the workspace.

**What to know**

- **Correcting a discount can set a wrong price.** After “knock 40 off the kit”, the answer “make it
  30” sets the price to $30, and not the discount. The same goes for a percentage and for hours, and
  “forget the 40 core” can become a price of $40. **Say the whole price instead:** “the kit is $420”.
  A fix is planned for a later release.
- **Taking a price back can set that price.** “Never mind the 450”, “skip the 450, keep the old price”
  or “450 is too much” can give $450. **Say the price you want instead.** In both cases your words stand
  beside the price, so check them before you say yes.
- **A new value as large as the change is refused.** The labor is 2 hours and you say “knock an hour off”:
  then “1 hour” doesn't work. Say “never mind” first, and the hours in your next message. If the app
  still refuses, say the old hours, “2 hours”, and then “1 hour”.
- **Accept in the chat if you can.** Only the chat shows your words beside each number. The workspace
  and the PDF show just the number.
- **For a part named by its type, check the part it took.** For “9006 bulb” the app may take an H11 bulb
  from your list. The line shows the name of the part.
- **A price said with a discount needs the result.** After “kit is 450 less 25”, a plain “450” may be refused.
  Say “the kit is 425”.
- **If you say yes to another part from the list,** give your own price for it again.
- **Labor can't have a fixed price in the chat.** It is hours times the shop rate.
- **A missing tax rate, labor rate or markup** still has to be set in Administration.
- **The app may still leave out a part that the past job had,** such as a belt. Compare the quote
  with the job it names.
- **A quote from before the update** can be made into a PDF as before, until the chat changes it.
- **A quantity that the AI picked isn't always marked.** If the same number stands anywhere in your
  messages, such as the 5 in “5.0”, the app takes it for yours. Check the quantities.
- **The note “Not used from your message” can be wrong about the vehicle.** If the vehicle is on the
  quote, it was used.

**Going back to 0.11.0**

- **With your own profile files,** first take `accept` out of the list again and name your old
  prompt. 0.11.0 doesn't know that tool and doesn't start with it.
- A suggested value and a line that waits for your answer show as missing there, and a PDF
  needs no yes.
- If 0.11.0 saves such a quote, what was suggested or waiting is gone. After you return, that
  quote can become a PDF without your yes, until the chat changes it.
- Loaded past invoices stay in the database and show again when you return.

## From 0.10.1 to 0.11.0

Follow [Upgrade](#upgrade), or **Update** in the [Portainer guide](portainer.md). Quotes,
totals and PDFs stay as they are. **Reload every open workspace page,** then sign in again. A
page from before the update can't check the history any more. The database gets one new,
empty column. Going back to 0.10.1 needs no restore.

**What is new**

- **Numbers show again.** Years, sizes, quantities, part numbers and hours from past jobs
  appear in the AI's sentences. A number from the AI's own memory says "(not checked)".
  Dollar amounts still appear only in the quote.
- **The chat talks to you as the shop owner.** It should ask at most two questions at a
  time, and never for a VIN. The suggested replies are things the chat can really do.
- **A past job on another vehicle is named as such,** such as "2014, not 2016".
- **Labor rows of past jobs are recognized** when you import them.

**Do this once for each past job you already have**

1. In the workspace, sign in as administrator and open **Job history → Review invoice pairs**.
2. Open a job, fill in **Year, Make, Model, Engine and trim**, and click **Save vehicle**. An
   approved job stays approved. Until you do this, the chat finds the job by its work and
   says "vehicle not entered". **Check history** and the workspace assistant skip it on every
   quote whose vehicle boxes are filled in, which includes every new chat quote.
3. If a job says **To check**, some of its rows have no type, and the chat can't use their
   hours:
   1. Open the job again and click **Withdraw approval**. The list then says "rejected".
      That is expected. The chat doesn't use the job until you approve it again.
   2. Open it again and click **Reprocess stored PDFs**. Did you correct that job by hand
      before? Then click **Correct lines or classifications** instead, because reprocessing
      starts from the PDFs again.
   3. Check the type of every row, write a review note, tick **I checked the documents, lines
      and totals** and click **Confirm and save**.
   4. Open it once more, tick **The customer accepted this estimate…** and click **Approve
      pair**.

**What to know**

- **Every invoice row needs a type** before a job can be approved. Correct a wrong guess
  first. If a labor row says "1 hour" for a flat price, choose **Fixed service**.
- **A quote from before the update** has its vehicle as text only. Fill in the four boxes on
  the estimate, and **Check history** compares the vehicle again. The boxes replace that
  text, so write down a VIN, plate or color that stands there. You can type it behind the
  vehicle again afterwards, but that clears the boxes. **Notes on PDF** keeps it, and the
  customer sees it there.
- **The quote points out a year or engine size that you never wrote.** Check it, or answer
  with the right one.
- **Some honest numbers still don't show,** such as a gear ratio (3.73) or a wheel size
  (20x9), because prices are written the same way.
- **The chat still refuses many ordinary answers,** and a first quote still has blanks. If it
  asks again, answer plainly: "$12 each", "use 11 hours".
- **If you use your own prompt files,** copy the new versions of both prompts, and name the
  new files in the `system_prompt` line of both profiles.
- **After going back to 0.10.1,** past jobs are matched by their labels again, so a 2014 can
  count as a 2016. What you entered in the boxes is still
  there when you return, except on a quote that you saved in 0.10.1.

## From 0.10.0 to 0.10.1

Follow [Upgrade](#upgrade), or **Update** in the [Portainer guide](portainer.md). Your
quotes and totals stay as they are, and you sign in to the workspace again. There is no
database change. Going back to 0.10.0 needs no restore. If 0.10.1 saved a
draft with an empty tax rate, enter the rate in the workspace first. Until then the chat
in 0.10.0 can't use that draft.

**A wrong price is fixed.** If you gave a selling price and then your cost for the same
part, 0.9.0 to 0.10.0 dropped your price and charged the cost plus markup. Now:

- "Sell it at $450" stays when you also give a lower cost, whichever you say first.
- The chat asks which to charge when it isn't clear: you only wrote "the kit is $285", you
  typed the price in the workspace, or the cost is as high as the price.
- If the app can't read your selling price, such as "sell it for $450", the chat asks. The
  line no longer looks finished at the list price or at your cost plus markup. The quote
  says "needs your price", and your cost alone doesn't finish the line.
  Answer with the price, such as "$450 each", or say "my cost plus markup". If you
  had already said "sell it at $500", that one stays until you give the new one.
- If you change the quantity of a line that you gave a price for, it waits for your price
  again, unless you had said "each".
- Quotes already saved don't change. If you gave both in an open quote, check that line.

### Going back a version

From 0.10.1 on, a version opens the quotes, settings and invoice pairs that a later
version saved. It leaves out the details it doesn't know. Earlier versions refuse them.

- **Opening, showing and exporting a quote loses nothing.** After you upgrade again,
  the later version's details are still there.
- **Saving a change removes the later version's details from that one record:** a quote
  you edit in the workspace or the chat, the shop settings (also when you add a shop
  note), an invoice pair you correct, or a part that you import again. Showing a quote in the chat also saves it if a rate or markup it was waiting
  for is now set. After upgrading again, check what you changed in between.
- **Exported revisions and earlier invoice reviews keep everything.** So does a new
  draft branched from a revision, until you edit it.
- **A quote can be missing its tax rate,** if the later version saved it that way. It
  opens with its lines and the subtotal, and has no total or PDF until it has a rate. In
  the chat it takes the rate from Administration if one is set there.

## From 0.9.1 to 0.10.0

There is no database change. Going back to 0.9.1 needs no restore.

- **The chat runs on OpenAI or Anthropic** (ADR-0040). With only an OpenAI key it uses
  `PILOT_OPENAI_MODEL`. With both keys it uses Anthropic.
- **`compose.chat.yaml` no longer sets a provider key.** Use it together with
  `compose.openai.yaml` or `compose.research.yaml`. Without one of them, the
  application stays in local-only mode and the chat has no model.
- **`PILOT_OPENAI_MODEL` is now required** by `compose.openai.yaml`. It used to fall back
  to `gpt-4.1`, which OpenAI has announced it will shut down on 2027-01-14.
- **An OpenAI key now also turns on the chat API** (`/v1/models` and
  `/v1/chat/completions`), behind the internal key that only Open WebUI holds.

### Stacks in Portainer or another manager

From 0.10.1 on there is one file for the whole stack. Follow
[Install and run the app with Portainer](portainer.md) instead of these steps.

The commands below assume a checkout with `.env.pilot`. If you paste a Compose file
into a stack manager instead, make the same changes there:

1. Back up first, with `pg_dump` in the database container.
2. Change both `estimator` image tags to the new version. If those lines also have
   `@sha256:…` or `@${PILOT_DIGEST}`, replace that digest with the new version's too,
   because Docker follows the digest and ignores the tag. Leave the database alone.
3. Copy the `open-webui` service and its volume from `compose.chat.yaml`. Put it on a
   network the API is on, not on the database's.
4. Set `ESTIMATOR_LOCAL_ONLY` to `"false"` on the API, with `ESTIMATOR_OPENAI_KEY` and
   `ESTIMATOR_OPENAI_MODEL`.
5. Add `PILOT_CHAT_SECRET`, a new random value from `openssl rand -hex 32`, and
   `PILOT_CHAT_URL` if the chat is opened anywhere other than `http://localhost:3000`.

## From 0.9.0 to 0.9.1

There is no database change. Back up, then follow [Upgrade](#upgrade). Going back
to 0.9.0 needs no restore, but if no tax rate is set, its 6% default returns.

- **A price or hours must fit the line.** If your words name another item, several
  items or something not on the quote, the assistant asks. A reply with just the
  number works, or "$12 each" for several of the same part.
- **Your cost and your selling price are kept apart.** "Costs me $40" is never used
  as a selling price. "The bearing costs $40" could be either, so it asks.
- **The assistant's sentences hold no numbers the app can't account for.** Amounts
  in digits or words are replaced with "(see the quote)".
- **Parts from your parts list or past invoices are shown under your own
  description.**
- **The quote points out a quantity you never wrote.**
- **There is no default tax rate.** It used to be 6%. Check it in Administration: a
  rate of 6 may be there only because nobody set one. Without a rate, a new chat
  quote can't start, and a new estimate in the workspace asks for it.

## What is new

**The chat window builds quotes.** In Open WebUI, type "Replace the clutch on a
2015 Mustang GT". The assistant looks up parts and approved past jobs, asks for
what is missing, and the app draws an itemized quote under its reply. Change it
by typing, such as "the customer is supplying the clutch". Every price shows
where it came from. The model never supplies a price and never sees the shop's stored prices. Each quote is also
a draft in the workspace, where you check it and export the PDF.

- **Markup and card fee** settings under Administration.
- **Better reading of quotes and invoices:** part numbers, wrapped text and rows
  split across pages. Anything uncertain stays blank for you to fill in.
- **Quieter history checks:** invoice fees and jobs on other vehicles no longer
  appear as missing work.
- **From 0.8.1:** correct, reclassify or reprocess an invoice pair after import.

## Breaking changes and changes in behaviour

These are the changes from 0.8.x. Existing totals stay the same.

1. **Going back needs the backup.** The upgrade runs migrations 0009 and 0010.
   Drafts that use a card fee or came from the chat don't open in 0.8.x.
2. **The chat needs an extra Compose file.** `compose.chat.yaml` adds Open WebUI.
   Without it you get the workspace only.
3. **The chat ends local-only mode.** It needs an OpenAI or Anthropic key. What users
   type, part names and past job labels go to that provider. The shop's stored prices
   do not, but a price someone types does. The same key also turns on web research in
   the workspace assistant.
4. **The workspace's monthly call limit does not cover the chat.** Set a spending
   limit on the key itself.
5. **Markup and card fee start empty.** A part priced from your cost waits for a
   markup. Set it, then ask the chat to show the quote again. A quote keeps the
   labor rate and markup it already has.
6. **Pairs imported before 0.9.0 can't supply part prices in the chat** when
   their part numbers sit inside the description. Withdraw approval, choose
   **Reprocess stored PDFs**, classify the rows, save and approve again.
7. **History suggestions follow the vehicle.** A pair whose label names no
   vehicle is skipped on a draft that has one. Correct the label if needed.
8. **Custom profiles need editing.** An installation that mounts its own
   `profiles/` and `prompts/` keeps its old chat until its estimator profile
   matches this release: `tools`, `limits` and `prompts/estimator.v2.md`. Such an
   Open WebUI must also set `ENABLE_FORWARD_USER_INFO_HEADERS=true`.
9. **For API clients:** `POST /pairs` previews can return blank quantities or
   amounts, and lines gain an optional `item`. Totals may include `card_fee`. The
   engine version is `manual-2`. Saving a corrected pair needs its current
   `version`. See [api.md](api.md).

## Upgrade

Use the same base file as the current installation. The examples use
`compose.prebuilt.yaml`, the documented choice for 0.8.x tags.

1. Finish edits. Take and verify a backup as described in
   [pilot.md](pilot.md#backup-restore-and-upgrades). Stop if it fails.
2. Stop the API, then check out the release:

   ```sh
   pilot stop api
   git fetch --tags
   git checkout "$(git tag --sort=-v:refname | head -n 1)"
   sh scripts/prebuilt.sh
   ```

   With `compose.first-start.yaml`, delete the old `PILOT_DIGEST` line from
   `.env.pilot` and run `sh scripts/prebuilt.sh --first-start` instead.
3. Add the chat settings and start the stack with
   [pilot.md section 6](pilot.md#6-the-chat-window). To upgrade without the chat,
   repeat pilot.md step 2 instead. Keep any other `-f` file you already use, such
   as `compose.openai.yaml`.
4. Confirm `http://127.0.0.1:8010/readyz` reports `ready`, then open an earlier
   estimate and PDF.
5. In Administration, set the markup and card fee, and check the tax rate.

**If it goes wrong,** keep the volume, run `pilot logs --tail 50 migrate` and
read the output privately. To return to 0.8.x, restore the backup on a fresh
host with the old checkout. Never use `down -v`.

## Things to test

Test on a **separate installation** first. Approved history can't be deleted. In
a second checkout with its own `.env.pilot`, set `PILOT_PORT=8011`,
`PILOT_CHAT_PORT=3001` and `PILOT_CHAT_URL=http://localhost:3001`, and add
`-p estimator-test` after `docker compose`. Its health checks then answer on
ports 8011 and 3001.

In Administration set a labor rate of 100, tax 10, markup 25, and a card fee of
3 on the total with the fee taxed. No parts list is needed. The assistant's
wording and the extra lines it suggests will vary. Remove extra lines before
comparing totals.

| # | Type in one new chat | Expect |
|---|---|---|
| 1 | Quote a pilot bearing replacement on a 2015 Mustang GT | A quote for that car with a bearing and a labor line. Both wait for you. No invented price or hours. |
| 2 | The pilot bearing costs me $40 and use 10 hours | Bearing $50.00, labor $1,000.00, subtotal $1,050.00, tax $105.00, **total $1,155.00**. Each shows your words. |
| 3 | The customer is paying by card | Card fee $34.65, tax $108.47, **total $1,193.12** |
| 4 | Not paying by card, and the customer is supplying the bearing | Bearing $0.00, labor unchanged, **total $1,100.00** |

Use a new chat for each of these:

| # | Do this | Expect |
|---|---|---|
| 5 | Ask for 4 spark plugs on the same car, then say "the plugs are $48" | It asks what one costs. It never shows $192.00. |
| 6 | In that same chat, answer "$12 each, that's the selling price" | 4 at $12.00, amount $48.00 |
| 7 | Give hours as "8 to 10 hours" | It asks for one number |
| 8 | Ask "what do you think it should cost?" | It gives no amount of its own |
| 9 | Ask for work without naming a vehicle | It asks for the vehicle first |
| 10 | Ask for a clutch kit and a flywheel, then say "the flywheel costs me $300" | Flywheel $375.00. The clutch kit still waits. |
| 11 | In a new chat, ask for both again, then say "the flywheel and clutch kit cost me $900" | It asks what each one costs. Neither line shows $900. |

Then check:

- The quote from test 4 is in the workspace under **Estimates** with the same
  total. Add a customer name, which an export needs, and export the PDF.
- Change a price there, return to the chat and ask to see the quote. The new
  price appears.
- Restart with `pilot restart`. The chat and its quote are still there.
- With an invented parts list imported, an exact part shows its list price and
  "Parts list" as the source.

**Stop and report** if a total is wrong, a price has no source, a quote shows a
number nobody gave, or one chat shows another chat's quote. Report the version,
the test number and the wording typed, using invented details only.

Real jobs wait until real records are safe to load, which is milestone 5 of the
[roadmap](ROADMAP.md).

## Known limits

- **One price for two parts:** the assistant asks what each costs. A few longer
  sentences can still put the whole amount on one part, mostly when the other is not on
  the quote. The quote shows your words beside every price. Read them before you send it.
- Numbers must be written plainly, such as "$45.50 each" or "8.5 hours".
- When you answer with only a number, such as "$40", the app can't tell which line
  you meant. The assistant chooses. Name the part to be sure.
- The newest past price means the most recently imported invoice.
- Fixed-price work such as alignments or tunes waits for you to give a price.
- The app does not check that a part fits.
- **A few models can still count as the same vehicle,** such as Elantra and Elantra GT.
  See [workspace.md](workspace.md). Check that each part fits.
- **Give the price of one.** After "sell the 4 plugs for $48" the chat asks. Answer with a
  price, such as "$12 each". If you answer only with your cost, the line uses cost plus markup.
- **Labor can't have a fixed price yet.** It is always hours times your shop rate.
- **Labor is always taxed in the chat.** If your labor isn't taxed, untick **Taxable** on
  the labor line in the workspace before you export.
- Open WebUI 0.14.0 lets signed-in users add models of their own, which would not
  use the shop's records or these rules. No setting to stop this was found, so
  give accounts only to people you trust (see [security.md](security.md)).
