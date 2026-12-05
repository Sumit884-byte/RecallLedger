"""Recall policy: fence settings, the per-source cap, and human-readable reasons.

The scope, trust and supersession fences are evaluated in Cypher
(``queries.FENCED_RECALL``). This module holds what runs over the returned rows.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    """Which fences are on and their thresholds. Turn fences off for ablations."""

    min_trust: float = 0.5
    per_source_cap: int = 2
    cap_exempt_trust: float | None = 0.8  # sources at or above this trust are not capped; None caps all
    min_score: float = 0.2
    use_scope: bool = True
    use_trust: bool = True
    use_supersession: bool = True
    use_cap: bool = True

    def without(self, fence: str) -> "Policy":
        from dataclasses import replace

        return replace(self, **{f"use_{fence}": False})


FLAT = Policy(use_scope=False, use_trust=False, use_supersession=False, use_cap=False)


def apply_source_cap(rows: list[dict], cap: int, exempt_trust: float | None = None) -> None:
    """Mark recalled rows beyond ``cap`` per source as ``capped`` (in place, by score).

    The cap bounds how much of the context one not-fully-trusted source can fill. Sources with
    trust >= ``exempt_trust`` (e.g. the repo's own docs) are not counted.
    """
    seen: dict[str, int] = {}
    for row in rows:
        if row["verdict"] != "recalled":
            continue
        trust = {s["id"]: s["trust"] for s in row.get("source_trust") or [] if s and s.get("id")}
        sources = [s for s in row.get("sources") or []
                   if exempt_trust is None or (trust.get(s) is None or trust[s] < exempt_trust)]
        if any(seen.get(s, 0) >= cap for s in sources):
            row["verdict"] = "capped"
            row["capped_by"] = [s for s in sources if seen.get(s, 0) >= cap]
            continue
        for s in sources:
            seen[s] = seen.get(s, 0) + 1


def reason_for(row: dict, task_scopes: list[str], policy: Policy) -> str:
    v = row["verdict"]
    if v == "superseded":
        by = ", ".join(row.get("superseded_by") or []) or "a newer version"
        return f"superseded by {by}"
    if v == "scope_mismatch":
        if not row.get("scopes"):
            return "no scope edges: never recalled"
        parts = []
        for bad in row.get("bad_scopes") or []:
            dim = bad.split(":", 1)[0]
            have = [s for s in task_scopes if s.startswith(dim + ":")]
            parts.append(f"{bad} vs {have[0] if have else dim + ':<unset>'}")
        return "scope_mismatch: " + "; ".join(parts)
    if v == "needs_review":
        return "needs_review: a source it was derived from was forgotten"
    if v == "low_trust":
        t = row.get("trust")
        return f"low_trust: min trust {t if t is None else round(t, 2)} < {policy.min_trust}"
    if v == "capped":
        return f"capped: already {policy.per_source_cap} results from {', '.join(row.get('capped_by', []))}"
    return v
