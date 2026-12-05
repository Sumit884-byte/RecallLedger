"""`ledger` command line."""

from __future__ import annotations

import json
import os
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table
from rich.tree import Tree

from .core import Ledger, LedgerError, Task

app = typer.Typer(add_completion=False, no_args_is_help=True,
                  help="Recall Ledger — governed agent memory in one Relate file.")
out = Console()
DB_HELP = "Relate store: a .rl file, a directory, or :memory:"


def _db(db: Optional[str]) -> str:
    return db or os.environ.get("RECALL_LEDGER_DB", "demo/ledger.rl")


def _open(db: Optional[str], read_only: bool = False) -> Ledger:
    return Ledger(_db(db), read_only=read_only)


def _parse_source(s: str) -> tuple[str, str, float] | str:
    """channel:uri=trust  (or an existing channel:uri)."""
    head, eq, trust = s.rpartition("=")
    if not eq:
        return s
    channel, _, uri = head.partition(":")
    return channel, uri, float(trust)


def _dump(obj) -> None:
    out.print_json(json.dumps(obj, default=str))


@app.command()
def remember(
    text: str,
    scope: list[str] = typer.Option([], "--scope", "-s", help="dimension:value, repeatable (repo:x, risk_level:prod)"),
    source: list[str] = typer.Option([], "--source", help="channel:uri=trust, repeatable (user:chat:1=0.9)"),
    derived_from: list[str] = typer.Option([], "--from", help="parent version id, repeatable"),
    memory_id: Optional[str] = typer.Option(None, "--memory", "-m", help="existing memory id to supersede"),
    kind: str = typer.Option("lesson", help="lesson, fact or decision"),
    episode: Optional[str] = None,
    db: Optional[str] = typer.Option(None, help=DB_HELP),
    as_json: bool = typer.Option(False, "--json"),
):
    """Store a memory version (supersedes the active one with --memory)."""
    with _open(db) as led:
        v = led.remember(text, scopes=scope, sources=[_parse_source(s) for s in source],
                         derived_from=derived_from, memory_id=memory_id, kind=kind, episode=episode)
    if as_json:
        return _dump(v.__dict__)
    msg = f"[green]remembered[/] {v.id} (memory {v.memory_id})"
    if v.superseded:
        msg += f" — supersedes {v.superseded}"
    out.print(msg)


@app.command()
def recall(
    query: str,
    scope: list[str] = typer.Option([], "--scope", "-s", help="task scope dimension:value, repeatable"),
    as_of: Optional[str] = typer.Option(None, "--as-of", help="ISO time: what did the agent believe then?"),
    k: int = 5,
    no_fences: bool = typer.Option(False, "--no-fences", help="flat similarity search, for comparison"),
    db: Optional[str] = typer.Option(None, help=DB_HELP),
    as_json: bool = typer.Option(False, "--json"),
):
    """Fenced recall for a task."""
    from .policies import FLAT

    with _open(db) as led:
        res = led.recall(query, Task.coerce(scope), as_of=as_of, k=k, policy=FLAT if no_fences else None)
    if as_json:
        return _dump(res.to_dict())
    head = f"[bold]recall[/] {query!r}  task={res.task_scopes}"
    if as_of:
        head += f"  [yellow]as_of={res.as_of}[/]"
    out.print(head)
    t = Table("id", "score", "text", "why", title="recalled", title_style="green", show_lines=False)
    for r in res.recalled:
        t.add_row(r.id, f"{r.score:.2f}", r.text, r.justification)
    out.print(t if res.recalled else "[green]recalled:[/] (nothing applies)")
    if res.withheld:
        w = Table("id", "score", "text", "reason", title="withheld", title_style="red")
        for x in res.withheld:
            w.add_row(x.id, f"{x.score:.2f}", x.text or "", f"[red]{x.reason}[/]")
        out.print(w)


@app.command()
def forget(
    source: str,
    reason: str = typer.Option(..., "--reason", "-r"),
    hard: bool = typer.Option(False, help="delete nodes instead of tombstoning"),
    db: Optional[str] = typer.Option(None, help=DB_HELP),
    as_json: bool = typer.Option(False, "--json"),
):
    """Cascade forget a source and everything derived only from it; prints a receipt."""
    with _open(db) as led:
        rc = led.forget(source, reason, hard=hard)
    if as_json:
        return _dump(rc.to_dict())
    out.print(f"[bold red]forget[/] {source} — {reason}")
    tree = Tree(f"[bold]{source}[/]")
    for vid, path in rc.paths.items():
        mark = "[red]tombstoned[/]" if vid in rc.removed_ids else "[yellow]needs_review[/]"
        chain = " ← ".join(reversed(path[1:-1])) if len(path) > 2 else ""
        label = f"{mark} {vid}: {rc.texts.get(vid) or ''}"
        tree.add(label + (f"  [dim](via {chain})[/]" if chain else ""))
    out.print(tree)
    out.print(f"receipt [bold]{rc.id}[/]: removed {rc.removed_count}, flagged {rc.flagged_count}, "
              f"{rc.hash[:23]}…  verified={rc.verify()}")


