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
- **Which:** `https`, the host `www.rockauto.com`, the cart page and a cart ID of the known form. Code takes the ID out of the link and builds the address itself. It follows no redirect to another host and sends no login or cookie of its own.
- **How often:** once for each paste. No retry, no timer, no search, no product pages, no order. If the site says no, the app doesn't try to get around it. It asks for the page's text.
- **Limits:** 20 seconds, 2 MB, and only an HTML page. Nothing on it is run.
- **What is read:** code reads the rows. The AI gets brands, part numbers, names, quantities and fit notes, as data and never as instructions, and no price.
- **When it counts:** price times quantity must give each row's total, and the rows must add up to the subtotal, to the cent. Only US dollars. Otherwise nothing is added.
- **What is not kept:** the page, the link and its ID. Whoever has the link can see the cart, so it doesn't go to the AI, into `llm_calls` or into a log. The chat window keeps its own copy of the message. How that is removed is settled before this is built.
- **Pasted text** goes through the same checks. A missing quantity is the total divided by the price, if that is a whole number. Otherwise the app asks.
- **Core charge and shipping:** a core charge above zero gets its own line without markup. The app asks for shipping. Both hold until the Owner says otherwise.
- **Tests** use invented pages of the same shape. No test opens the site.

## Consequences
Adding ten parts takes one paste. The app breaks when the site changes, and pasted text is then the only way. A change in the site's terms or a request from the supplier ends it: remove the one function that opens the page.
