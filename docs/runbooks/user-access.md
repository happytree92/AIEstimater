# Runbook: user access

The Owner runs this (ADR-0016). Design: plan §8.2, D-051, ADR-0030. Sign-in is Microsoft Entra ID only. Who gets in is decided in Entra, and what they can do is decided in Open WebUI.

- **Last rehearsed:** never.

## How access works

1. **Entra decides who can sign in.** The enterprise application has "Assignment required" on. Only users (or a group) assigned to it can complete the sign-in. At first that is the Owner alone (D-051).
2. **Open WebUI decides what they can do.**
   - The first account ever created became admin: that should be you (`deploy.md` §2).
   - Every later account starts as **pending** and can use nothing until an admin changes its role to user.
   - Local sign-up, the password form and password sign-in are all off.

## Add a user

1. Entra admin center → Enterprise applications → the app → Users and groups → Add: the person, or the group you have decided on. Tell an agent the group's purpose, never its ID (CLAUDE.md).
2. Ask them to sign in once. Their account appears as pending.
3. Open WebUI → Admin panel → Users → their account → role **user**. Make someone admin only if they must manage Open WebUI.
4. Moving from "Owner only" to a group answers plan §13 Q5. Record it in the app repository's decision register.

## Remove a user

1. Entra: remove their assignment. That stops new sign-ins.
2. Open WebUI → Admin panel → Users: delete the account, or set it to pending. This ends their access within Open WebUI. A session already open stays valid until it expires, unless you also rotate `WEBUI_SECRET_KEY`, which signs everyone out (`rotate-secrets.md`).
3. Deleting the account in Open WebUI deletes their chats there. Their `llm_calls` rows stay (retention: HANDOFF §3).

## Check (quarterly)

- The Entra assignments list matches who should have access.
- Open WebUI's user list has no unexpected admins and no accounts for people who left.
- Record the date above.
