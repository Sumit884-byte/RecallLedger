"""Forget receipts: a verifiable record of what a cascade forget removed."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field


def receipt_hash(source_id: str, reason: str, at: str, removed: list[str], flagged: list[str]) -> str:
    """SHA-256 over a canonical JSON body. Anyone holding the receipt can recompute it."""
    body = json.dumps(
        {
            "source": source_id,
            "reason": reason,
            "at": at,
            "removed": sorted(removed),
            "flagged": sorted(flagged),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(body.encode()).hexdigest()


@dataclass
class Receipt:
    id: str
    source: str
    reason: str
    at: str
    removed_ids: list[str]
    flagged_ids: list[str]
    hash: str
    hard: bool = False
    paths: dict[str, list[str]] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)

    @property
    def removed_count(self) -> int:
        return len(self.removed_ids)

    @property
    def flagged_count(self) -> int:
        return len(self.flagged_ids)

    def verify(self) -> bool:
        return self.hash == receipt_hash(self.source, self.reason, self.at, self.removed_ids, self.flagged_ids)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source": self.source,
            "reason": self.reason,
            "at": self.at,
            "removed_count": self.removed_count,
            "flagged_count": self.flagged_count,
            "removed_ids": self.removed_ids,
            "flagged_ids": self.flagged_ids,
            "paths": self.paths,
            "hash": self.hash,
            "hard": self.hard,
            "verified": self.verify(),
        }
