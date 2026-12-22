# Upgrading from 0.8.0 or 0.8.1 to 0.9.0

For the person or agent running the installation. Never paste keys, passwords,
the contents of `.env.pilot` or shop records into a chat, issue or log.

**Not proven yet:** no live AI model has run this chat. The upgrade and the
conversation were rehearsed with invented records and a scripted stand-in for
the model. Treat the first live run as a test.

## What is new

**The chat window builds quotes.** In Open WebUI, type "Replace the clutch on a
2015 Mustang GT". The assistant looks up parts and approved past jobs, asks for
what is missing, and the app draws an itemized quote under its reply. Change it
by typing, such as "the customer is supplying the clutch". Every price shows
where it came from. The model never supplies or sees a price. Each quote is also
a draft in the workspace, where you check it and export the PDF.

- **Markup and card fee** settings under Administration.
- **Better reading of quotes and invoices:** part numbers, wrapped text and rows
  split across pages. Anything uncertain stays blank for you to fill in.
- **Quieter history checks:** invoice fees and jobs on other vehicles no longer
  appear as missing work.
- **From 0.8.1:** correct, reclassify or reprocess an invoice pair after import.

## Breaking changes and changes in behaviour

There is no change to existing totals. These need attention:

1. **Going back needs the backup.** The upgrade runs migrations 0009 and 0010.
   Drafts that use a card fee or came from the chat don't open in 0.8.x.
2. **The chat needs an extra Compose file.** `compose.chat.yaml` adds Open WebUI.
   Without it you get the workspace only.
3. **The chat ends local-only mode.** It needs an Anthropic key. What users type,
   part names and past job labels go to Anthropic. The shop's stored prices do
   not, but a price someone types does. The same key also turns on web research
   in the workspace assistant.
4. **The workspace's monthly call limit does not cover the chat.** Set a spending
   limit on the key itself.
5. **Markup and card fee start empty.** A part priced from your cost waits for a
   markup. Set it, then ask the chat to show the quote again. A quote keeps the
   labour rate and markup it already has.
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
   git checkout v0.9.0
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
5. In Administration, set the markup and card fee.

**If it goes wrong,** keep the volume, run `pilot logs --tail 50 migrate` and
read the output privately. To return to 0.8.x, restore the backup on a fresh
host with the old checkout. Never use `down -v`.

## Things to test

Test on a **separate installation** first. Approved history can't be deleted. In
a second checkout with its own `.env.pilot`, set `PILOT_PORT=8011`,
`PILOT_CHAT_PORT=3001` and `PILOT_CHAT_URL=http://localhost:3001`, and add
`-p estimator-test` after `docker compose`. Its health checks then answer on
ports 8011 and 3001.

In Administration set a labour rate of 100, tax 10, markup 25, and a card fee of
3 on the total with the fee taxed. No parts list is needed. The assistant's
wording and the extra lines it suggests will vary. Remove extra lines before
comparing totals.

| # | Type in one new chat | Expect |
|---|---|---|
| 1 | Quote a pilot bearing replacement on a 2015 Mustang GT | A quote for that car with a bearing and a labour line. Both wait for you. No invented price or hours. |
| 2 | The pilot bearing costs me $40 and use 10 hours | Bearing $50.00, labour $1,000.00, subtotal $1,050.00, tax $105.00, **total $1,155.00**. Each shows your words. |
| 3 | The customer is paying by card | Card fee $34.65, tax $108.47, **total $1,193.12** |
| 4 | Not paying by card, and the customer is supplying the bearing | Bearing $0.00, labour unchanged, **total $1,100.00** |

Use a new chat for each of these:

| # | Do this | Expect |
|---|---|---|
| 5 | Ask for 4 spark plugs on the same car, then say "the plugs are $48" | It asks what one costs. It never shows $192.00. |
| 6 | Answer "$12 each, that's the selling price" | 4 at $12.00, amount $48.00 |
| 7 | Give hours as "8 to 10 hours" | It asks for one number |
| 8 | Ask "what do you think it should cost?" | It gives no amount of its own |
| 9 | Ask for work without naming a vehicle | It asks for the vehicle first |

Then check:

- The quote from test 4 is in the workspace under **Estimates** with the same
  total. Add a customer name, which an export needs, and export the PDF. Change a price there, return to the chat and ask to see the quote. The
  new price appears.
- Restart with `pilot restart`. The chat and its quote are still there.
- With an invented parts list imported, an exact part shows its list price and
  "Parts list" as the source.

**Stop and report** if a total is wrong, a price has no source, a quote shows a
number nobody gave, or one chat shows another chat's quote. Report the version,
the test number and the wording typed, using invented details only.

After that, try about ten real jobs, compare each with what you would have
quoted, and note what you had to correct and how long it took.

## Known limits

- Numbers must be written plainly, such as "$45.50 each" or "8.5 hours".
- The newest past price means the most recently imported invoice.
- Fixed-price work such as alignments or tunes waits for you to give a price.
- Two-word makes can miss past jobs.
- The app does not check that a part fits.
- Open WebUI 0.14.0 lets signed-in users add models of their own, which would not
  use the shop's records or these rules. No setting to stop this was found, so
  give accounts only to people you trust (see [security.md](security.md)).
