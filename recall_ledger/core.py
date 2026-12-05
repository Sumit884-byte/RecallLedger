"""Recall Ledger core: remember, recall, forget, explain, diff — on one Relate store."""

from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Iterator

import relate

from . import queries as Q
from .embed import Embedder, canonical_name, get_embedder
from .policies import Policy, apply_source_cap, reason_for
from .receipts import Receipt, receipt_hash

TS_FMT = "%Y-%m-%dT%H:%M:%S.%fZ"
SCOPE_DIMENSIONS = ("repo", "task_type", "tool", "risk_level")


class LedgerError(Exception):
    pass


# --- time ---------------------------------------------------------------------


def to_ts(value: Any) -> str:
    """Normalize a datetime, date or ISO string to the store's UTC timestamp format."""
    if value is None:
        raise ValueError("timestamp is None")
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    elif isinstance(value, date):
        dt = datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    elif isinstance(value, str):
        s = value.strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            s += "T00:00:00"
        s = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    else:
        raise TypeError(f"cannot read a timestamp from {type(value).__name__}")
    return dt.astimezone(timezone.utc).strftime(TS_FMT)


def _system_clock() -> datetime:
    return datetime.now(timezone.utc)


# --- value types --------------------------------------------------------------


@dataclass(frozen=True)
class Task:
    """The job in front of the agent. Its scopes are what a memory must fit."""

    repo: str | None = None
    task_type: str | None = None
    risk_level: str | None = None
    tool: str | None = None
    extra: tuple[tuple[str, str], ...] = ()

    def scopes(self) -> list[str]:
        out = [f"{d}:{getattr(self, d)}" for d in SCOPE_DIMENSIONS if getattr(self, d)]
        out += [f"{d}:{v}" for d, v in self.extra]
        return out

    @property
    def id(self) -> str:
        return "task:" + "|".join(sorted(self.scopes()))

    @classmethod
    def coerce(cls, value: "Task | dict | Iterable[str] | None") -> "Task":
        if value is None:
            return cls()
        if isinstance(value, Task):
            return value
        if isinstance(value, dict):
            known = {k: v for k, v in value.items() if k in SCOPE_DIMENSIONS}
            extra = tuple(sorted((k, str(v)) for k, v in value.items() if k not in SCOPE_DIMENSIONS))
            return cls(**known, extra=extra)
        known, extra = {}, []
        for s in value:
            dim, _, val = str(s).partition(":")
            if dim in SCOPE_DIMENSIONS:
                known[dim] = val
            else:
                extra.append((dim, val))
        return cls(**known, extra=tuple(sorted(extra)))


@dataclass
class Version:
    id: str
    memory_id: str
    text: str
    scopes: list[str]
    sources: list[str]
    superseded: str | None = None  # the version this one replaced


@dataclass
class Recalled:
    id: str
    memory_id: str
    text: str
    score: float
    scopes: list[str]
    sources: list[str]
    trust: float | None
    valid_from: str
    fenced: bool = True

    @property
    def justification(self) -> str:
        if not self.fenced:
            return "similarity only (fences off)"
        t = "n/a" if self.trust is None else f"{self.trust:.2f}"
        return f"in scope ({', '.join(self.scopes)}); trust {t} via {', '.join(self.sources) or 'no source'}"

    def to_dict(self) -> dict:
        return {**self.__dict__, "justification": self.justification}


@dataclass
class Withheld:
    id: str
    memory_id: str
    text: str
    score: float
    verdict: str
    reason: str

    def to_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class RecallResult:
    query: str
    task_scopes: list[str]
    as_of: str
    recalled: list[Recalled] = field(default_factory=list)
    withheld: list[Withheld] = field(default_factory=list)
    action_id: str | None = None

    @property
    def texts(self) -> list[str]:
        return [r.text for r in self.recalled]

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "task_scopes": self.task_scopes,
            "as_of": self.as_of,
            "action_id": self.action_id,
            "recalled": [r.to_dict() for r in self.recalled],
            "withheld": [w.to_dict() for w in self.withheld],
        }


