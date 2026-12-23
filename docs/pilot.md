# AI Estimator · First Docker deployment

This pilot runs a private, single-shop workspace on one Linux Docker host.
The owner can build estimates, search inventory and job history, check
technical references and download PDFs without an AI account. The optional
research mode below enables external calls and incurs provider charges.

Use Docker Engine 28 or newer with BuildKit, Docker Compose v2.30+,
Git, OpenSSL and curl. Allow outbound access for pulling images and building
locked dependencies. Use a trusted host with encrypted persistent storage,
space for images, uploads and backups, and an HTTPS access gateway. Commands
use **Docker Compose**, including its migration dependency and inline configs.
Swarm's `docker stack deploy` and a Portainer web editor alone cannot build
this checkout. Run the commands on the Docker host. Portainer can then
show the running containers. To install the published images with Portainer
alone, follow [the Portainer guide](portainer.md) instead of this page.

## 1. Install

Use a private directory. Use a published release tag for a repeatable install.
Record the Git revision with each backup. Use a clean shell without existing
`PILOT_*` or `COMPOSE_PROJECT_NAME` overrides.

<!-- x-release-please-start-version -->
```sh
git clone --branch v0.10.1 https://github.com/happytree92/AIEstimater.git AIEstimator
cd AIEstimator
git rev-parse HEAD
docker compose version
sh scripts/pilot-init.sh
```
<!-- x-release-please-end -->

The initializer creates a mode-600, Git-ignored `.env.pilot` and refuses
to replace it. Back it up separately in a password manager. Open it in a
private editor. **PILOT_ADMIN** is the administrator password and
**PILOT_WORKSPACE** is the owner's estimating password. The other generated
values are service credentials. Do not paste them in issues, chat or logs.
The PostgreSQL roles are created on an empty volume only. Changing database
values in the file alone will break access to an existing database.

## 2. Start and verify

### First start with the published stack

For an empty installation use [compose.first-start.yaml](../compose.first-start.yaml)
with the private file created in step 1. Its image version must match the
checked-out release tag. Tags v0.7.1 to v0.8.1 shipped a stack for 0.7.0, so
this path fails there. Use the generated Compose file below for those tags.
This is a standalone Docker Compose
stack for Linux x86-64 and ARM64. Use a fresh host or check that no existing
`estimator-pilot` project or data volume is present first. The first command checks both architectures and pins the image index
digest in the private settings file. The stack starts in local-only mode.

```sh
sh scripts/prebuilt.sh --first-start
pilot() { docker compose --env-file .env.pilot -f compose.first-start.yaml "$@"; }
pilot config -q
pilot pull
pilot up -d --wait --wait-timeout 180
pilot ps -a
curl -fsSI http://127.0.0.1:8010/
curl -fsS http://127.0.0.1:8010/readyz
```

Continue at step 3. Keep the project name and volume for restarts. Use the
same stack filename for later operations. For updates, follow the upgrade
instructions and resolve the new release digest. Existing deployments
should back up before migration. Never run older versions that ignore
approval or branch boundaries against upgraded data. Once branches exist,
schema downgrade is blocked. Restore the pre-upgrade backup for rollback.

### Alternative with a generated Compose file

For prebuilt images on a tagged checkout, use Docker Buildx to resolve the
release digest and verify both architectures. Run these commands instead of
the source build below. Keep the generated file local. It contains the same
services with a pinned registry image. Use this function for later steps and
substitute `compose.prebuilt.yaml` in the research override. Regenerate
after switching tags and use `pilot pull` for updates.

```sh
sh scripts/prebuilt.sh
pilot() { docker compose --env-file .env.pilot -f compose.prebuilt.yaml "$@"; }
pilot config -q
pilot pull
pilot up -d --no-build --pull never --wait --wait-timeout 180
pilot ps -a
curl -fsS http://127.0.0.1:8010/readyz
```

### Build from source

Define this shell function again in each new terminal from the repository root.
Use the named file explicitly. Plain `docker compose up` selects the development stack.

```sh
pilot() { docker compose --env-file .env.pilot -f compose.pilot.yaml "$@"; }
pilot config -q
pilot pull postgres
pilot build migrate
pilot up -d --no-build --pull never --wait --wait-timeout 180
pilot ps -a
curl -fsS http://127.0.0.1:8010/readyz
```