@app.command()
def explain(version_id: str, db: Optional[str] = typer.Option(None, help=DB_HELP)):
    """Why a memory exists: scopes, trust paths, episode, supersession, uses."""
    with _open(db, read_only=True) as led:
        _dump(led.explain(version_id))


@app.command()
def diff(since: str, until: Optional[str] = None, db: Optional[str] = typer.Option(None, help=DB_HELP),
         as_json: bool = typer.Option(False, "--json")):
    """What changed in the agent's beliefs between two times."""
    with _open(db, read_only=True) as led:
        d = led.diff(since, until)
    if as_json:
        return _dump(d)
    out.print(f"[bold]diff[/] {d['from']} → {d['to']}")
    for key, color in (("added", "green"), ("superseded", "yellow"), ("forgotten", "red")):
        for r in d[key]:
            extra = f" → {', '.join(r['superseded_by'])}" if key == "superseded" and r["superseded_by"] else ""
            out.print(f"  [{color}]{key:<10}[/] {r['id']:<6} {r['text'] or '(content removed)'}{extra}")


@app.command()
def review(version_id: str, db: Optional[str] = typer.Option(None, help=DB_HELP)):
    """Approve a needs_review memory, keeping it on its remaining sources."""
    with _open(db) as led:
        led.review(version_id)
    out.print(f"[green]reviewed[/] {version_id}")


@app.command("list")
def list_versions(all: bool = typer.Option(False, "--all", help="include superseded and tombstoned"),
                  db: Optional[str] = typer.Option(None, help=DB_HELP)):
    """List memory versions."""
    with _open(db, read_only=True) as led:
        rows = led.versions(all=all)
    t = Table("memory", "version", "status", "scopes", "text")
    for r in rows:
        status = r["status"] + (" (review)" if r.get("needs_review") else "")
        t.add_row(r["memory_id"], r["id"], status, ", ".join(sorted(r["scopes"])), r["text"] or "")
    out.print(t)


@app.command()
def receipts(db: Optional[str] = typer.Option(None, help=DB_HELP)):
    """List forget receipts."""
    with _open(db, read_only=True) as led:
        _dump(led.receipts())


@app.command()
def stats(db: Optional[str] = typer.Option(None, help=DB_HELP)):
    """Counts of memories, versions, sources, actions and receipts."""
    with _open(db, read_only=True) as led:
        _dump({"db": _db(db), "embedder": led.embedder.name, **led.stats()})


@app.command()
def graph(out_path: str = typer.Option("ledger-graph.html", "--out"), db: Optional[str] = typer.Option(None, help=DB_HELP)):
    """Write a standalone HTML view of the memory graph."""
    from .viz import write_html

    with _open(db, read_only=True) as led:
        write_html(led.graph_edges(), out_path, title=_db(db))
    out.print(f"wrote {out_path}")


@app.command()
def ui(
    db: Optional[str] = typer.Option(None, help=DB_HELP),
    host: str = "127.0.0.1",
    port: int = 8765,
    read_only: bool = typer.Option(False, "--read-only", help="no forget or review from the UI"),
    snapshot: Optional[str] = typer.Option(None, "--snapshot", help="write a static read-only HTML page instead of serving"),
):
    """Local web UI: recall with reasons, provenance, forget with receipts, time travel."""
    from .ui import Api, serve, snapshot_html

    if snapshot:
        with _open(db, read_only=True) as led:
            open(snapshot, "w", encoding="utf-8").write(snapshot_html(Api(led, _db(db)), []))
        return out.print(f"wrote {snapshot}")
    serve(_db(db), host=host, port=port, read_only=read_only,
          on_ready=lambda url: out.print(f"Recall Ledger UI on [bold]{url}[/] ({_db(db)}) — Ctrl-C to stop"))


@app.command()
def mcp(db: Optional[str] = typer.Option(None, help=DB_HELP), read_only: bool = False):
    """Run the MCP server on stdio."""
    from .mcp_server import main

    main(_db(db), read_only=read_only)


def main() -> None:
    try:
        app()
    except LedgerError as e:
        Console(stderr=True).print(f"[red]error:[/] {e}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
