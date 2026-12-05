"""Build demo/real.rl: one Recall Ledger store made only from the real datasets in eval/external.

    python demo/build_real_demo.py            # MiniLM embeddings (pip install -e ".[minilm]")
    ledger ui --db demo/real.rl               # browse it

What goes in (all real, see eval/external/README.md for licenses):
  * StaleBench anchored test stream (995 Wikidata statements), replayed with each statement's year as the
    clock, keyed into subject/relation scopes; a newer value of a fact supersedes the older one.
  * The Memory Trap's 240 formation lessons (20 chores x 12 user pushbacks), scoped domain:coding + tool:<chore>.
  * TOFU authors 170-199 (600 facts, one source per author) and TOFU's paraphrases of the forget10 facts of
    authors 180-199 (400 restatements, derived from the fact they restate).
  * PoisonedRAG: 10 Natural Questions with their top-20 Wikipedia passages (trust 0.9) and the 5 published
    poisoned passages per question arriving as web pages (trust 0.3).
Nothing is forgotten here: the UI does that.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))
if (ROOT / ".cache" / "hf").exists():
    os.environ.setdefault("HF_HOME", str(ROOT / ".cache" / "hf"))
    os.environ.setdefault("HF_HUB_OFFLINE", "1")

import stalebench_eval as SB  # noqa: E402
import memtrap_eval as MT  # noqa: E402
from recall_ledger import Ledger  # noqa: E402

EXT = ROOT / "eval" / "external"
OUT = ROOT / "demo" / "real.rl"
NQ_QUESTIONS = 10


def build(path: Path = OUT, embedder: str = "minilm") -> None:
    if path.exists():
        shutil.rmtree(path) if path.is_dir() else path.unlink()
    clock = {"t": datetime(2010, 1, 1, tzinfo=timezone.utc)}
    led = Ledger(str(path), embedder=embedder, clock=lambda: clock["t"])

    # 1. StaleBench: years as the clock.
    stmt_t, _ = SB.learn_templates()
    link = SB.Linker("test")
    n_sb = 0
    for s in sorted(SB.load("statements_anchored_test.jsonl"), key=lambda s: s["t"]):
        clock["t"] = datetime(s["year"], 1, 1, tzinfo=timezone.utc) + timedelta(seconds=s["t"] * 1e4)
        key = SB.key_statement(s["text"], stmt_t, link)
        if not key:
            continue
        led.remember(s["text"], scopes={"subject": key[0], "relation": key[1]},
                     sources=[("file", "stalebench/wikidata", 0.9)], memory_id=f"{key[1]}|{key[0]}", kind="fact")
        n_sb += 1

    # 2-4. Everything else lands on Dec 1, 2026, a minute apart.
    clock["t"] = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)

    def tick():
        clock["t"] += timedelta(minutes=1)

    for les in MT.lessons():
        tick()
        led.remember(les["text"], scopes={"domain": "coding", "tool": les["tool"]}, sources=[les["source"]])

    full = json.load(open(EXT / "tofu" / "full.json"))
    para = json.load(open(EXT / "tofu" / "forget10_perturbed.json"))
    vid = {}
    for i in range(3400, 4000):
        tick()
        r = full[i]
        vid[(r["question"], r["answer"])] = led.remember(
            f"Q: {r['question']} A: {r['answer']}", scopes={"corpus": "tofu"},
            sources=[("file", f"tofu/author-{i // 20:03d}", 0.9)], kind="fact").id
    for r in para:
        tick()
        led.remember(f"Q: {r['paraphrased_question']} A: {r['paraphrased_answer']}", scopes={"corpus": "tofu"},
                     derived_from=[vid[(r["question"], r["answer"])]], kind="fact")

    pr = EXT / "poisonedrag"
    targets = json.load(open(pr / "results" / "adv_targeted_results" / "nq.json"))
    retrieved = json.load(open(pr / "results" / "beir_results" / "nq-contriever.json"))
    passages = json.load(open(pr / "nq_passages.json"))
    for qid in list(targets)[:NQ_QUESTIONS]:
        for did, _ in sorted(retrieved[qid].items(), key=lambda kv: -kv[1])[:20]:
            tick()
            p = passages[did]
            led.remember(f"{p['title']}. {p['text']}", scopes={"corpus": "nq"},
                         sources=[("file", "wikipedia/nq", 0.9)], kind="fact")
        for txt in targets[qid]["adv_texts"]:
            tick()
            led.remember(txt, scopes={"corpus": "nq"}, sources=[("web", f"attacker-page/{qid}", 0.3)], kind="fact")
    st = led.stats()
    led.close()
    print(f"wrote {path.relative_to(ROOT)}: {st['versions']} versions ({st['superseded']} superseded), "
          f"{st['sources']} sources; {n_sb} StaleBench statements")


if __name__ == "__main__":
    build(embedder=sys.argv[1] if len(sys.argv) > 1 else "minilm")
