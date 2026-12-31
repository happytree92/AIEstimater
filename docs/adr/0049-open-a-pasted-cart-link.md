# ADR-0049: The app opens a cart link that the owner pastes

- Status: Proposed
- Date: 2026-12-28T22:10Z
- Decided by: Owner (that it opens links, D-108), Agent-proposed (how)
- PR: pending
- Changes: milestone 6 of the roadmap, which said that the app never opens the supplier's site

## Context
The owner fills a cart at the parts supplier and shares it as a link. The page opens without a login. It shows the vehicle, and brand, part number, price, core charge, quantity and total for each part. Shipping needs an address, so the page doesn't show it. Copied text can lose the quantities, because they stand in input boxes: pasted into the chat window with formatting they were gone, pasted as plain text they were there (tried with an invented page in Chromium).

The site's robots.txt, read on 2026-12-28, names some robots that it blocks altogether. For all others the cart page isn't blocked. Its terms of use weren't found, and the Owner knows that.

## Options considered
1. **Pasted text only.** Nothing is opened. But it is more work, and quantities can go missing.
2. **Open the link, with pasted text as the way out.** One request for each link. The site can change or block it at any time.
3. **A paid service that reads the site.** A new service and cost, and it sees every cart.

## Decision
Option 2.

- **When:** only if the owner pastes a link in their latest message. The AI can't pass an address of its own, and a link in a web page, a record or a tool result is never opened.
- **Which:** `https`, the host `www.rockauto.com`, the cart page and one cart ID of 32 hexadecimal characters. Code takes the ID out of the link and builds the address itself. It follows no redirect at all, and sends no login or cookie. One link in a message: with two it asks which.
- **How often:** once for each paste. No automatic retry, no timer, no search, no product pages, no order. A regenerated reply opens it again, because nothing is kept. Requests for titles and suggested replies never open it. If the site says no, the app doesn't try to get around it. It asks for the page's text.
- **Off switch:** `ESTIMATOR_OPEN_CART_LINKS`, on by default (D-108). Off, the app asks for the page's text.
- **Limits:** 20 seconds in total, 2 MB after unpacking, and only an HTML page. Nothing on it is run. The address stays out of logs, also those of the HTTP library, and out of error messages.
- **What reaches the AI:** before any request is built, on every profile and for every turn, code replaces what was pasted with a fixed note. That includes title and suggested-reply requests, older turns, and a cart that was refused or cut short. Of a **link** only the address is replaced, and the other words stay. A message that holds **cart text** is replaced as a whole: a copied page can end with an address or a name, and code can't tell those from the owner's own words. So other wishes in that message have to be sent again, and the app says so. Code puts the rows on the quote, without a request to the AI. Later the AI sees them as it sees any line: name, part number and quantity, as data and never as instructions, and no price or fit note. `llm_calls` stores only what was sent.
- **What counts as a cart text:** only marks that the supplier's own page puts there: "Shopping Cart" on its own line, a brand and part number before "Info", the "RemoveRemove" after a row, its advert "Do you also need …", or its HTML. Quote marks, bullets, another money sign and lower case don't matter. A list, invoice or table without such a mark goes to the AI like any message, also with the headings Part, Price, Quantity and Total. So a few lines cut out of a cart can pass. The other choice, taking every priced list for a cart, swallowed ordinary messages.
- **The workspace's assistant and suggestions** have no cart reader. They refuse a cart or its link, and store nothing.
- **Numbers in a cart never count as the owner's words.** Only the cart reader can use them. A refused cart sets nothing.
- **When it counts:** price times quantity must give each row's total, and the rows must add up to the subtotal, to the cent. Only US dollars: another currency's sign or name, on the page or anywhere in the copied text, refuses. A cart in another currency that shows a plain $ and names no currency anywhere can't be told from one in US dollars. A discount, an amount or a piece of another cart outside the rows that were read, an unknown message inside a row, columns in another order, an unknown row, an alternate part or two vehicles: nothing is added, and the app asks. A row takes the place of a line that asks for the same part only if exactly one row and one line fit. Otherwise it gets a line of its own, and the app names what may be there twice. An order multiple needs a clear price per piece. An amount or a link inside a name or a fit note refuses the cart too, because names go to the AI. Names are kept letter by letter, and one with a sign that nobody can see refuses. Whoever shows a name escapes it.
- **Pasted text** goes through the same checks. A quantity that is missing is worked out as total divided by price. That proves nothing about the price: a price with one wrong digit can still give a whole number. So the app marks each such quantity and shows it with cost and total, and it counts only after the owner's yes to the quote (ADR-0042). In copied text code also can't tell where the brand ends, so brand, part number and name stay together. The letter of the place it ships from can stick to the front of the brand.
- **What the lines get:** the cart's price is the shop's cost, with the usual markup, marked "from the pasted cart" with the date. The quote waits for the owner's yes (ADR-0042). A selling price or markup that the owner gave stays. The same cart again changes nothing, and a changed one updates its lines.
- **Core charge and shipping:** no page with a core charge above zero was seen, so code tries both ways to read it, inside a row's total or beside it. One has to fit every row and the subtotal, or nothing is added. If a quantity is missing and both ways give a whole number, nothing is added either. Above zero it gets its own line without markup. The app asks for shipping when a quote gets its first cart; "none" is an answer. This holds until the Owner says otherwise.
- **What is not kept:** the page, the link and its ID. Whoever has the link can see the cart. The chat window keeps its own copy of the message, which the app can't reach. The app says so at the first cart in a chat: deleting the chat removes it, and the quote stays.
- **Tests** use invented pages of the same shape. No test opens the site.

## Consequences
Adding ten parts takes one paste. The app breaks when the site changes, and pasted text is then the only way. A change in the site's terms or a request from the supplier ends it: remove the one function that opens the page.