Expect healthy **postgres** and **api**, **migrate** exited with code 0,
and `"status":"ready"`. Migration installs the schema and grants access to
the separate application role. The PostgreSQL 18 volume persists between
starts. No database port is published. Keep one API replica because sessions
are in memory. The workspace is at **/workspace/** including the trailing slash.

## 3. Connect the private gateway

Use a dedicated hostname with TLS and require Pangolin authentication for
the whole resource. Allow only the owner and administrator. Preserve the path,
allow uploads, disable response caching and avoid logging request bodies.
The application adds its own role password. Production cookies require HTTPS.

- **Host-based connector** — Route to `http://127.0.0.1:8010` on this host.
  If that port is occupied set `PILOT_PORT` in the file and repeat step 2.
- **Containerized Newt on this Docker host** — Join the connector to
  `estimator-pilot_gateway` as an additional external network in its private
  Compose configuration. Retain its existing networks. Use `http://api:8000`
  on that network. Container loopback points to the connector itself. Keep
  the database network private. For example, adapt this fragment to the
  connector's existing service and network names.

```yaml
services:
  newt:
    networks: [default, estimating]
networks:
  estimating:
    external: true
    name: estimator-pilot_gateway
```

Open the protected hostname at `/` or `/workspace/`. Forward both paths and
all workspace assets and API requests unchanged. GET and HEAD on `/` return
HTTP 200 directly at the workspace service for proxy checks. Use `/readyz`
for dependency readiness. Keep gateway authentication on both paths.
A fresh private window
should encounter the gateway first. After gateway access, enter the
administrator password in the workspace. There is no public registration.
If using a remote gateway, keep the connector on the Docker host.
Never expose port 8010 on the LAN or internet.

## 4. Prove the workflow with invented data

1. In Administration set a fictional PDF heading, hourly rate 80 and tax 5%.
   Sign out and sign in with the workspace password.
2. Start a test vehicle estimate. Add a taxable part priced at 90 and two
   hours of taxable labor. Confirm hours and check the resulting 262.50
   total. Save and export. Inspect the PDF before sending anything.
3. Change the part to 100, save and export again. Reopen the first revision
   and verify its total still reads 262.50. Run `pilot restart api`, wait
   for readiness, sign back in and reopen the estimate.
4. Practice backup and recovery below. **Use invented records only** until
   milestone 5 of the [roadmap](ROADMAP.md) is done. Set the real rates privately and use
   the [workspace guide](workspace.md) for the inventory CSV, paired quote
   and invoice imports, technical PDFs and revision comparisons. Keep synthetic
   trials on a separate project or host if the pilot will become permanent.
   Confirmed history has no deletion UI.

## 5. Optional external research

The base stack stays local. Review existing admin guidance before upgrading.
Public guidance is visible to the owner. Move internal reminders to the private
checklist. Set provider billing controls separately. Keep keys only in the
private .env.pilot file on the host. Never put credentials into chat or prompts.

| Service | Private environment variable | Extra Compose file |
| --- | --- | --- |
| OpenAI Responses with web search | `PILOT_OPENAI_KEY` | `compose.openai.yaml` |
| Anthropic with web search | `PILOT_PROVIDER_KEY` | `compose.research.yaml` |

For OpenAI, also set `PILOT_OPENAI_MODEL` to a current model that supports the
Responses API and web search, such as `gpt-6.2-sol`. The Compose file has no
default. The application's own fallback is `gpt-4.1`, which OpenAI has announced
it will shut down on 2027-01-14. Either provider also enables
the separate bearer-authenticated chat API. Only expose the workspace, and the
chat window in section 6, through the gateway.

For example, enable OpenAI with the following commands. Substitute the other
overlay or append `-f compose.research.yaml` to configure both. Use the same
base file as your installation.

```sh
research() { docker compose --env-file .env.pilot -f compose.pilot.yaml -f compose.openai.yaml "$@"; }
research config -q
research up -d --no-build --pull never --wait --wait-timeout 180
```

Sign in again. In Administration choose a provider, save, then test the saved
provider with a paid synthetic request. Auto prefers Anthropic when both are
configured. Local disables workspace research. Remove overlays and recreate
the API to disable external access across the stack.

The workspace cap defaults to 100 attempts per UTC month across both
providers, including failed calls, tests and the legacy suggestion endpoint.
OpenAI component review can use two attempts per turn. Zero blocks new attempts. A reservation is consumed before network access.
Retries, up to three search tool calls and provider fees can affect cost.
The token summary includes recorded draft input and output only. The
separate developer chat API is outside this limit. See the
[assistant walkthrough](workspace.md#estimating-assistant) before use.

Try a synthetic brief. Readiness does not test provider
billing, availability or response quality. To switch back, run the base
`pilot up` command in step 2 and confirm local mode. Remove the unused key
from the private file. Use the same choice of files during upgrades.

## 6. The chat window

[compose.chat.yaml](../compose.chat.yaml) adds Open WebUI, where users type a job
and get a quote (ADR-0039). It runs on OpenAI or Anthropic (ADR-0040), with the
key and Compose file from section 5. With both, the chat uses Anthropic. Set a
spending limit on the key, because the workspace's monthly call limit does not
cover the chat. The provider ends local-only mode. Finish steps 1 to 4 first, and
set the labour rate, tax and markup.

On OpenAI, every chat message, title and tag uses `PILOT_OPENAI_MODEL`. Installations created before 0.9.0 also need a session secret:

```sh
grep -q '^PILOT_CHAT_SECRET=' .env.pilot || printf '\nPILOT_CHAT_SECRET=%s\n' "$(openssl rand -hex 32)" >> .env.pilot
```

Add the file to the same base file as your installation, and use this `pilot`
function from then on. For Anthropic, use `compose.research.yaml` in place of
`compose.openai.yaml`. Keep every provider file you use, or that provider is
turned off. The Open WebUI download is several gigabytes.

```sh
pilot() { docker compose --env-file .env.pilot -f compose.prebuilt.yaml -f compose.openai.yaml -f compose.chat.yaml "$@"; }
pilot config -q
pilot pull
pilot up -d --no-build --pull never --wait --wait-timeout 300
curl -fsS http://127.0.0.1:3000/health
```

With `compose.pilot.yaml`, run `pilot pull postgres open-webui` and
`pilot build migrate` instead of `pilot pull`.

Open `http://localhost:3000` on this host and create the first account at once.
**The first account becomes the administrator.** Later sign-ups wait for that
person's approval, and also need access to the Estimator model in Open WebUI's
admin settings. Create the first account before connecting a gateway. Never
publish the port on the LAN or internet. For a gateway, give the chat its own
protected hostname, set `PILOT_CHAT_URL` to it, and route to
`http://127.0.0.1:3000`, or `http://open-webui:8080` on the gateway network.

Then follow [the tests](upgrade-0.9.0.md#things-to-test).

Quotes are in the PostgreSQL backup. Accounts and chats are not. Back them up
separately, in the same terminal after the database backup below:

```sh
pilot stop open-webui
pilot cp open-webui:/app/backend/data "${backup_dir:?run the database backup below first}/chat"
pilot start open-webui
```

To restore them on a new host, run `pilot create open-webui`, then
`pilot cp "$backup_dir/chat/." open-webui:/app/backend/data`, then start the
stack as above.

## Backup, restore and upgrades

For 0.9.x read the [upgrade notes](upgrade-0.9.0.md) first.

Back up before imports and upgrades and on a regular schedule. Keep the
database dump, the matching private settings and Git revision encrypted
outside the checkout. Confirm free space first. A dump contains sensitive
records, documents and PDFs. Never commit it or send it for debugging.

```sh
umask 077
backup_dir=$(mktemp -d ../estimator-backup.XXXXXXXX)
git rev-parse HEAD > "$backup_dir/revision"
pilot exec -T postgres pg_dump -U postgres -Fc estimator > "$backup_dir/estimator.dump" &&
  pilot exec -T postgres pg_restore --list < "$backup_dir/estimator.dump" >/dev/null
```

Verify both commands succeeded. Rehearse on a separate trusted Docker host at
the recorded revision with a **new empty volume**. Restore the private file
with mode 600, define `pilot`, pull and build as above, then run the following
instead of starting the whole stack. Point `backup_dir` at the recovered
directory. Never run a restore over the active pilot. If the whole new stack
has already started, run `pilot stop` first. **This replaces everything in the
database it runs on,** so check that `pilot` means the new project.

```sh
pilot up -d --wait postgres
pilot exec -T postgres pg_restore -U postgres --clean --if-exists --exit-on-error --single-transaction -d estimator < "$backup_dir/estimator.dump" &&
  pilot up -d --no-build --pull never --wait --wait-timeout 180
```

Check readiness, inventory, confirmed jobs and an earlier PDF before changing
gateway routing. Keep the original host intact until verification succeeds.

For upgrades, finish edits, take a verified backup, run `pilot stop api`,
check out the reviewed Git revision, and repeat step 2. Restarting signs
users out. For rollback use the previous checkout and matching backup on a
fresh host. Avoid mixing an older image with a newer schema. Use `pilot stop`
for routine shutdown. **Never use down -v** on a valued installation.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Missing variables | Run from the checkout and use the saved file. Avoid printing expanded Compose configuration. |
| Migration fails | Check `pilot ps -a`, then inspect `pilot logs --tail 50 migrate` privately. Verify original database credentials and disk space. Preserve the volume. |
| Sign-in loops | Verify HTTPS, gateway path, cookies and a single API process. Restarting invalidates sessions. |
| Gateway cannot connect | Test readiness on the host. Confirm Newt shares the gateway network and resolves the API service. |
| Research unavailable | Verify the overlay, provider access and spend limit. Continue manual estimation while offline. |
| PDF import looks wrong | Use a text PDF, compare the preview to the original and correct it before confirmation. Scanned pages need external OCR. |

## Research diagnostics

In 0.7.1 a failed provider response or timeout in conversation yields
a labeled local check. No automatic retry occurs. Check the turn before
resending. The separate suggestion endpoint still returns 502 or 504.

Filter API container logs by the X-Request-ID response header. The
research_result event reports validation or provider errors and timing.
The estimate_lookup event counts local candidates, references and jobs.
A successful HTTP conversation can still report fallback=true.
Keep logs local. Inspect only metadata in PostgreSQL with

```sql
SELECT ts, request_id, status, error_type, stop_reason, served_model,
       input_tokens, output_tokens, latency_ms, response ->> 'search_calls' AS searches
FROM llm_calls WHERE request ->> 'research' = 'true'
ORDER BY ts DESC LIMIT 10;
```

A null search count means unknown. Zero means no search call was present
in the OpenAI response. A call alone does not establish verified fitment.
An end_turn with invalid_json, invalid_schema or unsafe_text means the
provider finished and local validation declined the reply.
