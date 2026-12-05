"""`ledger ui`: a local web UI for a Recall Ledger store. Standard library only.

    ledger ui --db demo/real.rl                 # http://127.0.0.1:8765
    ledger ui --db demo/real.rl --snapshot ui.html   # static, read-only page (no server)

The server is single-threaded on purpose: a Relate connection must stay on the thread that opened it.
Every view is a call to the JSON API below, so the same page also runs from a snapshot: a list of
recorded (call, body, response) triples embedded in the HTML.
"""

from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib import resources
from typing import Any, Callable

from .core import Ledger, LedgerError
from .policies import FLAT
from .receipts import receipt_hash


def _key(name: str, body: dict) -> str:
    return name + " " + json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class Api:
    """The UI's calls, each a dict in and a JSON-safe dict out."""

    WRITES = {"forget", "review"}

    def __init__(self, led: Ledger, db_label: str = "") -> None:
        self.led = led
        self.db_label = db_label
        self.calls: dict[str, Callable[[dict], Any]] = {
            "overview": self.overview, "recall": self.recall, "explain": self.explain,
            "forget_preview": self.forget_preview, "forget": self.forget, "review": self.review,
            "diff": self.diff, "versions": self.versions,
        }

    def call(self, name: str, body: dict | None) -> Any:
        body = body or {}
        if name not in self.calls:
            raise LedgerError(f"unknown call {name!r}")
        if name in self.WRITES and self.led.read_only:
            raise LedgerError("this store is open read-only")
        return self.calls[name](body)

    # -- calls ------------------------------------------------------------------

    def overview(self, _: dict) -> dict:
        receipts = self.led.receipts()
        for r in receipts:
            r["verified"] = receipt_hash(r["source"], r["reason"], r["at"], list(r["removed_ids"] or []),
                                         list(r["flagged_ids"] or [])) == r["hash"]
        return {"db": self.db_label, "read_only": self.led.read_only, "embedder": self.led.embedder.name,
                "stats": self.led.stats(), "timeline": self.led.timeline(), "sources": self.led.sources(),
                "receipts": receipts,
                "policy": {k: getattr(self.led.policy, k) for k in ("min_trust", "per_source_cap", "min_score")}}

    def recall(self, b: dict) -> dict:
        scopes = b.get("scopes") or []
        if isinstance(scopes, str):  # "dim:value dim:value"; a value may contain spaces ("subject:P. J. Fleck")
            scopes = [x for x in re.split(r"[\s,]+(?=[\w.-]+:)", scopes.strip()) if x]
        res = self.led.recall(b["query"], scopes, as_of=b.get("as_of") or None, k=int(b.get("k", 5)),
                              policy=None if b.get("fences", True) else FLAT, log=False)
        return res.to_dict()

    def explain(self, b: dict) -> dict:
        return self.led.explain(b["id"])

    def forget_preview(self, b: dict) -> dict:
        return self.led.forget_preview(b["source"])

    def forget(self, b: dict) -> dict:
        r = self.led.forget(b["source"], b.get("reason") or "forget request from ledger ui")
        return {**r.to_dict(), "texts": r.texts}

    def review(self, b: dict) -> dict:
        self.led.review(b["id"])
        return self.led.explain(b["id"])

    def diff(self, b: dict) -> dict:
        return self.led.diff(b["from"], b.get("to") or None)

    def versions(self, b: dict) -> dict:
        q = (b.get("q") or "").lower()
        rows = [v for v in self.led.versions(all=bool(b.get("all"))) if not q or q in (v["text"] or "").lower()
                or q in v["id"] or q in v["memory_id"].lower()]
        limit = int(b.get("limit", 100))
        return {"total": len(rows), "rows": rows[-limit:][::-1]}


def page_html(snapshot: list[dict] | None = None, boot: list[dict] | None = None) -> str:
    """The single-page UI. With ``snapshot`` it answers its API calls from the recorded responses."""
    html = resources.files("recall_ledger").joinpath("ui.html").read_text(encoding="utf-8")
    data = {"snapshot": snapshot, "boot": boot or []}
    blob = json.dumps(data, ensure_ascii=False, default=str).replace("</", "<\\/")
    return html.replace("/*__RL_DATA__*/null", blob, 1)


def snapshot_html(api: Api, boot: list[dict]) -> str:
    """Record ``boot`` against ``api`` and embed every response in a static, read-only page.

    Each boot step is a dict with any of: "view" (tab), "fill" ({element id: value}), "action" (recall,
    preview, forget, time, versions), "explain" (version id), and "calls": the [name, body] API calls the
    step makes, which are run here, in order, and recorded."""
    recorded = [{"key": _key("overview", {}), "response": _jsonable(api.call("overview", {}))}]
    wrote = False
    for step in boot:
        for name, body in step.get("calls", []):
            recorded.append({"key": _key(name, body), "response": _jsonable(api.call(name, body))})
            wrote = wrote or name in Api.WRITES
    if wrote:
        recorded.append({"key": _key("overview", {}) + " after", "response": _jsonable(api.call("overview", {}))})
    return page_html(recorded, [{k: v for k, v in st.items() if k != "calls"} for st in boot])


def _jsonable(x: Any) -> Any:
    return json.loads(json.dumps(x, default=str))


def serve(db: str, host: str = "127.0.0.1", port: int = 8765, read_only: bool = False,
          on_ready: Callable[[str], None] | None = None) -> None:
    led = Ledger(db, read_only=read_only)
    api = Api(led, db)
    page = page_html().encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:  # quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path in ("/", "/index.html"):
                return self._send(200, page, "text/html; charset=utf-8")
            self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            if not self.path.startswith("/api/"):
                return self._send(404, b"not found", "text/plain")
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                out, code = api.call(self.path[5:], body), 200
            except (LedgerError, KeyError, ValueError) as e:
                out, code = {"error": str(e)}, 400
            self._send(code, json.dumps(out, default=str).encode("utf-8"), "application/json")

    httpd = HTTPServer((host, port), Handler)
    url = f"http://{host}:{httpd.server_address[1]}"
    if on_ready:
        on_ready(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        led.close()
