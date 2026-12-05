# Vendored third-party data

Only the files the evals read are included, unmodified.

| Folder | Source | Licence |
|---|---|---|
| `memory-trap/` | [safety-research/memory-trap](https://github.com/safety-research/memory-trap) — *The Memory Trap: Language Agents Overgeneralize from Benign Interactions* (Liang, Fisac, Griffiths, Lampinen; arXiv:2611.07554). Autonomy data (`data/autonomy/`) and a few harness files kept for reference. | Apache-2.0 (`memory-trap/LICENSE`) |
| `stalebench/` | [thenexuslab/stalebench-release](https://github.com/thenexuslab/stalebench-release) — *StaleBench: Isolating Stale Retrieval in Agent Memory, and Pricing the Fix* (arXiv:2611.19752). `release/` files for the `anchored` and `anchor_free_natural` configs, `evaluate.py`, `baseline.py`. | Data CC0 1.0; `alias_inventory_natural.json` CC BY-SA 4.0 (Wikipedia redirect titles); code Apache-2.0 (`stalebench/LICENSE-DATA.md`) |

StaleBench facts derive from Wikidata (CC0) via TempLAMA (Dhingra et al., 2022).
