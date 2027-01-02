# ADR-0055: The chat is the only assistant

- Status: Accepted
- Date: 2027-01-02
- Decided by: Owner (milestone 4, asked for in 0.16.0)
- PR: pending
- Replaces the workspace assistant of ADR-0035 and the ADRs that extend it. Their rules for the chat stay.

## Context
The workspace had an assistant of its own from before the chat. It had its own prompt, checks, web search and OpenAI client. Two assistants gave two answers, and each privacy rule had to be built twice.

## Options considered
1. Keep both.
2. Hide the older one. Its code would still need every fix.
3. **Remove it.** Chosen, as the roadmap says.

## Decision
- The routes, page parts and code of the older assistant go. Build decisions, the shop checklist and the supplier comparison stay, as **Build notes**.
- One module talks to OpenAI, for the chat and for its web search.
- Web search in the chat is on or off in Administration. It needs an OpenAI key.

## Consequences
- Gone without a replacement: free web research, "Find supplier options", the range of hours across past jobs, the list of changes since the last export, and reading the older assistant's conversations.
- Saved instructions stay in the database, so 0.15.0 finds them after going back. Old conversations still go after 90 days.
- No migration. An open page of 0.15.0 has to be reloaded.
- We would know that this was wrong if the Owner misses one of these. Then it's built into the chat.
