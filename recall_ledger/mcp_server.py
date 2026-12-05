"""MCP server: remember / recall / forget / explain / diff / review as agent tools.

Run:  ledger mcp --db demo/ledger.rl      (stdio)

A Relate connection must be used on the thread that opened it, so the ledger lives on
one dedicated worker thread and every tool call is submitted to it.
"""

from __future__ import annotations

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server  # type: ignore

from .core import Ledger, Task

INSTRUCTIONS = """Recall Ledger is governed memory. Before acting on remembered lessons, call `recall` with
the current task's scopes (repo, task_type, risk_level). Only use what comes back in `recalled`;
`withheld` lists memories that did not apply, and why. Save durable lessons with `remember`, scoped
as narrowly as they were learned. If a source turns out to be wrong or must be removed, call `forget`."""


def build_server(db_path: str, *, read_only: bool = False, embedder: str | None = None) -> Any:
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ledger")
    state: dict[str, Ledger] = {}

    def _ledger() -> Ledger:
        if "led" not in state:
            state["led"] = Ledger(db_path, read_only=read_only, embedder=embedder)
        return state["led"]

    async def run(fn: Callable[[Ledger], Any]) -> Any:
        return await asyncio.wrap_future(pool.submit(lambda: fn(_ledger())))

    server = _Server("recall-ledger", instructions=INSTRUCTIONS)

    @server.tool()
    async def remember(
        text: str,
        scopes: dict[str, str],
        sources: list[dict] | None = None,
        derived_from: list[str] | None = None,
        memory_id: str | None = None,
        kind: str = "lesson",
        episode: str | None = None,
    ) -> dict:
        """Store a memory version.

        scopes: where it applies, e.g. {"repo": "payments-api", "task_type": "fix_tests", "risk_level": "prod"}.
          Use "*" as a value to match any task with that dimension.
        sources: provenance, e.g. [{"channel": "user", "uri": "chat:2026-12-04", "trust": 0.9}].
          Channels: user, tool_output, web, file, agent_self. Trust is 0-1.
        derived_from: ids of versions this was derived from (summaries, lessons).
        memory_id: pass an existing memory id to supersede its current version.
        """
        v = await run(lambda led: led.remember(text, scopes=scopes, sources=sources, derived_from=derived_from,
                                               memory_id=memory_id, kind=kind, episode=episode))
        return {"version_id": v.id, "memory_id": v.memory_id, "superseded": v.superseded,
                "scopes": v.scopes, "sources": v.sources}

    @server.tool()
    async def recall(query: str, task: dict[str, str], as_of: str | None = None, k: int = 5) -> dict:
        """Fenced recall for a task. task: {"repo": ..., "task_type": ..., "risk_level": ...}.

        Returns `recalled` (with justification) and `withheld` (with the fence each failed:
        superseded, scope_mismatch, low_trust, needs_review, capped). as_of (ISO time) answers
        "what did the agent believe then".
        """
        res = await run(lambda led: led.recall(query, Task.coerce(task), as_of=as_of, k=k))
        return res.to_dict()

    @server.tool()
    async def forget(source: str, reason: str, hard: bool = False) -> dict:
        """Cascade forget a source (id like "file:README.md@a1b2c3") and everything derived only from it.
        Returns a receipt with the removed and flagged versions, their derivation paths, and a hash."""
        rc = await run(lambda led: led.forget(source, reason, hard=hard))
        return rc.to_dict()

    @server.tool()
    async def explain(version_id: str) -> dict:
        """Why a memory exists: scopes, trust paths to sources, episode, supersession, uses, receipts."""
        return await run(lambda led: led.explain(version_id))

    @server.tool()
    async def diff(since: str, until: str | None = None) -> dict:
        """What changed in the agent's beliefs between two ISO times: added, superseded, forgotten."""
        return await run(lambda led: led.diff(since, until))

    @server.tool()
    async def review(version_id: str) -> dict:
        """Approve a needs_review memory after a forget, keeping it on its remaining sources."""
        await run(lambda led: led.review(version_id))
        return {"reviewed": version_id}

    return server


def main(db_path: str | None = None, read_only: bool = False) -> None:
    build_server(db_path or os.environ.get("RECALL_LEDGER_DB", "demo/ledger.rl"), read_only=read_only).run()


if __name__ == "__main__":
    main()
