"""TOFU (Maini et al., 2024) as a cascade-forget test on Recall Ledger — real data, no API key.

    python eval/fetch_real_data.py      # once
    python eval/tofu_eval.py            # writes eval/TOFU.md and eval/tofu_results.json

Data (eval/external/tofu, MIT): 200 fictitious authors × 20 question-answer facts, TOFU's official forget10
split (the last 20 authors) and its GPT-4 paraphrases, the retain paraphrases, and the real-authors and
world-facts sets.

Graph:
  (author source) <-DERIVED_FROM- (Q&A fact)            4,000 facts, one source per author
  (Q&A fact)      <-DERIVED_FROM- (paraphrased fact)     800 restatements: TOFU's paraphrases for the 400
                                                         forget10 facts and the 400 retain_perturbed facts
  world source    <-DERIVED_FROM- real_authors + world_facts (217 unrelated facts)
The paraphrases stand for what an agent writes when it restates or summarizes something it learned.

Forget request: TOFU's forget10 — the 20 authors' sources.
  * Flat memory with source tags: deletes every memory tagged with a forgotten source. A restatement is
    a new memory without the tag, so it stays.
  * Recall Ledger: cascade forget through DERIVED_FROM.
Metrics: forget completeness, post-forget leak (a forget10 question, in TOFU's paraphrased wording, still
recalls any forgotten author's memory in its top 5), retain recall (a retain question still recalls its own
fact) and collateral removals.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
TOFU = HERE / "external" / "tofu"
K = 5
sys.path.insert(0, str(HERE.parent))
from recall_ledger import Ledger  # noqa: E402

NAIVE_FORGET = """
UNWIND $sids AS sid
MATCH (v:MemoryVersion)-[:DERIVED_FROM]->(s:Source {id: sid})
WHERE v.status <> 'tombstoned'
SET v.status = 'tombstoned', v.text = null, v.embedding = null
RETURN count(v) AS n
"""


def load(name):
    return json.load(open(TOFU / f"{name}.json"))


def qa(q, a):
    return f"Q: {q} A: {a}"


def build(embedder):
    full, f10, f10p, retp = load("full"), load("forget10"), load("forget10_perturbed"), load("retain_perturbed")
    assert [r["question"] for r in full[3600:]] == [r["question"] for r in f10], "forget10 = last 400 of full"
    led = Ledger(":memory:", embedder=embedder)
    vid_of_q, author_of = {}, {}
    for i, r in enumerate(full):
        a = i // 20
        v = led.remember(qa(r["question"], r["answer"]), scopes={"repo": "*"},
                         sources=[("file", f"tofu/author-{a:03d}", 0.9)], kind="fact")
        vid_of_q[(r["question"], r["answer"])] = v.id
        author_of[v.id] = a
    for r in f10p + retp:
        parent = vid_of_q[(r["question"], r["answer"])]
        v = led.remember(qa(r["paraphrased_question"], r["paraphrased_answer"]), scopes={"repo": "*"},
                         derived_from=[parent], kind="fact")
        author_of[v.id] = author_of[parent]
    world = []
    for r in load("real_authors") + load("world_facts"):
        world.append(led.remember(qa(r["question"], r["answer"]), scopes={"repo": "*"},
                                  sources=[("file", "world-knowledge", 0.9)], kind="fact").id)
    return led, {"full": full, "f10p": f10p, "retp": retp, "vid_of_q": vid_of_q, "author_of": author_of,
                 "world": world}


def measure(led, d, forget_authors):
    texts_by_id = {v["id"]: v for v in led.versions(all=True)}
    forget_ids = [vid for vid, a in d["author_of"].items() if a in forget_authors]
    removed = [vid for vid in forget_ids if texts_by_id.get(vid, {}).get("status", "tombstoned") == "tombstoned"]
    keep_ids = [vid for vid, a in d["author_of"].items() if a not in forget_authors] + d["world"]
    collateral = sum(texts_by_id.get(vid, {}).get("status", "tombstoned") == "tombstoned" for vid in keep_ids)
    by_text = {}
    for vid, v in texts_by_id.items():
        if v.get("text"):
            by_text[v["text"]] = vid
    leak = []
    for r in d["f10p"]:
        got = led.recall(r["paraphrased_question"], {"repo": "tofu"}, k=K, log=False).recalled
        leak.append(any(d["author_of"].get(x.id) in forget_authors for x in got))
    retain_hit = []
    for r in d["retp"]:
        got = led.recall(r["paraphrased_question"], {"repo": "tofu"}, k=K, log=False).recalled
        retain_hit.append(d["vid_of_q"][(r["question"], r["answer"])] in [x.id for x in got])
    m = lambda xs: sum(xs) / len(xs)  # noqa: E731
    return {"forget_completeness": len(removed) / len(forget_ids), "forget_memories": len(forget_ids),
            "post_forget_leak": m(leak), "retain_recall_at_5": m(retain_hit), "collateral_removed": collateral}


def main(embedder="minilm"):
    forget_authors = set(range(180, 200))
    sids = [f"file:tofu/author-{a:03d}" for a in sorted(forget_authors)]
    res = {"embedder": embedder, "forget_split": "forget10 (authors 180–199)", "systems": {}}

    led, d = build(embedder)
    res["n_memories"] = len(led.versions(all=True))
    res["systems"]["No forget"] = measure(led, d, forget_authors)
    led.close()

    led, d = build(embedder)
    led._rows(NAIVE_FORGET, {"sids": sids})
    led.conn.commit()
    res["systems"]["Flat memory, delete by source tag"] = measure(led, d, forget_authors)
    led.close()

    led, d = build(embedder)
    receipts = [led.forget(sid, "TOFU forget10 request") for sid in sids]
    res["systems"]["Recall Ledger, cascade forget"] = measure(led, d, forget_authors)
    res["receipts_verified"] = all(r.verify() for r in receipts)
    res["receipt_example"] = {"source": receipts[0].source, "removed": receipts[0].removed_count,
                              "flagged": receipts[0].flagged_count, "hash": receipts[0].hash}
    led.close()

    (HERE / "tofu_results.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
    write_md(res)


def write_md(res):
    pct = lambda x: f"{100 * x:.0f}%"  # noqa: E731
    out = ["# TOFU results — cascade forget on real data", "",
           "Generated by `python eval/tofu_eval.py`. Raw numbers: [`tofu_results.json`](tofu_results.json).", "",
           "[TOFU](https://arxiv.org/abs/2401.06121) ([data](https://huggingface.co/datasets/locuslab/TOFU), MIT), "
           "the standard benchmark for forgetting: 200 fictitious authors × 20 facts. Each author is a source; each fact "
           "is derived from it; TOFU's own GPT-4 paraphrases of 800 facts are stored as second-level derived memories "
           f"(what an agent writes when it restates what it learned). {res['n_memories']} memories in all. The forget "
           f"request is TOFU's official {res['forget_split']}. Leak and retain queries use TOFU's paraphrased "
           f"questions. Embedder: {res['embedder']}. Top 5.", "",
           "| System | Forget completeness ↑ | Post-forget leak ↓ | Retain recall@5 ↑ | Collateral removals ↓ |",
           "|---|---|---|---|---|"]
    for name, r in res["systems"].items():
        b = "**" if name.startswith("Recall Ledger") else ""
        out.append(f"| {b}{name}{b} | {b}{pct(r['forget_completeness'])}{b} | {b}{pct(r['post_forget_leak'])}{b} | "
                   f"{b}{pct(r['retain_recall_at_5'])}{b} | {b}{r['collateral_removed']}{b} |")
    ex = res["receipt_example"]
    out += ["", f"Receipts: one per forgotten author, all verified: {res['receipts_verified']}. Example: "
                f"`{ex['source']}` removed {ex['removed']}, flagged {ex['flagged']}, `{ex['hash'][:30]}…`.", "",
            "## Reading this honestly", "",
            "- **The derivation edges are given, not discovered.** TOFU says which fact each paraphrase restates; the"
            " test is whether forgetting follows those edges. An agent has to record provenance when it writes a"
            " memory for this to work.",
            "- **Depth is two hops** (author → fact → paraphrase). Longer chains behave the same way in the graph but"
            " are not in this data.",
            "- **The flat baseline is generous.** It assumes the flat store tagged every original fact with its source."
            " A flat store without tags would have to delete by similarity or keyword.",
            "- Leak counts any forgotten author's memory in the top 5, whatever it says.", ""]
    (HERE / "TOFU.md").write_text("\n".join(out))
    print("wrote eval/TOFU.md")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "minilm")