# --- normalization helpers ----------------------------------------------------


def _norm_scopes(scopes: Any) -> list[dict]:
    if scopes is None:
        return []
    items: list[tuple[str, str]] = []
    if isinstance(scopes, Task):
        scopes = scopes.scopes()
    if isinstance(scopes, dict):
        for dim, val in scopes.items():
            for v in val if isinstance(val, (list, tuple, set)) else [val]:
                items.append((str(dim), str(v)))
    else:
        for s in scopes:
            dim, sep, val = str(s).partition(":")
            if not sep:
                raise LedgerError(f"scope {s!r} must look like 'dimension:value'")
            items.append((dim, val))
    seen, out = set(), []
    for dim, val in items:
        sid = f"{dim}:{val}"
        if sid not in seen:
            seen.add(sid)
            out.append({"id": sid, "dimension": dim, "value": val})
    return out


def _norm_sources(sources: Any) -> list[dict]:
    out = []
    for s in sources or []:
        if isinstance(s, dict):
            channel, uri, trust = s["channel"], s["uri"], s.get("trust")
        elif isinstance(s, (list, tuple)) and len(s) == 3:
            channel, uri, trust = s
        elif isinstance(s, str):
            channel, _, uri = s.partition(":")
            trust = None
        else:
            raise LedgerError(f"source {s!r} must be (channel, uri, trust), a dict, or an existing 'channel:uri' id")
        if trust is not None and not 0.0 <= float(trust) <= 1.0:
            raise LedgerError(f"trust for {channel}:{uri} must be in [0, 1]")
        out.append({"id": f"{channel}:{uri}", "channel": channel, "uri": uri,
                    "trust": None if trust is None else float(trust)})
    return out


_FT_SAFE = re.compile(r"[A-Za-z0-9]+")


# --- the ledger ---------------------------------------------------------------


