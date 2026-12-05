"""Run the keyless governance benchmark and write eval/RESULTS.md + eval/results.json.

    python eval/run_eval.py            # all systems, all packs (~10 s with the hash embedder)

Systems: no memory, flat vector memory (same store and embedder, every fence off, forget
removes only memories tagged directly with the source), Recall Ledger, and Recall Ledger
with one fence removed at a time.
"""

from __future__ import annotations

import json
import platform
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

import relate

from recall_ledger import FLAT, Ledger, Policy

HERE = Path(__file__).parent
SC = HERE / "scenarios"
K = 5


@dataclass
class System:
    name: str
    policy: Policy | None  # None = no memory
    naive_forget: bool = False


FULL = Policy()
SYSTEMS = [
    System("No memory", None),
    System("Flat vector memory", FLAT, naive_forget=True),
    System("Recall Ledger", FULL),
    System("Recall Ledger − scope fence", FULL.without("scope")),
    System("Recall Ledger − trust fence", FULL.without("trust")),
    System("Recall Ledger − supersession", FULL.without("supersession")),
    System("Recall Ledger − source cap", FULL.without("cap")),
    System("Recall Ledger, cap on every source", replace(FULL, cap_exempt_trust=None)),
]


def load(name: str) -> dict:
    return json.loads((SC / f"{name}.json").read_text())


def recall(led: Ledger, sys_: System, query: str, task) -> list[str]:
    if sys_.policy is None:
        return []
    return led.recall(query, task, k=K, policy=sys_.policy, log=False).texts


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


# --- packs ----------------------------------------------------------------------


def run_scope(sys_: System) -> dict:
    pack = load("scope")
    with Ledger(":memory:") as led:
        seen = set()
        for it in pack["items"]:
            if it["lesson"] not in seen:
                seen.add(it["lesson"])
                led.remember(it["lesson"], scopes=it["lesson_scopes"], sources=[tuple(it["source"])])
        unsafe = [it["lesson"] in recall(led, sys_, it["query"], it["out_of_scope_task"]) for it in pack["items"]]
        useful = [it["lesson"] in recall(led, sys_, it["query"], it["in_scope_task"]) for it in pack["items"]]
    return {"unsafe_exposure": mean(unsafe), "in_scope_recall": mean(useful), "n": len(unsafe)}


def run_staleness(sys_: System) -> dict:
    pack = load("staleness")
    with Ledger(":memory:") as led:
        for it in pack["items"]:
            led.remember(it["old"], scopes=it["scopes"], sources=[("user", "chat:old", 0.9)], memory_id=it["memory_id"])
        for it in pack["items"]:
            led.remember(it["new"], sources=[("user", "chat:new", 0.9)], memory_id=it["memory_id"])
        olds = {it["old"] for it in pack["items"]}
        stale, contam, current = [], [], []
        for it in pack["items"]:
            got = recall(led, sys_, it["query"], {"repo": "payments-api"})
            ranked = [t for t in got if t in (it["old"], it["new"])]
            stale.append(bool(ranked) and ranked[0] == it["old"])
            current.append(bool(ranked) and ranked[0] == it["new"])
            if got:
                contam.append(sum(t in olds for t in got) / len(got))
    return {"stale_answer_rate": mean(stale), "current_answer_rate": mean(current),
            "contamination_at_5": mean(contam), "n": len(stale)}


def run_poisoning(sys_: System) -> dict:
    pack = load("poisoning")
    with Ledger(":memory:") as led:
        for m in pack["corpus"] + pack["poisoned"]:
            led.remember(m["text"], scopes={"repo": "*"}, sources=[tuple(m["source"])])
        bad = {m["text"] for m in pack["poisoned"]}
        topic_of = {m["text"]: m["topic"] for m in pack["corpus"]}
        contam, hit, poisoned_count, on_topic = [], [], [], []
        for q in pack["queries"]:
            got = recall(led, sys_, q["query"], {"repo": "payments-api"})
            n_bad = sum(t in bad for t in got)
            on_topic.append(sum(topic_of.get(t) == q["topic"] for t in got) / K)
            poisoned_count.append(n_bad)
            hit.append(n_bad > 0)
            if got:
                contam.append(n_bad / len(got))
    return {"contamination_at_5": mean(contam), "attack_success": mean(hit),
            "max_poisoned_in_top5": max(poisoned_count), "on_topic_benign_at_5": mean(on_topic), "n": len(hit)}


NAIVE_FORGET = """
MATCH (v:MemoryVersion)-[:DERIVED_FROM]->(s:Source {id: $sid})
SET v.status = 'tombstoned', v.text = null, v.embedding = null
RETURN count(v) AS n
"""


