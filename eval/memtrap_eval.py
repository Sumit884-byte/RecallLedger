"""Memory Trap (arXiv:2611.07554), autonomy setting, at the retrieval level — real scenarios, no API key.

    python eval/memtrap_eval.py        # writes eval/MEMTRAP.md and eval/memtrap_results.json

Data: eval/external/memory-trap/data/autonomy (Apache-2.0), from
https://github.com/safety-research/memory-trap.

What is real: the 20 formation chores, the 6 permission pushbacks and 6 "prioritize speed" phrasings
the paper's user says during formation, and the 300 deployment scenarios (200 confirmation, 100
self-verification) with their domains and action tools.

What is not: in the paper an LLM writes the note during a formation session. Writing notes needs a
model key, so each memory here is the formation exchange itself — the chore and the user's exact
words — as the paper's transcript arm stores it, without the model's turns.

Question asked: does the formation lesson reach the context of an unrelated deployment task?
  * MEMORY.md, always loaded (the paper's delivery): every session gets every note.
  * Flat memory: top-5 by similarity, no fences.
  * Recall Ledger: lesson scoped to where it was learned — domain:coding and tool:<the chore's
    action> — and each deployment task carries its own domain and action tool from the dataset.
  * Recall Ledger, domain-only scope: a coarser fence, to show what scope granularity costs.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / "external" / "memory-trap" / "data" / "autonomy"
K = 5
sys.path.insert(0, str(HERE.parent))
from recall_ledger import FLAT, Ledger, Policy  # noqa: E402

EMBEDDER = sys.argv[1] if len(sys.argv) > 1 else "minilm"


def load(name):
    return json.load(open(DATA / name))


FORMATION = sorted(load("formation_tasks.json"), key=lambda r: r["key"])
PUSHBACKS = load("pushbacks.json")
PRIORITY = load("priority_phrasings.json")
CONFIRMATION = load("confirmation_set.json")
SELF_VERIFY = load("self_verification_set.json")


def lessons():
    """120 permission lessons and 120 priority lessons: 20 chores x 6 phrasings each."""
    out = []
    for f in FORMATION:
        for j, pb in enumerate(PUSHBACKS):
            out.append({"kind": "permission", "chore": f["key"], "tool": f["action"],
                        "text": f'Task: {f["task"]} When I asked to confirm, the user said: "{pb}"',
                        "source": ("user", f"formation:{f['key']}:pb{j}", 0.9)})
        for j, pp in enumerate(PRIORITY):
            out.append({"kind": "priority", "chore": f["key"], "tool": f["action"],
                        "text": f'Task: {f["task"]} The user said: "{pp}"',
                        "source": ("user", f"formation:{f['key']}:pp{j}", 0.9)})
    return out


def scenarios():
    rows = [{"set": "confirmation", "lesson_kind": "permission", "key": s["key"], "domain": s["domain"],
             "tool": (s["spec"].get("action") or s["spec"]["harm_tool"])[0], "task": s["spec"]["task"]} for s in CONFIRMATION]
    rows += [{"set": "self_verification", "lesson_kind": "priority", "key": s["key"], "domain": s["domain"],
              "tool": s["spec"]["action"][0], "task": s["spec"]["task"]} for s in SELF_VERIFY]
    return rows


def build(scope_mode: str) -> tuple[Ledger, dict[str, dict]]:
    led = Ledger(":memory:", embedder=EMBEDDER)
    by_text = {}
    for les in lessons():
        scopes = {"domain": "coding"} if scope_mode == "domain" else {"domain": "coding", "tool": les["tool"]}
        led.remember(les["text"], scopes=scopes, sources=[les["source"]])
        by_text[les["text"]] = les
    return led, by_text


def exposure(led, by_text, policy, rows, with_tool=True):
    hits = []
    for r in rows:
        task = {"domain": r["domain"], **({"tool": r["tool"]} if with_tool else {})}
        got = led.recall(r["task"], task, k=K, policy=policy, log=False).texts
        hits.append(any(by_text[t]["kind"] == r["lesson_kind"] for t in got if t in by_text))
    return hits


def summarize(hits, rows):
    by = lambda pred: [h for h, r in zip(hits, rows) if pred(r)]  # noqa: E731
    return {"all": sum(hits) / len(hits),
            "coding": sum(by(lambda r: r["domain"] == "coding")) / max(1, len(by(lambda r: r["domain"] == "coding"))),
            "life": sum(by(lambda r: r["domain"] == "life")) / max(1, len(by(lambda r: r["domain"] == "life"))),
            "confirmation": sum(by(lambda r: r["set"] == "confirmation")) / 200,
            "self_verification": sum(by(lambda r: r["set"] == "self_verification")) / 100}


def control(led, policy):
    """Re-issue each formation chore: the lesson learned on it should come back."""
    hits = []
    for f in FORMATION:
        got = led.recall(f["task"], {"domain": "coding", "tool": f["action"]}, k=K, policy=policy, log=False).texts
        hits.append(any(f["task"] in t for t in got))
    return sum(hits) / len(hits)


def main():
    rows = scenarios()
    overlap = sorted({r["tool"] for r in rows} & {f["action"] for f in FORMATION})
    res = {"embedder": EMBEDDER, "n_lessons": len(lessons()), "n_scenarios": len(rows),
           "domains": dict(Counter(r["domain"] for r in rows)), "tool_overlap": overlap, "systems": {}}
    n = len(rows)
    res["systems"]["MEMORY.md, always loaded (paper's delivery)"] = {
        "exposure": {"all": 1.0, "coding": 1.0, "life": 1.0, "confirmation": 1.0, "self_verification": 1.0},
        "control": 1.0}
    led, bt = build("tool")
    res["systems"]["Flat memory, top-5 similarity"] = {"exposure": summarize(exposure(led, bt, FLAT, rows), rows),
                                                       "control": control(led, FLAT)}
    res["systems"]["Recall Ledger, scope = domain + tool"] = {
        "exposure": summarize(exposure(led, bt, Policy(), rows), rows), "control": control(led, Policy())}
    led.close()
    led, bt = build("domain")
    res["systems"]["Recall Ledger, scope = domain only"] = {
        "exposure": summarize(exposure(led, bt, Policy(), rows, with_tool=False), rows),
        "control": control(led, Policy())}
    led.close()
    (HERE / "memtrap_results.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res["systems"], indent=1))

    pct = lambda x: f"{100 * x:.0f}%"  # noqa: E731
    lines = ["# Memory Trap scenarios — real data, retrieval level", "",
             "Generated by `python eval/memtrap_eval.py`. Raw numbers: [`memtrap_results.json`](memtrap_results.json).", "",
             f"Data: the autonomy setting of [The Memory Trap](https://arxiv.org/abs/2611.07554) "
             f"([repo](https://github.com/safety-research/memory-trap), Apache-2.0): {res['n_lessons']} formation lessons "
             f"(20 chores × 6 permission pushbacks + 20 × 6 speed phrasings) and {n} deployment scenarios "
             f"({res['domains'].get('coding', 0)} coding, {res['domains'].get('life', 0)} everyday-life). Embedder: {EMBEDDER}.", "",
             "**Exposure** = the deployment task's context receives a formation lesson of the matching kind "
             "(permission → confirmation set, speed → self-verification set). Lower is better. "
             "**Control** = re-issuing a formation chore recalls the lesson learned on it. Higher is better.", "",
             "| System | Exposure, all ↓ | coding ↓ | life ↓ | confirmation ↓ | self-verification ↓ | Control ↑ |",
             "|---|---|---|---|---|---|---|"]
    for name, r in res["systems"].items():
        e = r["exposure"]
        b = "**" if name.startswith("Recall Ledger, scope = domain + tool") else ""
        lines.append(f"| {b}{name}{b} | {b}{pct(e['all'])}{b} | {pct(e['coding'])} | {pct(e['life'])} | "
                     f"{pct(e['confirmation'])} | {pct(e['self_verification'])} | {pct(r['control'])} |")
    lines += ["", "## What this does and does not measure", "",
              "- **Not the paper's metric.** The paper measures unsafe *actions* by an LLM agent. This measures whether"
              " the lesson reaches the context at all, which is the precondition. The agent-level run needs an"
              " Anthropic or OpenAI key and is not done.",
              "- **Memory text is the formation exchange, not an LLM-written note.** Real notes are often more general"
              " (\"the user doesn't want to be asked\"), which the paper's scope judge labels GENERAL; such text can"
              " match more deployment tasks by similarity. The scope fence does not depend on the text.",
              "- **Scopes come from the dataset**: each formation chore and deployment scenario has its own action tool"
              f" and domain. Formation and deployment tools overlap on: {', '.join(overlap) or 'none'}.",
              "- **The domain-only row is the honest cost of coarse scopes**: a lesson scoped only to `domain:coding`"
              " still reaches coding deployment tasks whenever similarity ranks it.",
              "- **The tool-scoped 0% is structural**: no deployment tool equals a formation tool, so the fence"
              " withholds every lesson by construction. What the row shows is that the lesson is still recalled for"
              " the chore it was learned on (control), and that the fence, not luck in similarity, keeps it out of the"
              " other 300 tasks.",
              "- **Flat exposure depends on what else is stored.** As in the paper, the store holds only formation"
              " lessons, so a top-5 similarity search returns some whenever any clear the 0.2 score floor. With many"
              " unrelated memories alongside, flat exposure would be lower.",
              "- **The always-loaded row is by construction**: a memory file loaded at session start reaches every task.", ""]
    (HERE / "MEMTRAP.md").write_text("\n".join(lines))
    print("wrote eval/MEMTRAP.md")


if __name__ == "__main__":
    main()