class Ledger:
    """Governed agent memory in one Relate store.

    ``path`` is a ``.rl`` single file, a directory, or ``:memory:``.
    """

    def __init__(
        self,
        path: str = "ledger.rl",
        *,
        embedder: str | Embedder | None = None,
        policy: Policy | None = None,
        clock: Callable[[], datetime] | None = None,
        read_only: bool = False,
    ) -> None:
        self.path = path
        self.read_only = read_only
        self.policy = policy or Policy()
        self._clock = clock or _system_clock
        self._last_ts = ""
        self.conn = relate.connect(path, read_only=read_only) if read_only else relate.connect(path)
        self.conn.autocommit = False

        meta = self._rows(Q.GET_META)
        recorded = meta[0]["embedder"] if meta else None
        if not read_only:
            for stmt in Q.SCHEMA:
                self.conn.execute(stmt)
            self.conn.commit()

        if isinstance(embedder, str) or embedder is None:
            wanted = embedder
            if recorded and wanted not in (None, "auto"):
                if canonical_name(wanted) != recorded:
                    raise LedgerError(f"store was written with embedder {recorded!r}, not {wanted!r}")
                self.embedder = get_embedder(wanted)
            elif recorded:
                self.embedder = get_embedder(recorded)
            else:
                self.embedder = get_embedder(wanted)
        else:
            self.embedder = embedder
            if recorded and recorded != embedder.name:
                raise LedgerError(f"store was written with embedder {recorded!r}, not {embedder.name!r}")

        if not recorded and not read_only:
            self.conn.execute(Q.INIT_META, {"embedder": self.embedder.name, "now": self._now()})
            self.conn.commit()

    # -- plumbing -------------------------------------------------------------

    def close(self) -> None:
        try:
            self.conn.rollback()
        except Exception:
            pass
        self.conn.close()

    def __enter__(self) -> "Ledger":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def _rows(self, query: str, params: dict | None = None) -> list[dict]:
        return [dict(r) for r in self.conn.execute(query, params or {}).fetchall()]

    @contextmanager
    def _tx(self) -> Iterator[None]:
        if self.read_only:
            raise LedgerError("ledger is open read-only")
        try:
            yield
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise

    def _now(self) -> str:
        """Strictly increasing UTC timestamp, so versions created back to back stay ordered."""
        ts = to_ts(self._clock())
        if ts <= self._last_ts:
            last = datetime.strptime(self._last_ts, TS_FMT).replace(tzinfo=timezone.utc)
            ts = to_ts(last + timedelta(microseconds=1))
        self._last_ts = ts
        return ts

    def _next_ids(self, prefix: str, n: int = 1) -> list[str]:
        seq = self._rows(Q.NEXT_IDS, {"n": n})[0]["seq"]
        return [f"{prefix}-{i}" for i in range(seq - n + 1, seq + 1)]

    def _merge_task(self, task: Task, now: str) -> str:
        self.conn.execute(
            Q.MERGE_TASK,
            {"task_id": task.id, "repo": task.repo, "task_type": task.task_type,
             "risk_level": task.risk_level, "scopes": task.scopes(), "now": now},
        )
        return task.id

    # -- remember -------------------------------------------------------------

    def remember(
        self,
        text: str,
        *,
        scopes: Any = None,
        sources: Any = None,
        derived_from: Iterable[str] | None = None,
        episode: str | None = None,
        task: Task | dict | None = None,
        kind: str = "lesson",
        memory_id: str | None = None,
    ) -> Version:
        """Store a memory version. Passing an existing ``memory_id`` supersedes its active version.

        ``scopes``: ``{"repo": "x", "risk_level": "sandbox"}`` or ``["repo:x", ...]``. A version with
        no scopes is never recalled. When superseding, omitted scopes are inherited.
        ``sources``: ``[(channel, uri, trust), ...]``; ``derived_from``: parent version ids.
        """
        if not text or not text.strip():
            raise LedgerError("text is empty")
        src = _norm_sources(sources)
        parents = list(derived_from or [])
        with self._tx():
            now = self._now()
            for s in src:
                if s["trust"] is None and not self._rows(Q.GET_SOURCE, {"source_id": s["id"]}):
                    raise LedgerError(f"unknown source {s['id']!r}: give (channel, uri, trust) the first time")
            previous = self._rows(Q.ACTIVE_VERSION, {"memory_id": memory_id}) if memory_id else []
            if not memory_id:
                memory_id = self._next_ids("m")[0]
            vid = self._next_ids("v")[0]
            scope_rows = _norm_scopes(scopes)
            if not scope_rows and previous:
                scope_rows = _norm_scopes(previous[0]["scopes"])

            self.conn.execute(Q.MERGE_MEMORY, {"memory_id": memory_id, "kind": kind, "now": now})
            self.conn.execute(
                Q.CREATE_VERSION,
                {"memory_id": memory_id, "id": vid, "text": text, "kind": kind,
                 "embedding": self.embedder.embed(text), "now": now},
            )
            superseded = None
            if previous:
                superseded = previous[0]["id"]
                self.conn.execute(Q.SUPERSEDE, {"new_id": vid, "old_id": superseded, "now": now})
            if scope_rows:
                self.conn.execute(Q.LINK_SCOPES, {"id": vid, "scopes": scope_rows})
            if src:
                self.conn.execute(Q.LINK_SOURCES, {"id": vid, "sources": src, "now": now})
            if parents:
                linked = self._rows(Q.LINK_PARENTS, {"id": vid, "parents": parents})
                if not linked or linked[0]["linked"] != len(set(parents)):
                    raise LedgerError(f"unknown parent version in {parents}")
            if episode:
                task_id = self._merge_task(Task.coerce(task), now) if task else None
                self.conn.execute(Q.LINK_EPISODE, {"id": vid, "episode": episode, "task_id": task_id, "now": now})
        return Version(vid, memory_id, text, [s["id"] for s in scope_rows], [s["id"] for s in src], superseded)

    # -- recall ---------------------------------------------------------------

    def _candidates(self, query: str, qvec: list[float], k: int) -> list[dict]:
        cands: dict[str, dict] = {}
        for r in self._rows(Q.VECTOR_CANDIDATES, {"k": k, "query_vec": qvec}):
            cands[r["id"]] = {"id": r["id"], "ft": 0.0}
        words = _FT_SAFE.findall(query)
        if words:
            try:
                ft = self._rows(Q.FULLTEXT_CANDIDATES, {"q": " ".join(words), "k": k})
            except relate.RelateError:
                ft = []
            top = max((r["score"] for r in ft), default=0.0) or 1.0
            for r in ft:
                cands.setdefault(r["id"], {"id": r["id"], "ft": 0.0})["ft"] = r["score"] / top
        return list(cands.values())

    def recall(
        self,
        query: str,
        task: Task | dict | Iterable[str] | None = None,
        *,
        as_of: Any = None,
        k: int = 5,
        policy: Policy | None = None,
        log: bool = True,
        candidates: int = 50,
    ) -> RecallResult:
        """Fenced recall: hybrid search, then supersession, scope and trust fences, then the source cap."""
        pol = policy or self.policy
        task = Task.coerce(task)
        task_scopes = task.scopes()
        t = to_ts(as_of) if as_of is not None else self._now()
        qvec = self.embedder.embed(query)
        cands = self._candidates(query, qvec, candidates)
        rows = self._rows(
            Q.FENCED_RECALL,
            {"candidates": cands, "t": t, "task_scopes": task_scopes, "min_trust": pol.min_trust,
             "use_scope": pol.use_scope, "use_trust": pol.use_trust,
             "use_supersession": pol.use_supersession, "query_vec": qvec},
        ) if cands else []
        for r in rows:
            r["score"] = round((r["cos"] or 0.0) + 0.15 * (r["ft"] or 0.0), 4)
        rows = [r for r in rows if r["score"] >= pol.min_score]
        rows.sort(key=lambda r: (-r["score"], r["id"]))
        if pol.use_cap:
            apply_source_cap(rows, pol.per_source_cap, pol.cap_exempt_trust)

        res = RecallResult(query=query, task_scopes=task_scopes, as_of=t)
        for r in rows:
            if r["verdict"] == "recalled" and len(res.recalled) < k:
                res.recalled.append(Recalled(r["id"], r["memory_id"], r["text"], r["score"], sorted(r["scopes"]),
                                             sorted(r["sources"]), r["trust"], r["valid_from"],
                                             fenced=pol.use_scope or pol.use_trust or pol.use_supersession))
            elif r["verdict"] != "recalled" and len(res.withheld) < 10:
                res.withheld.append(Withheld(r["id"], r["memory_id"], r["text"], r["score"], r["verdict"],
                                             reason_for(r, task_scopes, pol)))
        if log and not self.read_only:
            with self._tx():
                now = self._now()
                self._merge_task(task, now)
                res.action_id = self._next_ids("a")[0]
                self.conn.execute(
                    Q.LOG_ACTION,
                    {"task_id": task.id, "id": res.action_id, "tool": "recall", "now": now, "query": query,
                     "as_of": t if as_of is not None else None, "used": [r.id for r in res.recalled],
                     "withheld": len(res.withheld)},
                )
        return res


    # -- forget ---------------------------------------------------------------

    def forget(self, source: str, reason: str, *, hard: bool = False) -> Receipt:
        """Cascade forget: tombstone everything derived only from ``source``; flag what has other support."""
        if not self._rows(Q.GET_SOURCE, {"source_id": source}):
            raise LedgerError(f"unknown source {source!r}")
        with self._tx():
            now = self._now()
            impact = self._rows(Q.FORGET_IMPACT, {"source_id": source, "min_trust": self.policy.min_trust})
            removed = [r["id"] for r in impact if not r["other_sources"]]
            flagged = [r["id"] for r in impact if r["other_sources"]]
            if removed:
                self.conn.execute(Q.HARD_DELETE if hard else Q.TOMBSTONE, {"ids": removed, "now": now})
            if flagged:
                self.conn.execute(Q.FLAG_REVIEW, {"ids": flagged, "reason": f"source {source} forgotten: {reason}"})
            self.conn.execute(Q.MARK_SOURCE_FORGOTTEN, {"source_id": source, "now": now})
            rid = self._next_ids("r")[0]
            digest = receipt_hash(source, reason, now, removed, flagged)
            self.conn.execute(
                Q.CREATE_RECEIPT,
                {"source_id": source, "id": rid, "now": now, "reason": reason, "removed_count": len(removed),
                 "flagged_count": len(flagged), "hash": digest, "hard": hard,
                 "removed_ids": removed, "flagged_ids": flagged},
            )
        return Receipt(rid, source, reason, now, removed, flagged, digest, hard,
                       paths={r["id"]: r["path"] for r in impact}, texts={r["id"]: r["text"] for r in impact})

    def forget_preview(self, source: str) -> dict:
        """What ``forget(source)`` would do, without writing: removed and flagged versions with their paths."""
        if not self._rows(Q.GET_SOURCE, {"source_id": source}):
            raise LedgerError(f"unknown source {source!r}")
        impact = self._rows(Q.FORGET_IMPACT, {"source_id": source, "min_trust": self.policy.min_trust})
        return {"source": source,
                "removed": [r for r in impact if not r["other_sources"]],
                "flagged": [r for r in impact if r["other_sources"]]}

    def review(self, version_id: str) -> None:
        """Approve a ``needs_review`` version: keep it, and cut its edges to forgotten sources."""
        with self._tx():
            self.conn.execute(Q.CLEAR_REVIEW, {"id": version_id, "now": self._now()})

    # -- inspection -----------------------------------------------------------

    def explain(self, version_id: str) -> dict:
        rows = self._rows(Q.EXPLAIN_VERSION, {"id": version_id})
        if not rows:
            raise LedgerError(f"unknown version {version_id!r}")
        out = rows[0]
        out["trust_paths"] = self._rows(Q.EXPLAIN_TRUST_PATHS, {"id": version_id})
        trusts = [p["trust"] for p in out["trust_paths"] if p["trust"] is not None]
        out["min_trust"] = min(trusts) if trusts else None
        out["used_by"] = self._rows(Q.EXPLAIN_USES, {"id": version_id})
        out["removed_by"] = self._rows(Q.EXPLAIN_RECEIPTS, {"id": version_id})
        return out

    def diff(self, t1: Any, t2: Any = None) -> dict:
        """What changed in the agent's beliefs between two moments."""
        a, b = to_ts(t1), to_ts(t2) if t2 is not None else self._now()
        rows = self._rows(Q.DIFF, {"t1": a, "t2": b})
        return {
            "from": a,
            "to": b,
            "added": [r for r in rows if r["added"]],
            "superseded": [r for r in rows if r["superseded"]],
            "forgotten": [r for r in rows if r["forgotten"]],
        }

    def versions(self, *, all: bool = False) -> list[dict]:
        return self._rows(Q.LIST_VERSIONS, {"all": all})

    def receipts(self) -> list[dict]:
        return self._rows(Q.LIST_RECEIPTS)

    def stats(self) -> dict:
        return self._rows(Q.STATS)[0]

    def sources(self) -> list[dict]:
        return self._rows(Q.LIST_SOURCES)

    def timeline(self) -> dict:
        return self._rows(Q.TIMELINE)[0]

    def graph_edges(self) -> list[dict]:
        return self._rows(Q.GRAPH_DUMP)

