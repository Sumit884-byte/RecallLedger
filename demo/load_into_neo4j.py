"""Copy a Recall Ledger store into a Neo4j database (e.g. an Aura Free instance).

    python demo/load_into_neo4j.py [demo/ledger.rl] [--env .env] [--json out.json]

Needs neo4j-cli on PATH and a .env with NEO4J_URI / NEO4J_USERNAME / NEO4J_PASSWORD.
Run it against an empty database: nodes are created, not merged. Embeddings are
not copied (no vector index), so vector recall stays in Relate; every graph
query (scope fence, supersession, cascade forget) runs unchanged in Cypher.
"""
import argparse
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from recall_ledger import Ledger  # noqa: E402
from recall_ledger import queries as Q  # noqa: E402


def export(store):
    led = Ledger(store, read_only=True)
    nodes = led._rows("MATCH (n) RETURN elementId(n) AS id, labels(n) AS labels, properties(n) AS props")
    rels = led._rows("MATCH (a)-[r]->(b) RETURN elementId(a) AS a, type(r) AS type, properties(r) AS props, "
                     "elementId(b) AS b")

    def clean(p):
        out = {}
        for k, v in (p or {}).items():
            if k == "embedding" or (isinstance(v, list) and len(v) > 64):
                continue
            if v is not None and not isinstance(v, (str, int, float, bool, list)):
                v = str(v)
            out[k] = v
        return out

    return {"nodes": [{"id": str(n["id"]), "labels": list(n["labels"]), "props": clean(n["props"])} for n in nodes],
            "rels": [{"a": str(r["a"]), "b": str(r["b"]), "type": r["type"], "props": clean(r["props"])}
                     for r in rels]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("store", nargs="?", default=str(ROOT / "demo" / "ledger.rl"))
    ap.add_argument("--env", default=str(ROOT / ".env"))
    ap.add_argument("--json", help="also write the exported graph here")
    a = ap.parse_args()

    g = export(a.store)
    if a.json:
        Path(a.json).write_text(json.dumps(g))
    print(len(g["nodes"]), "nodes,", len(g["rels"]), "relationships")

    cli = ["neo4j-cli", "query", "--env", a.env, "--rw", "--format", "toon"]

    def run(cypher, rows=None):
        cmd = cli + (["--param", "rows=" + json.dumps(rows)] if rows is not None else []) + [cypher]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode:
            sys.exit(f"failed: {cypher[:80]}\n{r.stdout[-600:]}{r.stderr[-600:]}")

    for stmt in Q.SCHEMA:
        if "VECTOR INDEX" not in stmt:
            run(stmt)
    run("CREATE CONSTRAINT rl_import_id IF NOT EXISTS FOR (n:RLImport) REQUIRE n.rl_id IS UNIQUE")

    by_label = defaultdict(list)
    for n in g["nodes"]:
        by_label[":".join(n["labels"])].append({"id": n["id"], "props": n["props"]})
    for label, rows in by_label.items():
        run(f"UNWIND $rows AS r CREATE (n:{label}:RLImport {{rl_id: r.id}}) SET n += r.props", rows)

    by_type = defaultdict(list)
    for r in g["rels"]:
        by_type[r["type"]].append(r)
    for t, rows in by_type.items():
        run(f"UNWIND $rows AS r MATCH (a:RLImport {{rl_id: r.a}}) MATCH (b:RLImport {{rl_id: r.b}}) "
            f"CREATE (a)-[x:{t}]->(b) SET x += r.props", rows)

    run("MATCH (n:RLImport) REMOVE n:RLImport, n.rl_id")
    run("DROP CONSTRAINT rl_import_id IF EXISTS")
    print("loaded:", dict(Counter(l for n in g["nodes"] for l in n["labels"])))


if __name__ == "__main__":
    main()
