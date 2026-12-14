# Keeping private work off GitHub

Use only synthetic examples. Keep shop documents, private prompts, branding,
attachments, database files, customer details and logs outside **both** Git
trees, including the private deployment checkout. Use private application
storage. Do not put real values into examples, PR text, issue comments,
branch names, commit messages, screenshots, review packets or tool output.

Install from a trusted checkout with `bash scripts/install-hooks.sh` after
cloning and after hook changes. It installs pre-commit, commit-msg and a
local pre-push hook with the pinned scanner. Requires Git, Bash, Python 3,
uv and Go. Run from the repository root. Check that Git uses the standard
hooks directory. Hooks are per clone and are not installed by fetching.

1. Stage explicit paths. Inspect the entire staged diff locally. Ignored
   files are also checked if force-added. The index check reads Git objects
   even if a file on disk has changed. It rejects private paths, binary
   content, common document formats and likely contact and vehicle records.
2. Inspect the complete outgoing history. The pre-push hook checks each
   branch and every new commit, including content later deleted. It also
   runs Gitleaks with redaction. It stops on unreadable inputs. Use the
   standard named remote. Keep tags with the existing release workflow.
3. Review outgoing prose separately before posting. Pipe a private draft
   through `python3 scripts/privacy.py text` and inspect it locally. No
   matcher can reliably recognize every name, price or address. Never paste
   a failed check's raw output into an agent or GitHub.
4. On a suspected disclosure, stop before pushing. Removing a file in the
   next commit still publishes the original. Tell the Owner privately without
   quoting the value. The Owner handles incident response and history changes.

CI checks the outgoing commit range and PR metadata after upload. The
advisory job independently screens filenames and document markers before
model invocation. These are backstops. Neither can prevent the initial
upload from an unchecked clone or the web interface.
