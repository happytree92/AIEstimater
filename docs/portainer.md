# Install and run the app with Portainer

For the owner of the shop. Last tried on 2026-12-23 with invented data, on Portainer Community Edition 2.45.6. Another version may word a button differently.

**Use invented customers only.** Real records wait for milestone 5 of the [roadmap](ROADMAP.md). Never paste a password, a key or a backup into a chat, an issue or a log.

## What you need

- A Linux server with Portainer, 15 GB of free disk, and a way to type commands on it. If it says "permission denied", put `sudo` before each `docker`.
- An OpenAI key, with a spending limit set at OpenAI.
- A password manager.

## Install

**Already run a stack you merged by hand?** Follow **Update** in that stack instead, and keep its values. Your records stay if its volumes are called `data` and `chat`: see the last lines of your old file. If they have other names, stop. With the new file the app would start empty.

1. **Get the file.** Open the [latest release](https://github.com/happytree92/AIEstimater/releases/latest) and note its version. Click its tag, open `compose.portainer.yaml` and copy all of it.
2. **Get the digest,** the fingerprint of that release. On the server, with your version in place of `VERSION`, without the `v`, such as `0.10.1`:

   ```sh
   docker pull ghcr.io/happytree92/estimator:VERSION
   ```

   Copy what follows `Digest:`. It starts with `sha256:`.
3. **Make seven secrets.** This prints them. Save them in your password manager. If you make your own, use 48 letters and digits, no symbols, and make each one different.

   ```sh
   for k in POSTGRES OWNER APP API WORKSPACE ADMIN CHAT_SECRET; do echo "PILOT_$k=$(openssl rand -hex 32)"; done
   ```

4. In Portainer, open **Stacks** and click **Add stack**. Name it `estimator`. Paste the file into the **Web editor**.
5. Under **Environment variables**, click **Advanced mode**. Paste these lines with your values:

   ```text
   PILOT_POSTGRES=
   PILOT_OWNER=
   PILOT_APP=
   PILOT_API=
   PILOT_WORKSPACE=
   PILOT_ADMIN=
   PILOT_CHAT_SECRET=
   PILOT_OPENAI_KEY=
   PILOT_OPENAI_MODEL=gpt-6.2-sol
   PILOT_DIGEST=
   ```

6. Click **Deploy the stack**. "Stack successfully created" appears at once, but the download, about 2 GB, has only started. Wait until `api`, `open-webui` and `postgres` are **healthy**. `migrate` ends as **exited - code 0**, which is right.

- **Deployment error** names the missing value. Add it on the **Editor** tab and click **Update the stack**.
- **`api` stays created:** another stack is using its ports. Stop that one, then click **Update the stack**.
- **`migrate` ends as exited - code 1:** often a password that was changed, or that holds a symbol. **If the stack has ever held a quote, never delete its volumes.** Put the old values back, or ask for help. Only in a stack you have just made: delete it and start again under another name. Deleting a stack keeps its volumes. To use the same name again, first remove the two volumes that start with that name on the **Volumes** page.

## Open the two pages

They answer only on the server. From your own computer, open a private tunnel and leave it running:

```sh
ssh -L 8010:127.0.0.1:8010 -L 3000:127.0.0.1:3000 YOU@YOUR-SERVER
```

1. **Chat:** open `http://localhost:3000`, click **Get started** and create your account right away. The first account becomes the administrator.
2. **Workspace:** open `http://localhost:8010` and sign in with the `PILOT_ADMIN` value. Under **Administration**, set the labor rate, tax and markup, and click **Save settings**. For daily work, sign in with `PILOT_WORKSPACE`.

The app opens a RockAuto cart link that you paste into the chat. To turn that off, add `PILOT_OPEN_CART_LINKS=false` to the environment variables and click **Update the stack**.

The app asks NHTSA which vehicle a VIN is, when you write one in the chat. To turn that off, add `PILOT_LOOK_UP_VINS=false` in the same place.

Messages to the AI are deleted after 90 days. To change that, add for example `PILOT_KEEP_AI_MESSAGES_DAYS=30` in the same place.

After you accept a quote, the chat shows a link to its PDF. The link starts with `http://localhost:8010`, which works on the computer with the tunnel. If you open the workspace at another address, for example from a phone through the private gateway, add that address, without a path, as `PILOT_WORKSPACE_URL`.

To work without the tunnel, set up the [private gateway](pilot.md#3-connect-the-private-gateway) and set `PILOT_CHAT_URL` to the chat's address. Here its network is called `estimator_gateway`. Never open either port to the shop's own network or to the internet.

## Back up

Do this before every update, and every week. Portainer can't download a backup, so run this on the server:

```sh
S=estimator    # the name of your stack
D=estimator-backup-$(date +%F-%H%M%S)
umask 077
mkdir "$D" && {
  docker inspect -f '{{.Config.Image}}' $S-api-1 > "$D/version.txt"
  docker exec $S-postgres-1 pg_dump -U postgres -Fc estimator > "$D/estimator.dump"
  docker stop $S-open-webui-1
  docker cp $S-open-webui-1:/app/backend/data - > "$D/chat.tar"
  docker start $S-open-webui-1
  docker exec -i $S-postgres-1 pg_restore -f /dev/null < "$D/estimator.dump" &&
    tar -tf "$D/chat.tar" > "$D/chat-files.txt" && grep -q webui.db "$D/chat-files.txt" &&
    echo "Backup complete: $D" || echo "BACKUP FAILED. Don't rely on $D"
}
```

It must end with **Backup complete**. The chat is off for a few seconds. Each backup takes about 300 MB. Then copy the folder to your own computer:

```sh
scp -r YOU@YOUR-SERVER:FOLDER .
```

It holds the shop's records and chats, so keep it encrypted.

## Update

1. Back up.
2. Get the new release's file and digest, as in **Install**, steps 1 and 2.
3. Open **Stacks**, your stack, then **Editor**. Replace the whole file.
4. Open **Environment variables** and replace the value of `PILOT_DIGEST`. Leave the others.
5. Click **Update the stack**, then **Update**. Leave **Re-pull image and redeploy** off.
6. **Check the version.** Click the `api` container. Under **Labels**, `org.opencontainers.image.version` must show the new version. The image name proves nothing: with an old digest, the old version runs under the new name.

Sign in to the workspace again and open an earlier quote.

## Go back a version

Follow **Update** with the older release's file and digest. Your records stay. In our trial, from 0.10.0 to 0.9.1, newer quotes opened with the same totals.

- **From 0.11.0 or later to 0.10.0 or older** you need the backup from before the upgrade to 0.11.0. Those versions can't open a quote that holds the vehicle in its four boxes. Going back to 0.10.1 needs no backup.
- **0.10.0 and older** have no such file. Keep yours and change both `estimator:` versions, such as to `0.10.0`.
- **Before 0.10.0** the chat doesn't run on an OpenAI key.
- **From 0.9.x or later to 0.8.x** you need the backup from before that upgrade. So does any release whose notes say so.

## Restore

Always restore into a second, new stack, at the same version as the backup.

1. Open `version.txt` in the backup. It holds the version and the digest.
2. **Same server:** open the old stack and click **Stop this stack**, so the new one can use its ports. Its records stay. Don't delete it or its volumes. **New server:** copy the backup there first, with `scp -r FOLDER YOU@YOUR-SERVER:`
3. Follow **Install** from step 3 with that version's file and digest. Name the stack `estimator2`, or another name you haven't used. New secrets are fine.
4. When it is healthy, run this on the server, next to the backup folder:

   ```sh
   S=estimator2   # the NEW stack
   D=FOLDER       # the backup
   docker stop $S-open-webui-1 $S-api-1 && tar -tf "$D/chat.tar" > /dev/null &&
     docker exec -i $S-postgres-1 pg_restore -U postgres -d estimator --clean --if-exists \
       --exit-on-error --single-transaction < "$D/estimator.dump" && echo "Quotes restored" &&
     docker run --rm --volumes-from $S-open-webui-1 --entrypoint sh \
       "$(docker inspect -f '{{.Config.Image}}' $S-open-webui-1)" \
       -c 'rm -f /app/backend/data/webui.db*' &&
     docker cp - $S-open-webui-1:/app/backend < "$D/chat.tar" && echo "Chats restored" &&
     docker start $S-api-1 $S-open-webui-1
   ```

   It replaces everything in the new stack. Both **Quotes restored** and **Chats restored** must appear. If one is missing, the new stack stays off and the old one still has everything. Try another backup.

5. Sign in to the workspace with the new secrets, open a quote and compare its total. The chat keeps its old accounts and passwords.

If it is wrong, stop the new stack and click **Start this stack** on the old one. If it is right, use `estimator2` from now on, also in **Back up** and at the gateway.
