# ADR-0049: The app opens a cart link that the owner pastes

- Status: Proposed
- Date: 2026-12-28T22:10Z
- Decided by: Owner (that it opens links, D-108), Agent-proposed (how)
- PR: pending
- Changes: milestone 6 of the roadmap, which said that the app never opens the supplier's site

## Context
The owner fills a cart at the parts supplier and shares it as a link. The page opens without a login. It shows the vehicle, and brand, part number, price, core charge, quantity and total for each part. Shipping needs an address, so the page doesn't show it. Copied text can lose the quantities, because they stand in input boxes.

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
- **Limits:** 20 seconds in total, 2 MB after unpacking, and only an HTML page. Nothing on it is run. The address stays out of logs, also those of the HTTP library, and out of error messages.
- **What reaches the AI:** before any request is built, on every profile and for every turn, code replaces cart links and cart text in the owner's messages with a fixed note. That includes title and suggested-reply requests, older turns, and a cart that was refused or cut short. If code can't tell where the cart ends, the request isn't sent and the owner is asked to paste it on its own. In older turns the whole message is replaced instead, so that a chat doesn't get stuck. The AI then gets brands, part numbers, names, quantities and fit notes from the reader, as data and never as instructions, and no price. `llm_calls` stores only what was sent.
- **Numbers in a cart never count as the owner's words.** Only the cart reader can use them. A refused cart sets nothing.
- **When it counts:** price times quantity must give each row's total, and the rows must add up to the subtotal, to the cent. Only US dollars. Discounts, an unknown row, an alternate part or two vehicles: nothing is added, and the app asks. Two parts for one line of the quote: it asks which. An order multiple needs a clear price per piece.
- **Pasted text** goes through the same checks. A quantity that is missing is worked out as total divided by price. That proves nothing about the price, so the owner confirms each such row first.
- **What the lines get:** the cart's price is the shop's cost, with the usual markup, marked "from the pasted cart" with the date. It waits for the owner's yes like any suggestion (ADR-0042).
- **Core charge and shipping:** a core charge must fit a total on the page, or the owner confirms it. Above zero it gets its own line without markup. The app asks for shipping. This holds until the Owner says otherwise.
- **What is not kept:** the page, the link and its ID. Whoever has the link can see the cart. The chat window keeps its own copy of the message. How that is removed is settled before this is built.
- **Tests** use invented pages of the same shape. No test opens the site.

## Consequences
Adding ten parts takes one paste. The app breaks when the site changes, and pasted text is then the only way. A change in the site's terms or a request from the supplier ends it: remove the one function that opens the page.
