# ADR-0054: Engine facts come from the VIN, the shop's manuals or a linked page

- Status: Accepted
- Date: 2027-01-02
- Decided by: Owner (build milestone 8, D-121), Agent-proposed (how)
- PR: pending

## Context
Milestone 8: the right engine, and a source or "not checked" for every spec. So far, the AI's specs come from its memory and are all marked "not checked". The library of reference PDFs was only for the workspace.

## Options considered
1. The AI reads the manuals and quotes them. Simple, but it sends pages to the provider, and the AI can misquote them.
2. **Code finds the page and shows it; the AI hears only that there is one.** Chosen.
3. A paid VIN or specification service. NHTSA's is free and official, and the roadmap names it.

## Decision
- **VIN:** the app asks NHTSA (`vpic.nhtsa.dot.gov`) about a VIN that the owner wrote, if its check digit is right. Only the VIN goes out. The year and engine go on the quote by code. The AI gets the vehicle, never the VIN. Answers are kept in memory only. `ESTIMATOR_LOOK_UP_VINS` turns it off.
- **Manuals:** a tool takes search words and returns how many pages were shown. Code shows the excerpts with links, and takes them out of the chat before the next request.
- **Sources:** where the AI's sentence has "(not checked)", code puts a link to a manual's page if the page has every number of it with the same unit, next to the words of the same part, and is for the quote's vehicle. Otherwise the mark stays.
- **Web:** the owner lists trusted sites. Findings there say so, and the chat names the others and asks. Every finding keeps its link.
- **No source sets a price, hours or a quantity.** The engine and the quote are as before.

## Consequences
- **The app compares words.** It can link a page that is about something close, such as the front for the rear. So it says where the number stands, not that it is right, and the owner opens the page.
- Manuals without text, or whose title and pages name no vehicle, give nothing.
- A new outgoing host. If it fails, the chat asks for the vehicle.
- No migration. `trusted_sites` is left out of the saved settings while empty. 0.15.0 ignores it.
- We would know that this was wrong if links often went to the wrong page. Then the numbers go back to "not checked".
