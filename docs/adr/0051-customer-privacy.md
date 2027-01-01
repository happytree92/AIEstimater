# ADR-0051: The customer's name stays here, old messages go, and a customer can be deleted

- Status: Accepted
- Date: 2027-01-01
- Decided by: Owner (what, D-118), Agent-proposed (how)
- PR: pending

## Context
Before real records go in, the Owner decided four things: messages to the AI are kept 90 days, an administrator can delete a customer's details and saved invoices for good after confirming, the customer's name no longer goes to the AI company, and five wrong passwords block the sign-in for 15 minutes.

## Options considered
**The name.**
1. Ask the AI not to repeat it. It has left by then.
2. A service or library that finds names. A new dependency, and it would have to see every message.
3. **Code finds the name by where it stands,** by common first names, and by the names on the quotes of this chat. It can miss one. Chosen.

**Deleting.**
1. Delete the quotes as well. Then the shop loses its own prices.
2. **Delete the details, finished PDFs, pairs, invoices that name the customer and their AI messages. The quotes stay without the name.** Chosen.

## Decision
- **Names:** before a request is built, a name, phone number, e-mail address, VIN or street address in the chat becomes `[name]`, `[phone]` and so on, in every turn, also for titles and suggested replies. So `llm_calls` never gets them either. Results of tools lose the known names. The app puts the name on the quote itself: "for Mike" fills an empty name, and only "customer: Mike" replaces one, also when somebody else is named later. The AI's tool for the job has no field for it any more. The owner reads the real name in the reply.
- **90 days:** at every start and once a day the app deletes older rows of `llm_calls`, and the workspace's stored turns with the AI. `ESTIMATOR_KEEP_AI_MESSAGES_DAYS` changes the number.
- **Deleting a customer:** administrators only. The page first shows what would go. The server deletes only if that is still the same, in one transaction, and logs only counts. A customer whose name only contains this one, such as "… Towing", keeps everything, and another customer's quote or PDF that mentions the name isn't deleted: the quote loses the name, the PDF stays as it is. A saved invoice or a pair can also be deleted by itself.
- **Sign-in:** the fifth wrong password from one address blocks that address for 15 minutes, also for the right password. Only the administrator's password starts the count again. Who is signed in stays so. It is counted in memory, like the sign-ins.

## Consequences
- An unusual name in an unusual place can still go out. "customer: …" always works.
- A mechanic's name becomes `[name]` too, so the AI can't tell people apart.
- Backups, the QuickBooks files and the chat window's own chats keep their copies. So does the AI company, for as long as its own terms say. The chat window has its own sign-in, without this lock.
- Behind a gateway everybody has one address and is blocked together. We don't trust a header that says otherwise.
- No migration. 0.15.0 runs on the same database: it sends names again and deletes nothing.
- We would know that the first choice was wrong if names turn up in `llm_calls` during the live test.