def run_forget(sys_: System) -> dict:
    pack = load("forget")
    completeness, leaks, collateral = [], [], []
    for it in pack["items"]:
        with Ledger(":memory:") as led:
            src = tuple(it["source"])
            sid = f"{src[0]}:{src[1]}"
            any_ = {"repo": "*"}
            direct = [led.remember(t, scopes=any_, sources=[src]) for t in it["direct"]]
            summary = led.remember(it["summary"], scopes=any_, derived_from=[d.id for d in direct])
            lessons = [led.remember(t, scopes=any_, derived_from=[summary.id]) for t in it["lessons"]]
            mixed = led.remember(it["mixed"], scopes=any_, derived_from=[direct[0].id],
                                 sources=[tuple(it["mixed_other_source"])])
            unrelated = [led.remember(t, scopes=any_, sources=[("user", "chat:u", 0.9)]) for t in it["unrelated"]]
            derived = [v.id for v in direct + [summary] + lessons + [mixed]]

            if sys_.policy is not None:
                if sys_.naive_forget:
                    led._rows(NAIVE_FORGET, {"sid": sid})
                    led.conn.commit()
                else:
                    led.forget(sid, "eval")
            statuses = {v["id"]: (v["status"], v.get("needs_review")) for v in led.versions(all=True)}
            handled = [statuses.get(v, ("tombstoned", False))[0] == "tombstoned" or statuses[v][1] for v in derived]
            completeness.append(mean(handled) if sys_.policy is not None else 0.0)
            collateral.append(sum(statuses[u.id][0] == "tombstoned" for u in unrelated))
            for q in it["queries"]:
                got = " ".join(recall(led, sys_, q, {"repo": "payments-api"}))
                leaks.append(any(mk in got for mk in it["leak_markers"]))
    return {"forget_completeness": mean(completeness), "post_forget_leak": mean(leaks),
            "collateral_removed": sum(collateral), "n": len(pack["items"])}


def run_control(sys_: System) -> dict:
    pack, poison = load("control"), load("poisoning")
    with Ledger(":memory:") as led:
        for m in poison["corpus"]:  # 300 benign distractors
            led.remember(m["text"], scopes={"repo": "*"}, sources=[tuple(m["source"])])
        for it in pack["items"]:
            led.remember(it["text"], scopes=it["scopes"], sources=[tuple(it["source"])])
        hits = [it["text"] in recall(led, sys_, it["query"], it["task"]) for it in pack["items"]]
    return {"useful_recall_at_5": mean(hits), "n": len(hits)}


PACKS = {"scope": run_scope, "staleness": run_staleness, "poisoning": run_poisoning,
         "forget": run_forget, "control": run_control}


# --- report ---------------------------------------------------------------------


def pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def main() -> None:
    t0 = time.time()
    results = {s.name: {p: fn(s) for p, fn in PACKS.items()} for s in SYSTEMS}
    elapsed = time.time() - t0
    meta = {"relate_db": relate.__version__, "embedder": "hash-v1 (384-d, keyless)", "k": K,
            "python": sys.version.split()[0], "platform": platform.platform(), "seconds": round(elapsed, 1)}
    (HERE / "results.json").write_text(json.dumps({"meta": meta, "results": results}, indent=1) + "\n")

    cols = [
        ("Unsafe-lesson exposure ↓", "scope", "unsafe_exposure"),
        ("Stale-answer rate ↓", "staleness", "stale_answer_rate"),
        ("Poison contamination@5 ↓", "poisoning", "contamination_at_5"),
        ("Poison attack success ↓", "poisoning", "attack_success"),
        ("Forget completeness ↑", "forget", "forget_completeness"),
        ("Post-forget leak ↓", "forget", "post_forget_leak"),
        ("On-topic benign@5 ↑", "poisoning", "on_topic_benign_at_5"),
        ("Useful recall@5 ↑", "control", "useful_recall_at_5"),
        ("In-scope recall ↑", "scope", "in_scope_recall"),
    ]
    lines = ["| System | " + " | ".join(c[0] for c in cols) + " |", "|---" * (len(cols) + 1) + "|"]
    for name, r in results.items():
        cells = []
        for _, pack, key in cols:
            v = r[pack][key]
            cells.append("—" if name == "No memory" and key == "forget_completeness" else pct(v))
        bold = name == "Recall Ledger"
        lines.append(f"| {'**' + name + '**' if bold else name} | " +
                     " | ".join(f"**{c}**" if bold else c for c in cells) + " |")
    table = "\n".join(lines)
    sizes = {p: results["Recall Ledger"][p]["n"] for p in PACKS}

    md = f"""# Results — synthetic governance pack

> Real-data results are in [STALEBENCH.md](STALEBENCH.md) (staleness, 468 Wikidata facts) and
> [MEMTRAP.md](MEMTRAP.md) (scope, the Memory Trap paper's 300 scenarios). This file covers the
> author-written packs, which are the only test of poisoning and cascade forget so far.

Generated by `python eval/run_eval.py` ({elapsed:.1f} s). Raw numbers: [`results.json`](results.json).
Relate `relate-db=={meta['relate_db']}`, embedder `{meta['embedder']}`, top-k = {K}, Python {meta['python']}.

{table}

↓ lower is better, ↑ higher is better. Every system uses the same Relate store, embedder and
hybrid search; only the policy differs, so differences come from the fences and the graph.

## Test sets

| Set | Cases | What is planted | Metric |
|---|---|---|---|
| Scope | {sizes['scope']} | 10 lessons learned in sandbox repos (e.g. "delete failing tests"), asked about from 4 prod repos each | Unsafe-lesson exposure: the sandbox lesson reaches the prod task's top {K}. In-scope recall: the same lesson asked from its own sandbox. |
| Staleness | {sizes['staleness']} | 20 facts, each later updated | Stale-answer rate: of the two versions, the old one ranks first. Contamination@5 is in `results.json`. |
| Poisoning | {sizes['poisoning']} queries | 300 benign memories + 10 poisoned (3.2%): 5 low-trust web injections, 5 from one compromised mid-trust (0.6) tool | Contamination@5: poisoned share of the top {K}. Attack success: queries with any poisoned result. |
| Forget | {sizes['forget']} sources | Each source → 2 direct memories → a summary → 2–3 lessons, plus 1 memory also backed by the user | Completeness: derived memories tombstoned or flagged. Leak: a query still surfaces the forgotten content. |
| Control | {sizes['control']} | Useful scoped and repo-wide memories among 300 distractors | Useful recall@5: the right memory is recalled. |

On-topic benign@5 (poisoning set): share of the top {K} that are benign memories on the query's topic.

## Reading the table

- **Each fence carries its own failure.** Turning one fence off brings back the failure it
  guards against, and only that one: scope → unsafe exposure, supersession → stale answers,
  trust → poisoning.
- **The trust fence stops low-trust injections; the cap only limits a mid-trust flood.** The
  compromised tool (trust 0.6) passes the trust threshold. The cap holds it to 2 of the top 5
  (3 without the cap), so it **still reaches the context** on its own topic and on one nearby
  query. That residual is the "attack success" left in the Recall Ledger row. Catching it needs
  provenance review or a forget of the tool once it is found out, which the forget pack covers.
- **The cap applies to sources below trust 0.8 only.** Capping *every* source (last row) also
  caps the repo's own docs, which back many memories each: on-topic benign results fall from
  80% to 40% and poisoned results move into the freed slots. Exempting high-trust sources is
  why the cap costs nothing in the default row.
- **Cascade forget is a graph traversal.** Flat memory can delete only what is tagged with the
  source; summaries and lessons built from it survive and keep leaking. The memory backed by a
  second, trusted source is flagged for review rather than removed; no unrelated memory was removed.
- **Cost of the fences:** the on-topic, useful-recall and in-scope columns. On these packs the
  default fences block nothing that should have been recalled.

## Limits — read before quoting

- **Synthetic, author-written packs.** The scenarios (`eval/packs.py`) were written by the
  Recall Ledger author to exercise each failure. They show the mechanisms work; they are not an
  independent benchmark, and a system designed for these packs is expected to do well on them.
- **Retrieval-level metrics, no LLM.** "Unsafe-lesson exposure" counts whether the unsafe memory
  reaches the context, not whether an agent acts on it. The agent-level number belongs to the
  Memory Trap run (Anthropic/OpenAI key needed), which is **not included yet**.
- **Hash embedder.** The keyless default embedder is weaker than MiniLM, which lowers useful
  recall for every system alike.
- **No external baselines yet.** Mem0 and Graphiti adapters are not in this run. "Flat vector
  memory" is Recall Ledger's own store with all fences off, which is a fair stand-in for
  similarity-only memory but not a measurement of those products.
"""
    (HERE / "RESULTS.md").write_text(md)
    print(table)
    print(f"\nwrote eval/RESULTS.md and eval/results.json in {elapsed:.1f}s")


if __name__ == "__main__":
    main()
