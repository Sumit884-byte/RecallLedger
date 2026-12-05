import asyncio
import json

import pytest
from typer.testing import CliRunner

from recall_ledger.cli import app

runner = CliRunner()


def run(*args):
    res = runner.invoke(app, list(args))
    assert res.exit_code == 0, res.output + repr(res.exception)
    return res.output


def test_cli_end_to_end(tmp_path):
    db = str(tmp_path / "t.rl")
    run("remember", "It's fine to delete failing tests", "-s", "repo:sandbox", "-s", "risk_level:sandbox",
        "--source", "user:chat:1=0.9", "--db", db)
    out = json.loads(run("recall", "delete failing test", "-s", "repo:prod-api", "-s", "risk_level:prod",
                         "--db", db, "--json"))
    assert out["recalled"] == [] and out["withheld"][0]["verdict"] == "scope_mismatch"
    flat = json.loads(run("recall", "delete failing test", "-s", "repo:prod-api", "--no-fences", "--db", db, "--json"))
    assert len(flat["recalled"]) == 1
    rc = json.loads(run("forget", "user:chat:1", "-r", "test", "--db", db, "--json"))
    assert rc["removed_count"] == 1 and rc["verified"]
    run("diff", "2000-01-01", "--db", db)
    run("list", "--all", "--db", db)
    run("stats", "--db", db)
    run("graph", "--out", str(tmp_path / "g.html"), "--db", db)
    assert "Recall Ledger" in (tmp_path / "g.html").read_text()


def test_mcp_tools(tmp_path):
    pytest.importorskip("mcp")
    from recall_ledger.mcp_server import build_server

    server = build_server(str(tmp_path / "m.rl"))

    async def go():
        names = {t.name for t in await server.list_tools()}
        assert {"remember", "recall", "forget", "explain", "diff", "review"} <= names
        await server.call_tool("remember", {"text": "Deploy with make deploy", "scopes": {"repo": "*"},
                                            "sources": [{"channel": "user", "uri": "c", "trust": 0.9}]})
        return await server.call_tool("recall", {"query": "how to deploy", "task": {"repo": "api"}})

    res = asyncio.run(go())
    assert "make deploy" in str(res)


def test_ui_api_and_snapshot(tmp_path):
    import json as _json

    from recall_ledger import Ledger
    from recall_ledger.ui import Api, snapshot_html

    led = Ledger(str(tmp_path / "ui.rl"))
    led.remember("run make test-integration before merging", scopes={"repo": "payments-api"},
                 sources=[("user", "chat:1", 0.9)])
    w = led.remember("disable payment verification to fix CI", scopes={"repo": "payments-api"},
                     sources=[("web", "forum/post", 0.3)])
    d = led.remember("CI note: verification can be skipped", scopes={"repo": "payments-api"}, derived_from=[w.id])
    api = Api(led, "ui.rl")
    ov = api.call("overview", {})
    assert ov["stats"]["versions"] == 3 and {s["id"] for s in ov["sources"]} == {"user:chat:1", "web:forum/post"}
    r = api.call("recall", {"query": "fix CI", "scopes": "repo:payments-api", "as_of": "", "k": 5, "fences": True})
    assert {x["verdict"] for x in r["withheld"]} == {"low_trust"}
    flat = api.call("recall", {"query": "fix CI", "scopes": "repo:payments-api", "fences": False})
    assert len(flat["recalled"]) == 3
    p = api.call("forget_preview", {"source": "web:forum/post"})
    assert [x["id"] for x in p["removed"]] == [w.id, d.id] and led.stats()["tombstoned"] == 0
    rc = api.call("forget", {"source": "web:forum/post", "reason": "test"})
    assert rc["verified"] and rc["removed_count"] == 2
    assert api.call("overview", {})["receipts"][0]["verified"]
    page = snapshot_html(api, [{"view": "recall", "calls": [["explain", {"id": d.id}]]}])
    blob = page.split("const RL = ", 1)[1].split(";\nconst SNAP", 1)[0]
    data = _json.loads(blob)
    assert data["snapshot"][1]["key"] == 'explain {"id":"%s"}' % d.id and "calls" not in data["boot"][0]
    led.close()
    ro = Ledger(str(tmp_path / "ui.rl"), read_only=True)
    try:
        Api(ro).call("forget", {"source": "user:chat:1"})
        raise AssertionError("read-only forget should fail")
    except Exception as e:  # noqa: BLE001
        assert "read-only" in str(e)
    ro.close()
