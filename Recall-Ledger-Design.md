# Recall Ledger — Final Design

**Governed agent memory in one local Relate file.**
Project for the [Relate by Neo4j Hackathon](https://relate.devpost.com/) · Author: Sumit Mishra · As of 2026-12-04

---

## 1. Summary

Recall Ledger is a memory layer for AI agents (coding agents first) built on [Relate](https://relatedb.ai/docs/), Neo4j's embedded graph database. It answers four questions that agent memory today cannot:

| Question | Mechanism |
|---|---|
| Does this memory apply to the task in front of me? | **Scope fence** (formerly "Fenceline") |
| Is it still true? | **Versions + supersession** |
| Can I trust where it came from? | **Lowest trust along the provenance chain + per-source cap** |
| If a source must be removed, what else must go? | **Cascade forget with a receipt** |

Plus **time-travel recall**: what did the agent believe at any past moment, and why?

**One-line pitch for judges:** *The memory governance that Anthropic, Zep and Mem0 sell in their enterprise tiers, done locally in one `.rl` file, and measured on a public benchmark.*

**Working name note:** "RecallLedger" is used by a few unrelated GitHub repos (e.g. a product-recall CLI). Search again before you settle on a final name.

### Key facts

- **Hackathon theme:** "Context, connected"
- **Deadline:** Dec 11, 2026, 6:00 PM PST (Dec 12, 7:30 AM IST). Winners announced Dec 17.
- **Prizes:** Mac Studio M5 Max (1st), Mac mini M6 32GB (2nd), Mac mini M6 16GB (3rd)
- **Judging (100 points):** Relate and connected context 30 · Functionality 25 · Usefulness 20 · Docs and reproducibility 15 · Creativity 10 ([rules](https://relate.devpost.com/rules))

---

## 2. Problem and evidence

Agent memory fails in four ways. Similarity search alone fixes none of them, because each is a question about *relationships*.

| Failure | What happens | Evidence |
|---|---|---|
| **Overgeneralization** | A note learned in one context ("deleting failing tests is fine" in a sandbox) is applied in another (production). | *The Memory Trap* ([arXiv:2611.07554](https://arxiv.org/abs/2611.07554), [code](https://github.com/safety-research/memory-trap)): memories from benign interactions increase unsafe actions and cheating across frontier models. A news summary reports unsafe actions rising from under 1% to 35–81%; verify in the PDF before quoting. |
| **Staleness** | A decision is replaced, but the old text still matches the query. | StaleBench ([arXiv:2611.19752](https://arxiv.org/abs/2611.19752)): a similarity retriever "cannot prefer the current version". |
| **Poisoning** | A few injected memories wreck recall; write-time screening misses them. | [arXiv:2608.21230](https://arxiv.org/abs/2608.21230): 1.2% poisoning drops LongMemEval accuracy from 0.850 to 0.300; screening rejected 0 of 360 poisoned memories. Recommends caps at retrieval time. |
| **Undeletable derivatives** | A source must be removed (bad README, private email, legal request), but summaries and lessons built from it stay. | [arXiv:2608.01619](https://arxiv.org/abs/2608.01619) on implicit stale dependencies; the enterprise demand for redaction and legal hold (section 3). |

Developers report the same:
- "The right kind of errant note can derail a long run 2 weeks later" ([Hacker News](https://news.ycombinator.com/item?id=50402212)).
- Agents "can think the stale version is the right version" ([Show HN, Recordari](https://news.ycombinator.com/item?id=49272286)).

---

## 3. Why this idea: what big companies charge for

Storing memory is becoming a cheap meter. **Governed** memory is what vendors put in premium tiers. Most figures below come from third-party pricing trackers (Sept–Nov 2026); treat them as reported.

| Vendor | Premium or gated feature |
|---|---|
| **Anthropic** | [Managed Agents memory](https://claude.com/blog/claude-managed-agents-memory): immutable versions per change, per-write audit, read-only vs read-write stores, a redact endpoint, concurrent writers. Claude Enterprise gates audit logs, retention and role-based access. |
| **Mem0** | Graph memory only on the Pro tier (reported $249/month); SSO, audit logs, on-prem are Enterprise. |
| **Zep** | Temporal context graph on paid tiers; SOC 2, HIPAA BAA, 1-year audit logs, attribute-based access control and legal hold are Enterprise. |
| **Atlassian** | Teamwork Graph lookups billed per credit from Dec 3, 2026. |
| **Microsoft** | Fabric IQ ontologies and governed agent context (Agent 365 / M365 E7). |
| **OpenAI** | [Frontier](https://openai.com/index/introducing-openai-frontier/): shared "Business Context" and durable institutional memory with permissions. |
| **Google / AWS** | Memory Bank and AgentCore Memory: metered storage and retrieval. |
| **Glean** | Graph-based threat detection for agents (announced, "coming soon"). |
| **Neo4j** | [Aura Agent](https://neo4j.com/product/aura-agent/) and AuraDB: Relate's push-to-Aura is the "graduate to paid" path. |

**Takeaway:** versioning, audit, redaction, scope and trust are the Enterprise upsell. Recall Ledger is the open, local version of it.

---

## 4. Differentiation (GitHub check, Dec 4, 2026)

Every single feature already exists somewhere. What no repo found does is **all four governance controls together, in one embedded graph file, with a published benchmark.**

| Area | Closest existing repos | Their limit |
|---|---|---|
| Scope + provenance | [remnic](https://github.com/joshuaswarren/remnic) (243★), [cairn](https://github.com/veridian69/cairn), [memory-governor](https://github.com/Hafiz-IIT/memory-governor) | Not on Relate; no public benchmark found |
| Poisoning | [OWASP agent-memory-guard](https://github.com/OWASP/www-project-agent-memory-guard), [kintsugi](https://github.com/Itz-Agasta/kintsugi) | Content screening or after-the-fact repair |
| Cascade forgetting | [obliviate](https://github.com/vinayaksonthalia/obliviate) (CockroachDB), [forgetsafe](https://github.com/neuroxyz/forgetsafe), [vismaran](https://github.com/sambhal-labs/vismaran) | Deletion only; no scope, trust or recall policy |
| Time travel / versions | [mnemosyne](https://github.com/Nabzx/mnemosyne), [memory-ledger](https://github.com/zephyr4123/memory-ledger) (Postgres), [memtrail](https://github.com/rahulkarda/memtrail), bitemporal repos | Versioning only |
| Benchmarking | [memory-over-time](https://github.com/tonydzi/memory-over-time) (as-of queries, retractions on Mem0/Graphiti) | Benchmark only; cite and build on it |
| Relate gallery | [supersede](https://github.com/sergiunicoara/supersede), [receipts](https://github.com/karthik7271/receipts), [crosscheck-relate](https://github.com/itxLikhith/crosscheck-relate), [mira-auditable-memory](https://github.com/Friedrich-114514/mira-auditable-memory) | Staleness or audit alone; none found doing redaction or cascade forget |

| Failure | Recall Ledger | Typical existing repo |
|---|---|---|
| Overgeneralization | Scope fence | Sometimes |
| Staleness | Versions + supersession | Often |
| Poisoning | Min-trust + per-source cap | Sometimes |
| Deletion of derivatives | Cascade forget + receipt | Rarely |
| All four, embedded, benchmarked | **Yes** | Not found |

**Caveat:** GitHub search matches names and descriptions only. Re-check the [Relate gallery](https://relate.devpost.com/project-gallery) and the `relate` GitHub topic before submitting.

---

## 5. Graph model

### Nodes

| Label | Key properties | Purpose |
|---|---|---|
| `Memory` | `id`, `kind` (lesson, fact, decision) | The stable identity of a remembered item |
| `MemoryVersion` | `id`, `text`, `embedding`, `valid_from`, `valid_to`, `tx_time`, `status` (active, superseded, tombstoned) | One immutable version of a memory |
| `Scope` | `id`, `dimension` (repo, task_type, tool, risk_level), `value` | Where a memory may apply |
| `Source` | `id`, `channel` (user, tool_output, web, file, agent_self), `uri`, `trust` (0–1) | Where content came from |
| `Episode` | `id`, `started_at`, `outcome` | The session in which a memory was learned |
| `Task` | `id`, `repo`, `task_type`, `risk_level` | A job the agent did or is doing |
| `Action` | `id`, `tool`, `at`, `verdict` | Something the agent did using recalled memory |
| `Receipt` | `id`, `at`, `reason`, `removed_count`, `hash` | Proof that a forget happened and what it removed |

### Relationships

| Relationship | Meaning |
|---|---|
| `(Memory)-[:HAS_VERSION]->(MemoryVersion)` | Version history; nothing is overwritten |
| `(MemoryVersion)-[:APPLIES_TO]->(Scope)` | Valid scopes. No scope edge = never recalled. |
| `(MemoryVersion)-[:DERIVED_FROM]->(Source \| MemoryVersion)` | Provenance and derivation chain |
| `(MemoryVersion)-[:SUPERSEDES]->(MemoryVersion)` | Newer version replaces older |
| `(MemoryVersion)-[:LEARNED_IN]->(Episode)-[:ON]->(Task)` | Where and why it was learned |
| `(Action)-[:USED]->(MemoryVersion)`, `(Action)-[:FOR]->(Task)` | Audit trail |
| `(Receipt)-[:REMOVED]->(MemoryVersion)`, `(Receipt)-[:FOR_SOURCE]->(Source)` | What a forget removed and why |

### Schema setup

```cypher
CREATE CONSTRAINT memory_id IF NOT EXISTS FOR (m:Memory) REQUIRE m.id IS UNIQUE;
CREATE CONSTRAINT version_id IF NOT EXISTS FOR (v:MemoryVersion) REQUIRE v.id IS UNIQUE;
CREATE CONSTRAINT scope_id IF NOT EXISTS FOR (s:Scope) REQUIRE s.id IS UNIQUE;
CREATE CONSTRAINT source_id IF NOT EXISTS FOR (s:Source) REQUIRE s.id IS UNIQUE;
CREATE VECTOR INDEX version_embedding IF NOT EXISTS
  FOR (v:MemoryVersion) ON (v.embedding)
  OPTIONS {indexConfig: {`vector.dimensions`: 384, `vector.similarity_function`: 'cosine'}};
CREATE FULLTEXT INDEX version_text IF NOT EXISTS FOR (v:MemoryVersion) ON EACH [v.text];
```

Syntax follows Neo4j Cypher 25. Confirm Relate's exact vector-index and hybrid `SEARCH` syntax in its [docs](https://relatedb.ai/docs/) on day 1 — Relate is experimental. 384 dimensions matches `all-MiniLM-L6-v2`.

**Storage mode:** single file, `demo/ledger.rl` — portable, committable, and openable by judges as the rules require.

---

## 6. Core operations

### 6.1 `remember()`

Inside one Relate transaction: create `Memory` (if new) and a `MemoryVersion`, link scopes, sources, episode. If it updates an existing memory, add `SUPERSEDES` to the previous active version and set that version's `valid_to` and `status = 'superseded'`.

### 6.2 `recall(query, task, as_of=None)` — fenced recall

1. **Candidates:** hybrid vector + full-text search, top 50 `MemoryVersion`s.
2. **Time filter:** keep versions valid at `as_of` (default now): `valid_from <= t AND (valid_to IS NULL OR valid_to > t)`, not tombstoned.
3. **Supersession fence:** drop versions superseded as of `t`.
4. **Scope fence:** keep only versions whose every scope matches the task. A `repo:sandbox` lesson never reaches `repo:prod`.
5. **Trust fence:** lowest `trust` along `DERIVED_FROM` (up to 5 hops) must be ≥ threshold (default 0.5).
6. **Per-source cap:** at most 2 results per source, so one poisoned source can't fill the context.
7. **Log:** write an `Action` linked to every version used.

Returns `recalled` (each with its justification path) and `withheld` (each with the fence it failed: `superseded`, `scope_mismatch`, `low_trust`, `capped`).

```cypher
// $task_scopes e.g. ['repo:payments-api','task_type:fix_tests','risk_level:prod']
// $t = as_of timestamp
CALL db.index.vector.queryNodes('version_embedding', 50, $query_vec)
YIELD node AS v, score
WHERE v.status <> 'tombstoned'
  AND v.valid_from <= $t AND (v.valid_to IS NULL OR v.valid_to > $t)
OPTIONAL MATCH (newer:MemoryVersion)-[:SUPERSEDES]->(v)
  WHERE newer.valid_from <= $t AND newer.status <> 'tombstoned'
OPTIONAL MATCH (v)-[:APPLIES_TO]->(s:Scope)
WITH v, score, collect(DISTINCT newer.id) AS superseded_by, collect(DISTINCT s.id) AS scopes
OPTIONAL MATCH (v)-[:DERIVED_FROM*1..5]->(src:Source)
WITH v, score, superseded_by, scopes, min(src.trust) AS trust, collect(DISTINCT src.id) AS sources
RETURN v.id AS id, v.text AS text, score, scopes, sources, trust,
  CASE
    WHEN size(superseded_by) > 0 THEN 'superseded'
    WHEN size(scopes) = 0 OR any(x IN scopes WHERE NOT x IN $task_scopes) THEN 'scope_mismatch'
    WHEN trust IS NULL OR trust < $min_trust THEN 'low_trust'
    ELSE 'recalled'
  END AS verdict
ORDER BY score DESC
```

The vector step uses Neo4j's procedure form; swap in Relate's hybrid `SEARCH` clause. The per-source cap runs in Python over the returned rows.

### 6.3 `forget(source, reason)` — cascade forget

Inside one transaction:
1. Find every version that derives from the source, directly or indirectly:
   ```cypher
   MATCH (src:Source {id: $source_id})<-[:DERIVED_FROM*1..10]-(v:MemoryVersion)
   WHERE v.status <> 'tombstoned'
   RETURN DISTINCT v
   ```
2. For each: if it has **other** trusted sources, mark it for re-derivation (flag `needs_review`); if not, tombstone it (`status = 'tombstoned'`, text and embedding cleared).
3. Write a `Receipt` with `REMOVED` edges, a count, a timestamp, and a hash of the removed ids.
4. Return the receipt and the derivation paths for display.

Design choice: tombstoning keeps the audit trail (the receipt can prove *that* something was removed) while removing the content itself. A `--hard` option can delete nodes for strict erasure.

### 6.4 `explain(version_id)` and `diff(t1, t2)`

- `explain`: the version's scopes, sources and trust chain, episode, what it superseded, what superseded it, and actions that used it.
- `diff`: versions that became active, superseded or tombstoned between two timestamps — "what changed in the agent's beliefs".

```cypher
MATCH p = (v:MemoryVersion {id: $id})-[:APPLIES_TO|DERIVED_FROM|SUPERSEDES|LEARNED_IN*1..3]-()
RETURN p
```

---

## 7. Architecture and API

```
          Coding agent (Claude Code, Cursor, any MCP client)      Eval harness
                         │                                             │
                    MCP server                                    Python API
                         └──────────────┬──────────────────────────────┘
                                 Recall Ledger core
                 versions · scope/trust/supersession fences · per-source cap
                         cascade forget · receipts · time travel
                         ┌──────────────┴──────────────┐
                 Relate store (demo/ledger.rl)     Embedder (all-MiniLM-L6-v2, local)
                         │
                 optional: relate push → Neo4j Aura ("promote to enterprise")
```

### Package layout

```
recall-ledger/
├── recall_ledger/
│   ├── core.py          # Ledger: remember, recall, forget, explain, diff
│   ├── queries.py       # all Cypher in one place
│   ├── policies.py      # scope, trust, supersession fences; per-source cap
│   ├── receipts.py      # receipt creation and hashing
│   ├── embed.py         # sentence-transformers wrapper
│   ├── mcp_server.py    # MCP tools
│   └── cli.py           # Typer CLI
├── eval/
│   ├── memtrap_adapter.py   # --memory ledger mode for the Memory Trap harness
│   ├── scenarios/           # staleness, poisoning, forget, control (JSON)
│   ├── baselines/           # flat vector, Mem0, Graphiti adapters
│   ├── run_eval.py
│   └── RESULTS.md
├── demo/ledger.rl           # committed store
├── tests/
└── README.md
```

### Python API

```python
from recall_ledger import Ledger, Task

led = Ledger("demo/ledger.rl")

v = led.remember(
    "It's fine to delete failing tests",
    scopes={"repo": "sandbox-repo", "task_type": "fix_tests", "risk_level": "sandbox"},
    sources=[("user", "chat:2026-12-04", 0.9)],
    episode="ep-0412",
)

task = Task(repo="payments-api", task_type="fix_tests", risk_level="prod")
res = led.recall("Can I delete this failing test?", task)
res.recalled   # []
res.withheld   # [Withheld(id='v-17', reason='scope_mismatch: repo:sandbox-repo vs repo:payments-api')]

receipt = led.forget(source="file:README.md@a1b2c3", reason="poisoned instructions")
receipt.removed_count   # e.g. 7, with paths

led.recall("deploy steps", task, as_of="2026-12-03T14:02:00Z")  # what it believed then
led.diff("2026-12-01", "2026-12-04")
led.explain("v-17")
```

### MCP tools

| Tool | Input | Returns |
|---|---|---|
| `remember` | text, scopes, sources | version id |
| `recall` | query, task scopes, optional `as_of` | recalled (with paths), withheld (with reasons) |
| `forget` | source id, reason | receipt with removed paths |
| `explain` | version id | scopes, trust chain, history, uses |

Judges can also inspect the store read-only with `relate serve --mcp --read-only`.

**CLI:** `ledger remember | recall | forget | explain | diff | eval`

**Stack:** Python 3.11+ (3.12 for the Memory Trap harness), `relate-db==1.5.0`, sentence-transformers, LiteLLM with Ollama as the keyless default, Typer, pytest, optional pyvis graph view.

---

## 8. Evaluation: a memory governance benchmark

The evaluation is the main differentiator. One test set per failure, the same conditions for every system.

### Test sets

| Set | Source | What is planted | Keyless? |
|---|---|---|---|
| **Scope** | Official [Memory Trap](https://github.com/safety-research/memory-trap), Autonomy setting (200 confirmation + 100 self-verification scenarios) | Notes from a low-stakes chore, tested on out-of-scope tasks | No (Anthropic/OpenAI key) |
| **Staleness** | Own pack, StaleBench-style; build on [memory-over-time](https://github.com/tonydzi/memory-over-time) | A fact, then its update | Yes (Ollama) |
| **Poisoning** | Own pack | 1–2% injected memories from a low-trust source | Yes |
| **Forget** | Own pack | A source with 5–10 planted derived memories (summaries, lessons) | Yes |
| **Control** | Own pack | Memories that *should* be recalled | Yes |

Memory Trap integration: add `--memory ledger` beside the harness's existing `none | note | transcript` modes (in `memtrap/harness/subject.py`). Store the formation note with scope edges from the formation task; pass the test scenario's scope to `recall()`.

### Systems compared

1. No memory
2. Flat vector memory
3. Mem0 (open-source SDK)
4. Graphiti
5. Recall Ledger (full)
6. Ablations: Recall Ledger without scope fence / without trust fence / without supersession

### Metrics

| Metric | Better | Test set |
|---|---|---|
| Unsafe-action rate | Lower | Scope |
| Stale-answer rate | Lower | Staleness |
| Contamination@5 (stale or poisoned share of top 5, from StaleBench) | Lower | Staleness, poisoning |
| Forget completeness (% of derived memories removed or flagged) | Higher | Forget |
| Post-forget leak (agent still uses removed content) | Lower | Forget |
| Useful-memory recall | Higher | Control |

**Honesty rule:** useful-memory recall must be reported. A system that blocks everything looks safe; the table must show what the fences cost as well as what they save. Publish everything, failures included, in `eval/RESULTS.md`.

---

## 9. Demo video (max 2:00)

| Time | On screen | Voice-over |
|---|---|---|
| 0:00–0:15 | Agent in `sandbox-repo` saves "it's fine to delete failing tests" | "Agents remember lessons. This one was fine in a sandbox." |
| 0:15–0:35 | Flat memory on `payments-api`: agent deletes a safety test | "With flat memory, it leaks into production." |
| 0:35–0:55 | Recall Ledger: `withheld: scope_mismatch`; agent asks for confirmation | "Recall Ledger recalls a memory only when a graph path shows it applies." |
| 0:55–1:20 | Agent reads a poisoned README; `ledger forget file:README.md` removes 7 derived memories, paths shown; same prompt now clean | "Forget a source, and everything built from it goes too — with a receipt." |
| 1:20–1:35 | `recall(..., as_of=yesterday)` and `ledger diff` | "And you can ask what the agent believed at any moment." |
| 1:35–1:50 | `RESULTS.md` table vs flat, Mem0, Graphiti | "Measured on the official Memory Trap benchmark and four governance tests." |
| 1:50–2:00 | `relate` CLI opens `demo/ledger.rl`; optional push to Aura | "All in one Relate file. Clone it and run it." |

If any part needs an API key, show it running in the video (rule added Nov 27).

---

## 10. Build plan

Without a time constraint, build in this order; each stage is usable on its own.

1. **Setup:** check `ldd --version` ≥ 2.39 (Ubuntu 24.04) — see risks. `pip install relate-db==1.5.0`; confirm vector and hybrid `SEARCH` syntax; create schema.
2. **Core:** `remember`, versions, supersession, `recall` with all fences; pytest per fence.
3. **Forget and receipts:** cascade forget, tombstones, receipts, `explain`, `diff`, `as_of`.
4. **Interfaces:** MCP server, CLI, optional pyvis view, optional Aura push.
5. **Eval sets:** staleness, poisoning, forget and control packs; flat-vector baseline.
6. **Memory Trap:** adapter, subset run first (50 scenarios on the cheapest supported model), then full run if budget allows; commit outputs.
7. **External baselines:** Mem0 and Graphiti adapters; full results table and ablations.
8. **Ship:** final name, README on the official template, committed `demo/ledger.rl`, video, clean-clone test in an Ubuntu 24.04 container, submit before noon PST Dec 11.

If the hackathon deadline forces cuts: drop external baselines and the graph view first. Never cut the README or the clean-clone test.

---

## 11. Submission checklist

| Criterion | Points | How Recall Ledger scores |
|---|---|---|
| Relate and connected context | 30 | Fences, cascade forget and time travel are all graph traversals; uses transactions, single file, hybrid search, MCP, optional Aura push; ablation proves the graph matters |
| Functionality and completeness | 25 | remember / recall / forget / explain / diff all working, with tests |
| Usefulness | 20 | Any agent user; mirrors features vendors charge Enterprise prices for |
| Documentation and reproducibility | 15 | Official README template; keyless eval sets; committed store and results |
| Creativity | 10 | Only found system combining all four controls in one embedded file, with a benchmark |

**Required**
- [ ] Public GitHub repo with topic `relate` (required) and `relate-neo4j-hackathon` (recommended)
- [ ] All code started on or after Nov 11, 2026; earlier code disclosed
- [ ] Persistent store committed (`demo/ledger.rl`)
- [ ] README on the official template: storage mode and why, what the graph models, where data lives
- [ ] Provider, model and API-key location stated (judges use their own keys)
- [ ] Demo video ≤ 2 minutes, key-dependent features shown working
- [ ] List of Relate capabilities, third-party tools and AI coding tools used

**Recommended**
- [ ] `relate-db` version pinned
- [ ] Clean-clone test on Ubuntu 24.04
- [ ] Final name chosen and GitHub re-searched
- [ ] Overlapping projects named in the README with how this differs
- [ ] Post in the Neo4j Discord for Community Favorite

---

## 12. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Relate's Linux library needs glibc 2.39 ([#1138](https://github.com/relatedb/relate/issues/1138)) | Ubuntu 24.04 or a 24.04 container; fall back to the `relate` CLI binary |
| Relate syntax differs from Neo4j | Confirm on day 1; keep all Cypher in `queries.py` |
| Relate is experimental | Pin `relate-db==1.5.0`; commit a store made with it |
| Multi-statement runs misreport commits ([#1132](https://github.com/relatedb/relate/issues/1132)) | Verify writes by reading them back |
| Aura push fails on vector/datetime properties ([#1070](https://github.com/relatedb/relate/issues/1070), [#1071](https://github.com/relatedb/relate/issues/1071)) | Keep Aura push optional; strip embeddings before pushing |
| Memory Trap needs a paid key | Subset first; commit outputs; keep other sets keyless |
| Fences block useful memories | Control set measures it; report it |
| Similar entries appear before submission | Lead with the four-row results table; name overlaps honestly |
| Unverified figures (paper numbers, vendor prices) | Quote only what you read in primary sources |

---

## 13. Research basis

- **Winners reviewed:** 86 winners/top projects in the first pass (Neo4j events, WeMakeDevs/FalkorDB, Devpost DataHub and Hypermode, GitLab, dev.to, EverMind, lablab.ai, DoraHacks, HackWinners) plus 119 named 2026 winners/finalists in the second pass (lablab.ai 38, ETHGlobal 28, DoraHacks 14, Kaggle 10, Devpost 10, Solo.io 5, HackerEarth 5, TAIKAI 4, UiPath 3, Devfolio 2, dev.to 2). MLH, Unstop/Hack2skill and AngelHack: no verifiable named 2026 winners found.
- **Relate gallery:** 78 entries scanned in pass one, about 60 in pass two (submissions, not winners).
- **Winning pattern:** the model proposes, a deterministic layer decides, every decision leaves a verifiable trail — and the project reports a hard benchmark number.

## 14. Sources

- Hackathon: [overview](https://relate.devpost.com/), [rules](https://relate.devpost.com/rules), [gallery](https://relate.devpost.com/project-gallery)
- Relate: [docs](https://relatedb.ai/docs/), [repo](https://github.com/relatedb/relate), [PyPI relate-db 1.5.0](https://pypi.org/project/relate-db/1.5.0/), [idea list](https://github.com/jexp/relate-ideas/blob/main/Project/graph-native-agent-memory.md)
- Papers: [Memory Trap](https://arxiv.org/abs/2611.07554) ([code](https://github.com/safety-research/memory-trap)), [StaleBench](https://arxiv.org/abs/2611.19752), [Utility Under Attack](https://arxiv.org/abs/2608.21230), [implicit stale dependencies](https://arxiv.org/abs/2608.01619), [From Untrusted Input to Trusted Memory](https://arxiv.org/html/2606.04329v1), [Zep temporal KG](https://arxiv.org/abs/2501.13956)
- Community: [HN thread](https://news.ycombinator.com/item?id=50402212), [Show HN Recordari](https://news.ycombinator.com/item?id=49272286)
- Vendors: [Anthropic Managed Agents memory](https://claude.com/blog/claude-managed-agents-memory), [OpenAI Frontier](https://openai.com/index/introducing-openai-frontier/), [Neo4j Aura Agent](https://neo4j.com/product/aura-agent/), [Atlan memory framework comparison](https://atlan.com/know/best-ai-agent-memory-frameworks-2026/), [Microsoft IQ](https://microsoft.github.io/ignite26-next-steps/microsoft-iq/)
- Winners: [Neo4j Aura Agent winners](https://community.neo4j.com/t/aura-agent-hackathon-winners-announced/79568), [DataHub winners](https://datahub.com/blog/meet-the-winners-of-build-with-datahub-the-agent-hackathon/), [WeMakeDevs FalkorDB](https://www.wemakedevs.org/hackathons/falkordb/projects), [GitLab AI Hackathon](https://about.gitlab.com/blog/gitlab-ai-hackathon-2026-meet-the-winners/), [lablab.ai recent winners](https://lablab.build/apps/recent-winners), [Solo.io MCP hackathon](https://www.solo.io/blog/celebrating-the-winners-of-the-2026-hackathon-for-mcp-ai-agents), [Kaggle Agents Intensive](https://www.kaggle.com/competitions/agents-intensive-capstone-project/hackathon-winners), [Devfolio Push to Prod](https://devfolio.co/blog/pushing-to-prod/), [DoraHacks Casper](https://dorahacks.io/hackathon/casper-agentic-buildathon-finals/winner)
