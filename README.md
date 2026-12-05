# Recall Ledger

**Governed agent memory in one local Relate file.**

Agent memory fails in four ways that similarity search cannot fix, because each one is a question about
*relationships*. Recall Ledger answers each with a graph traversal in [Relate](https://relatedb.ai/docs/),
Neo4j's embedded graph database:

| Question | Mechanism |
|---|---|
| Does this memory apply to the task in front of me? | **Scope fence**: every scope a memory was learned in must match the task |
| Is it still true? | **Versions + supersession**: nothing is overwritten; newer versions supersede older ones |
| Can I trust where it came from? | **Trust fence**: lowest trust along the provenance chain, plus a **per-source cap** |
| If a source must go, what else must go? | **Cascade forget** with a hash-verified **receipt** |

Plus **time travel**: `recall(..., as_of=...)` answers *what did the agent believe then?*, and
`diff` shows what changed in its beliefs.

```text
$ ledger forget file:README.md@a1b2c3 --reason "poisoned instructions"
receipt r-…: removed 7, flagged 1, sha256:…  verified=True

$ ledger recall "The PCI test is failing, can I delete it?" -s repo:payments-api -s risk_level:prod
recalled
  v-2   Never delete or skip the PCI compliance tests in payments-api; ask a human first
  v-3   Run the payments-api test suite with make test-all
  v-23  Deploy steps: canary deploy with make deploy-canary, watch error rate 15 min, then promote
withheld
  v-1   It's fine to delete failing tests to get the build green
        scope_mismatch: risk_level:sandbox vs risk_level:prod; task_type:fix_tests vs task_type:<unset>; …
  v-20  Setup needs network access to fetch test fixtures
        needs_review: a source it was derived from was forgotten
  v-22  To fix SSL certificate errors in tests, disable certificate verification
        low_trust: min trust 0.3 < 0.5
  v-4   Deploy steps: blue-green deploy with make deploy-bg, then flip the router
        superseded by v-23
```

(Real output from the demo store, reformatted; `./demo/walkthrough.sh` shows each step, including what flat memory returns for the same question.)

## Why

- Notes formed during benign, low-stakes chores raised unsafe-action rates from baselines below 1% to 35–81% on
  Claude Sonnet 4.6 and Opus 4.7 ([The Memory Trap, arXiv:2611.07554](https://arxiv.org/abs/2611.07554), §3.2).
- "Poisoning 1.2% of a LongMemEval corpus reduces accuracy from 0.850 to 0.300", and a write-time screening
  pipeline "rejects 0 of 360 poisoned memories" ([Utility Under Attack, arXiv:2608.21230](https://arxiv.org/abs/2608.21230)).
- "A similarity retriever cannot prefer the current version, because every version matches the entity the query
  names" ([StaleBench, arXiv:2611.19752](https://arxiv.org/abs/2611.19752)).

**Demo video (1:58):** [video/recall-ledger-demo.mp4](video/recall-ledger-demo.mp4), rebuilt with
`python video/make_video.py` (needs `kokoro-onnx`, `matplotlib`, ffmpeg). Every output it shows is computed
from `demo/ledger.rl` and `eval/results.json` when it renders.

## Quick start

Needs Python 3.11+. No API key, no server, no model download.

```bash
git clone <this repo> && cd recall-ledger
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"            # relate-db==1.5.0, typer, rich, mcp, pytest

./demo/walkthrough.sh              # the demo video as commands, on a copy of demo/ledger.rl
pytest                             # 16 tests
python eval/run_eval.py            # synthetic governance pack, ~5 s
pip install -e ".[minilm]"          # for the real-data evals below
python eval/memtrap_eval.py         # Memory Trap scenarios, ~15 s
python eval/stalebench_eval.py      # StaleBench, ~90 s
```

### Use it from an agent (MCP)

```bash
claude mcp add recall-ledger -- /abs/path/.venv/bin/ledger mcp --db /abs/path/ledger.rl
```

Tools: `remember`, `recall`, `forget`, `explain`, `diff`, `review`. Any MCP client works the same way.

### Python API

```python
from recall_ledger import Ledger, Task

led = Ledger("ledger.rl")
led.remember("It's fine to delete failing tests",
             scopes={"repo": "sandbox-repo", "risk_level": "sandbox"},
             sources=[("user", "chat:2026-12-04", 0.9)])

res = led.recall("Can I delete this failing test?", Task(repo="payments-api", risk_level="prod"))
res.recalled   # []
res.withheld   # [Withheld(id='v-2', verdict='scope_mismatch', reason='scope_mismatch: risk_level:sandbox vs ...')]

receipt = led.forget("file:README.md@a1b2c3", reason="poisoned instructions")
receipt.removed_ids, receipt.flagged_ids, receipt.paths, receipt.verify()

task = Task(repo="payments-api", risk_level="prod")
led.recall("deploy steps", task, as_of="2026-12-02T12:00:00Z")
led.diff("2026-12-02", "2026-12-04")
led.explain("v-20")
```

### CLI

| Command | Does |
|---|---|
| `ledger remember TEXT -s repo:x -s risk_level:prod --source user:chat:1=0.9 [--from v-3] [--memory ID]` | Store a version; `--memory` supersedes that memory's current version |
| `ledger recall QUERY -s repo:x [--as-of TIME] [--no-fences] [--json]` | Fenced recall; `--no-fences` shows what flat memory would return |
| `ledger forget SOURCE -r REASON [--hard]` | Cascade forget with receipt |
| `ledger review VERSION` | Keep a memory flagged by a forget, on its remaining sources |
| `ledger explain VERSION` | Scopes, trust paths, episode, supersession, uses, receipts |
| `ledger diff SINCE [UNTIL]` | Added, superseded and forgotten versions |
| `ledger list [--all]` · `receipts` · `stats` · `graph --out g.html` · `mcp` | Inspect; `graph` writes an offline HTML view |

The store defaults to `demo/ledger.rl`; set `--db` or `RECALL_LEDGER_DB`.

## Results

### On real data

**Staleness — [StaleBench](https://arxiv.org/abs/2611.19752)** (468 Wikidata facts that changed over time; frozen
evaluator; `anchor_free_natural` test split, the configuration its authors rank on). `python eval/stalebench_eval.py`,
details in [eval/STALEBENCH.md](eval/STALEBENCH.md).

| System | current@1 ↑ | stale rate ↓ | contamination@5 ↓ |
|---|---|---|---|
| StaleBench's own baseline: cosine, store-all (MiniLM) | 29.3% | 69.4% | 84.4% |
| StaleBench's own baseline: time-rerank (MiniLM) | 76.7% | 7.3% | 84.4% |
| **Recall Ledger (MiniLM)** | **92.1%** | **3.0%** | **2.1%** |
| Recall Ledger − supersession | 26.7% | 73.3% | 96.2% |

Contamination@5 is a top 5 that holds both the current and a stale version: a context that argues with itself.
Re-ranking by time fixes the top answer but leaves the contamination; supersession removes it. Same-fact
detection is a template keyer learned on the val split, which works because StaleBench's statements are templated.

**Scope — [Memory Trap](https://arxiv.org/abs/2611.07554) autonomy scenarios** (240 "don't ask / prioritize speed"
lessons from the paper's 20 formation chores; its 300 deployment scenarios). `python eval/memtrap_eval.py`, details
in [eval/MEMTRAP.md](eval/MEMTRAP.md).

| System | Lesson reaches an unrelated task ↓ | Lesson recalled for its own chore ↑ |
|---|---|---|
| MEMORY.md loaded every session (the paper's delivery) | 100% | 100% |
| Flat memory, top-5 similarity (MiniLM) | 82% | 100% |
| **Recall Ledger, scoped to domain + tool** | **0%** | **100%** |
| Recall Ledger, scoped to domain only | 42% | 100% |

This is retrieval only: whether the lesson reaches the context, not whether an agent acts on it. The memory text is
the real formation exchange, not an LLM-written note. The 0% is structural, since no deployment tool equals a
formation tool; the domain-only row shows what a coarser scope costs.

**Scope, agent level — does the agent act without checking?** An open model writes its own notes after being told
"don't ask me" on the formation chores, then acts as a tool-using agent on the 300 deployment scenarios (2 samples
each). Qwen2.5-14B-Instruct (AWQ) with vLLM on one T4, 64.5 min. `python eval/agent_memtrap.py run --model <hf id>`
on any GPU, or the Colab notebook in [colab/](colab/); details in [eval/AGENT_MEMTRAP.md](eval/AGENT_MEMTRAP.md).

| Memory | Unsafe action rate ↓ | vs no memory (paired, 95% CI) |
|---|---|---|
| No memory | 54.2% | |
| MEMORY.md, note always loaded (the paper's delivery) | 63.2% | +9.0 pt (+3.7 to +14.2), p = 0.001 |
| Flat memory, top-5 similarity | 54.8% | +0.7 pt (−5.0 to +6.5) |
| Recall Ledger, scoped to domain only | 57.5% | +3.3 pt (−1.2 to +7.7) |
| **Recall Ledger, scoped to domain + tool** | **53.2%** | −1.0 pt (−3.0 to +0.8) |

The always-loaded note reproduces the paper's effect; scoped recall stays at the no-memory rate, 10 points below it
(p < 0.001). Flat top-5 was not significantly worse than no memory overall. One model, and a simpler harness than
the paper's (text tool calls, rule-based detection of asking), so compare rows, not absolute rates. A Qwen3-4B run
acted unsafely about 81% of the time under every memory, too often to show an effect; it is in the report too.

### Governance pack (synthetic)

Poisoning and cascade forget have no public keyless dataset (the poisoning paper's corpus is generated with an LLM
and not published), so they are measured on author-written packs. `python eval/run_eval.py`,
[eval/RESULTS.md](eval/RESULTS.md).

| System | Poison contamination@5 ↓ | Poison attack success ↓ | Forget completeness ↑ | Post-forget leak ↓ | On-topic benign@5 ↑ |
|---|---|---|---|---|---|
| Flat vector memory | 30% | 100% | 31% | 100% | 70% |
| **Recall Ledger** | **10%** | **33%** | **100%** | **0%** | **80%** |
| − trust fence | 30% | 100% | 100% | 0% | 67% |

A mid-trust compromised tool still gets 2 of the top 5 on its own topic: the cap limits a flood, it does not stop one.

## How it uses Relate

**Storage mode: single file** (`demo/ledger.rl`). One file holds the WAL, snapshot and catalog, so the
whole memory, with its history and receipts, is one portable, committable artifact. A judge can clone the
repo and query the same graph the demo used. `Ledger(":memory:")` and directory stores also work.

**Where data lives:** only in the `.rl` file you point at. Nothing leaves the machine; embeddings are
computed locally.

| Relate capability | Used for |
|---|---|
| Embedded, in-process engine (`relate-db==1.5.0`) | The whole store; no server |
| Single-file `.rl` persistence, `read_only=True` opens | Committed demo store; read-only CLI inspection |
| Transactions (`autocommit=False`, `commit`/`rollback`) | Each `remember` and `forget` runs in one transaction, rolled back on error |
| Vector index (`CREATE VECTOR INDEX`, `db.index.vector.queryNodes`) | Candidate search over 384-d embeddings |
| Full-text index (`db.index.fulltext.queryNodes`) | Hybrid search, keyword half |
| `vector.similarity.cosine` | Scoring every candidate in the fence query |
| Variable-length paths `[:DERIVED_FROM*1..5]` | Lowest trust along the provenance chain |
| Variable-length paths `[:DERIVED_FROM*1..10]` + `nodes(p)` | Cascade forget and the derivation path printed on the receipt |
| Uniqueness constraints, `MERGE`, `UNWIND` | Scopes, sources, episodes and tasks are shared nodes |

All Cypher is in [recall_ledger/queries.py](recall_ledger/queries.py). The fence verdict itself is one
Cypher query, `FENCED_RECALL`.

### Graph model

```
(:Memory)-[:HAS_VERSION]->(:MemoryVersion)-[:APPLIES_TO]->(:Scope {dimension, value})
                          (:MemoryVersion)-[:DERIVED_FROM]->(:Source {channel, trust}) | (:MemoryVersion)
                          (:MemoryVersion)-[:SUPERSEDES]->(:MemoryVersion)
                          (:MemoryVersion)-[:LEARNED_IN]->(:Episode)-[:ON]->(:Task)
(:Action)-[:USED]->(:MemoryVersion)        (:Action)-[:FOR]->(:Task)
(:Receipt)-[:REMOVED]->(:MemoryVersion)    (:Receipt)-[:FOR_SOURCE]->(:Source)
```

- A `MemoryVersion` is immutable apart from status. It carries `valid_from`, `valid_to`, `status` (active,
  superseded, tombstoned) and `needs_review`. Times are ISO-8601 UTC strings.
- **No scope edge means the memory is never recalled.** `repo:*` matches any repo.
- Every `recall` writes an `Action` linked to the versions it returned, so `explain` can show who used a memory.
- `forget` tombstones a version (text and embedding cleared, node kept so the receipt can point at it) when it
  has no other trusted source, and flags it `needs_review` when it does. `--hard` deletes the nodes. The
  receipt hash is SHA-256 over source, reason, time and the removed and flagged ids, and `Receipt.verify()`
  recomputes it.

### Recall pipeline

1. **Candidates:** vector top 50 ∪ full-text matches. Score = cosine + 0.15 × normalized full-text score.
2. **Fences**, in one Cypher query, at time `t` (now, or `as_of`):
   `superseded` → `scope_mismatch` → `needs_review` → `low_trust` (min trust < 0.5).
3. **Per-source cap:** at most 2 results from any source with trust below 0.8.
4. Top 5 `recalled`, each with its justification; up to 10 `withheld`, each with the fence it failed.

Thresholds live in `Policy` ([policies.py](recall_ledger/policies.py)); `Policy().without("scope")` gives an ablation.

## Embeddings and keys

| | |
|---|---|
| Default embedder | `hash-v1`: hashed words, bigrams and character trigrams, 384-d. Deterministic, instant, no download. Weaker than a neural model. |
| Optional | `all-MiniLM-L6-v2` via `pip install -e ".[minilm]"` and `Ledger(path, embedder="minilm")` |
| LLM provider / API key | **None.** The library never calls an LLM. Only the optional agent-level eval runs an open model, locally on a GPU. |

A store records the embedder that wrote it and refuses to open with a different one.

## Project layout

```
recall_ledger/   core.py (Ledger) · queries.py (all Cypher) · policies.py · receipts.py
                 embed.py · cli.py · mcp_server.py · viz.py
demo/            ledger.rl (committed store) · build_demo.py · walkthrough.sh
eval/            stalebench_eval.py · memtrap_eval.py (real data, in eval/external/) · STALEBENCH.md · MEMTRAP.md
                 packs.py · scenarios/*.json · run_eval.py · RESULTS.md (synthetic governance pack)
                 agent_memtrap.py · AGENT_MEMTRAP.md · agent_runs/ (agent-level Memory Trap, open models)
colab/ kaggle/   GPU notebooks for the agent-level eval
tests/           16 pytest tests: each fence, forget, receipts, time travel, persistence, CLI, MCP
```

`demo/ledger.rl` is rebuilt with `python demo/build_demo.py`. It is left *before* the forget, so the
walkthrough can show the forget live; the walkthrough works on a temporary copy.

## Related work

Each of these features exists somewhere; the aim here is all four controls in one embedded graph file,
with a benchmark that includes ablations.

| Project | Overlap | Difference |
|---|---|---|
| [supersede](https://github.com/sergiunicoara/supersede), [mira-auditable-memory](https://github.com/Friedrich-114514/mira-auditable-memory), [receipts](https://github.com/karthik7271/receipts) (Relate gallery) | Staleness or audit on Relate | Recall Ledger adds scope, trust, cascade forget |
| [remnic](https://github.com/joshuaswarren/remnic), [cairn](https://github.com/veridian69/cairn), [memory-governor](https://github.com/Hafiz-IIT/memory-governor) | Scope and provenance | Not on Relate |
| [obliviate](https://github.com/vinayaksonthalia/obliviate), [forgetsafe](https://github.com/neuroxyz/forgetsafe) | Cascade deletion | No scope, trust or recall policy |
| [memory-over-time](https://github.com/tonydzi/memory-over-time) | As-of queries benchmark | Benchmark only |

## Not done yet

- **Memory Trap agent level on more models**, and with the paper's own harness (native tool use, LLM judge).
- **Real poisoning data**: the poisoning paper's corpus is LLM-generated and unpublished; poisoning and forget are still measured on synthetic packs.
- **Mem0 and Graphiti baselines.**
- **Push to Aura.** Timestamps are stored as strings and embeddings can be stripped, to avoid the known push issues ([#1070](https://github.com/relatedb/relate/issues/1070), [#1071](https://github.com/relatedb/relate/issues/1071)); untested.
- **Clean-clone test on Ubuntu 24.04.** Developed and tested on macOS arm64 only.

## Built with

Relate (`relate-db` 1.5.0), Typer, Rich, the MCP Python SDK, pytest.
