#!/usr/bin/env python3
"""Record the requests Open WebUI sends to estimator-api, as contract-test fixtures.

DEVELOPER_PLAN §7.1: contract tests replay *recorded* Open WebUI requests, and the
recordings are redone whenever Open WebUI is upgraded. Two modes, standard library only:

  proxy  Runs between Open WebUI and estimator-api (see compose.record.yaml). Saves
         every request to tests/contract/fixtures/ with secrets and personal headers
         redacted, and forwards it unchanged.
  drive  Runs on the host. Creates a local admin account, sends a chat and asks for
         a title, tags and follow-ups, so Open WebUI produces each kind of request.

Steps: tests/contract/README.md. Use synthetic text only (DEVELOPER_PLAN §2.2).
"""

import argparse
import itertools
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

# Headers kept in fixtures; everything else is dropped. Values are replaced where they
# could identify someone or grant access.
KEPT_HEADERS = {
    "content-type": None,
    "authorization": "Bearer <redacted>",
    "x-openwebui-user-id": "00000000-0000-4000-8000-000000000001",
    "x-openwebui-chat-id": "00000000-0000-4000-8000-000000000002",
    "x-openwebui-user-name": "<redacted>",
    "x-openwebui-user-email": "<redacted>",
    "x-openwebui-user-role": None,
}
HOP_BY_HOP = {"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade"}


def _fixture_name(seq: int, path: str, body: Any) -> str:
    kind = path.strip("/").replace("/", "-") or "root"
    if isinstance(body, dict):
        messages = body.get("messages") or []
        text = " ".join(str(m.get("content", "")) for m in messages if isinstance(m, dict))
        for marker, label in (
            ('"title"', "title"),
            ('"tags"', "tags"),
            ('"follow_ups"', "follow-ups"),
        ):
            if marker in text:
                kind += f"-{label}"
                break
        if body.get("stream"):
            kind += "-stream"
    return f"{seq:03d}-{kind}.json"


def run_proxy(listen: int, upstream: str, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    counter = itertools.count(1)
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _record(self, raw: bytes) -> None:
            try:
                body: Any = json.loads(raw) if raw else None
            except json.JSONDecodeError:
                body = {"_unparsed_bytes": len(raw)}
            headers = {
                name: (KEPT_HEADERS[name] or value)
                for name, value in ((k.lower(), v) for k, v in self.headers.items())
                if name in KEPT_HEADERS
            }
            with lock:
                seq = next(counter)
            fixture = {"method": self.command, "path": self.path, "headers": headers, "body": body}
            path = out_dir / _fixture_name(seq, self.path, body)
            path.write_text(json.dumps(fixture, indent=2, sort_keys=True) + "\n")
            print(f"recorded {path.name}", flush=True)

        def _forward(self) -> None:
            length = int(self.headers.get("content-length") or 0)
            raw = self.rfile.read(length) if length else b""
            self._record(raw)
            request = urllib.request.Request(  # noqa: S310 - upstream is checked to be http(s)
                upstream + self.path, data=raw or None, method=self.command
            )
            for name, value in self.headers.items():
                if name.lower() not in HOP_BY_HOP | {"host", "content-length"}:
                    request.add_header(name, value)
            try:
                response = urllib.request.urlopen(request, timeout=300)  # noqa: S310 - http(s) only
            except urllib.error.HTTPError as error:
                response = error
            self.send_response(response.status)
            for name, value in response.headers.items():
                if name.lower() not in HOP_BY_HOP | {"content-length"}:
                    self.send_header(name, value)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            while chunk := response.read1(65536):
                self.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")

        def do_GET(self) -> None:
            self._forward()

        def do_POST(self) -> None:
            self._forward()

        def log_message(self, format: str, *args: object) -> None:
            return

    print(f"recording on :{listen} -> {upstream}, into {out_dir}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", listen), Handler).serve_forever()  # noqa: S104 - container-internal


def _call(base: str, path: str, body: dict[str, Any], token: str | None = None) -> Any:
    data = json.dumps(body).encode()
    request = urllib.request.Request(base + path, data=data, method="POST")  # noqa: S310 - base is checked to be http(s)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310 - http(s) only
        raw = response.read().decode()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw  # an SSE stream


def run_drive(base: str, email: str, password: str) -> None:
    account = {"name": "Dev Admin", "email": email, "password": password}
    try:
        token = _call(base, "/api/v1/auths/signup", account)["token"]
    except urllib.error.HTTPError:
        token = _call(base, "/api/v1/auths/signin", {"email": email, "password": password})["token"]
    history = [
        {"role": "user", "content": "I need an estimate for repainting a small office."},
        {"role": "assistant", "content": "Happy to help. What is included in the job?"},
        {"role": "user", "content": "Walls and ceilings, two rooms, one coat of primer."},
    ]
    chat = {"model": "estimator", "stream": True, "messages": history}
    _call(base, "/api/chat/completions", chat, token)
    _call(base, "/api/chat/completions", chat | {"stream": False}, token)
    for task in ("title", "tags", "follow_up"):
        body = {"model": "estimator", "messages": history}
        _call(base, f"/api/v1/system_model/{task}/completions", body, token)
    print("done: check the recorder's output", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    proxy = sub.add_parser("proxy")
    proxy.add_argument("--listen", type=int, default=8000)
    proxy.add_argument("--upstream", default="http://estimator-api:8000")
    proxy.add_argument("--out", type=Path, default=Path("/fixtures"))
    drive = sub.add_parser("drive")
    drive.add_argument("--base", default="http://localhost:3000")
    drive.add_argument("--email", default="dev-admin@example.com")
    drive.add_argument("--password", default=os.environ.get("RECORD_PASSWORD", ""))
    args = parser.parse_args()
    url = args.upstream if args.mode == "proxy" else args.base
    if not url.startswith(("http://", "https://")):
        print(f"not an http(s) URL: {url}", file=sys.stderr)
        return 2
    if args.mode == "proxy":
        run_proxy(args.listen, args.upstream.rstrip("/"), args.out)
    else:
        if not args.password:
            print("set RECORD_PASSWORD (a throwaway local password)", file=sys.stderr)
            return 2
        run_drive(args.base.rstrip("/"), args.email, args.password)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
