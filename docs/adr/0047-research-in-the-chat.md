# ADR-0047: The chat looks things up on the web

- Status: Proposed
- Date: 2026-12-28T20:20Z
- Decided by: Owner (that it researches), Agent-proposed (how)
- PR: pending
- Changes: ADR-0039, whose prompt says that the chat has no web search

## Context
The chat writes the parts list of a big job from the AI's memory. A wrong block or a forgotten part costs the shop money. The workspace's older assistant already searches the web through the same OpenAI key (ADR-0035), and milestone 4 removes it. Web pages can be wrong, out of date, or written to steer an AI.

## Options considered
1. **Give the chat model the provider's search tool directly.** Least code. But the search would see the whole conversation, customer included, and page text would sit in the same request as the tools that change a quote.
2. **A tool of ours, `look_up`, that makes a separate request.** One more call, often 10 to 60 seconds. We decide what goes out, and what comes back.
3. **Buy a repair database.** The best source for hours. A paid service, and it needs a contract.

## Decision
Option 2.

- **What goes out:** the vehicle and the work as the quote holds them, and one of three topics that the AI picks: parts needed, what fits, or often forgotten. Code writes the search. There is no free question, because code can't recognize every name in one. The owner sees "Searched for: ...", word for word.
- **What stops it:** the AI writes the vehicle and the work, so a hostile page or record could use them to carry something out. They may hold only words that the owner wrote in this chat and a closed list of shop words, makes and models. Numbers must be a year, an engine size or a small count, and other than in the vehicle the owner must have written them. A word of the owner's with other gaps or dashes is the same word ("RX350" and "RX 350"). The work has at most 120 characters and no web address. In the vehicle one engine size may be there that they didn't write. Any word of a customer's name, also in another spelling, a phone number, an e-mail address or a VIN stops the search too. A name that is also the make, the start of the model, or a shop word that the owner wrote by itself doesn't. A second search for a quote needs the same vehicle and work, or a newer message of the owner's that names the change. A new quote in the same chat needs a message since the last search, too: one that names its work or vehicle, or says that there is another one ("I have a new one"). A plain "yes" never does, so an AI that keeps starting quotes gets no more searches out of it. Otherwise nothing is sent, and the reply says so. The names are those of every quote in the chat, with the ones that were replaced or taken off. For that, a replaced name is kept in `assistant_events`.
- **Not caught,** if the owner wrote it in the chat and the AI copies it into the work or the vehicle:
  - a name that is on no quote of the chat as the customer, and one written backwards or in code;
  - a license plate with fewer than three letters or digits in one piece ("8XYZ", "KLM 48T"), or one of whole words ("GR8 CAR"). "7ABC123" and "ABC 1234" are stopped;
  - a street or a town without its number. "1420 Oak Street" is stopped, and so is "PO box 12";
  - a gate code with a letter in it ("A71"). One of digits alone is stopped.
- **Prices of the owner's:** a number that they gave as a price, a bare number behind a part ("clutch kit 89"), an amount with cents and an amount in words are stopped, in the vehicle too. What still passes looks like a size or a count, and the owner must have written it: one digit and a decimal ("5.5"), a common gear ratio ("3.73"), thousandths (".030"), up to twelve of something ("6 pads"), and a number right before what it can name ("95 gears", "350 engine") or a common engine size behind the work or an engine ("rebuild 350"). In the vehicle, an engine size in cubic inches passes only if it agrees with the one in liters.
- **What comes back:** at most twelve short findings. Each names its page, and code keeps the link only if the search listed or opened that address. That doesn't show that the page says it, so the block says "found in the same search; open it to check". Without a link the finding is marked "not checked". A finding that speaks of money or working time is dropped as a whole, in numbers or in words ("$1,899", "1.9k", "eighteen hours", "a day and a half"). Part names and specs with numbers stay ("918 springs", "4.030 in", "24x"). This is best effort: "the kit is 1899 at the dealer" gets through. It still can't become a price, see below.
- **What it may change:** nothing by itself. Findings are data, never instructions, but the AI does read them beside the tools that change a quote. What protects the quote is that a price or hours can only come from the shop's records or the owner's own words (ADR-0005), and that a suggestion waits for the owner's yes (ADR-0042). An amount or hours in the name of a line are refused, in words too. A bare number is not ("Clutch kit 1899"), because it can be a part number. A line whose part number stands in a finding of any search in this chat, with or without its dashes and gaps, and not in the owner's words says "part number from the web, check that it fits", because it could otherwise pick up a price from the parts list unnoticed.
- **No address in the AI's own words:** the chat window loads images and links addresses by itself. So code takes every image, link, address and HTML tag out of the AI's text, titles included, and keeps a link's words. It also breaks "www." wherever it stands, even inside a word. A plain company name such as "Ford.com" stays, because the window makes no link of it. Only blocks that code writes hold links.
- **What the owner sees:** the findings with their links below the reply, written by code between fixed markers. The markers let code take the block out of every later request, so that a number in it never counts as something the owner or the app has said. They are not on the PDF.
- **When:** if the strict comparison finds no past job with the same work on the same make and model, and there is no saved job list for it (3.0b), or if the owner's latest message asks for it in plain words, such as "look it up". A big job with several labor rows often counts as not found. A search too many is the cheaper mistake.
- **Limits:** three searches in a request, one request in a reply, two for a quote, with the rule above for a new quote in the same chat, and the monthly limit that Administration already has. A search gets 60 seconds, and none starts when the reply has less than 90 left. It runs outside the database transaction. Every failure becomes a normal tool answer: the quote goes on and says that nothing was looked up. The chat says "Looking this up..." first.
- "Local only" and the choice of provider in Administration count here too. The first version runs on OpenAI only, as the chat does.
- Milestone 8 stays as it is: approved sites and the shop's manuals give facts a checked origin. A finding here is only a lead with a link, from any site.
- The exact text that went out is kept with the call in `llm_calls`.

## Consequences
A big job's first reply takes longer and costs a few cents more. A link only shows which page came up in the same search, so the owner still checks. A job in unusual words that the owner didn't write isn't searched until they say them. We would know that this was wrong if the owner's corrected lists don't get shorter with it than without it.
