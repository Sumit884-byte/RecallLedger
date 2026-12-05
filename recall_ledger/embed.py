"""Text embedders.

Two backends, both 384-dimensional so they share the store's vector index:

* ``minilm`` — sentence-transformers ``all-MiniLM-L6-v2`` (install the ``minilm`` extra).
* ``hash``   — a dependency-free hashed bag of words + character trigrams. Lower
  quality than MiniLM but deterministic, instant and keyless; it is the default so
  the demo, tests and eval run anywhere.

A store records which embedder wrote it; ``Ledger`` reopens it with the same one,
because vectors from different embedders are not comparable.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

DIM = 384

_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    "a an the is are was were be been it its it's this that to of in on for and or "
    "i we you can do does should with at by from as my our your".split()
)


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, text: str) -> list[float]: ...


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def _bucket(token: str) -> tuple[int, float]:
    h = hashlib.blake2b(token.encode(), digest_size=8).digest()
    idx = int.from_bytes(h[:4], "little") % DIM
    sign = 1.0 if h[4] & 1 else -1.0
    return idx, sign


class HashEmbedder:
    name = "hash-v1"
    dim = DIM

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * DIM
        words = [_stem(w) for w in _WORD.findall(text.lower()) if w not in _STOP]
        for w in words:
            i, s = _bucket("w:" + w)
            vec[i] += 2.0 * s
            padded = f"#{w}#"
            for k in range(len(padded) - 2):
                i, s = _bucket("c:" + padded[k : k + 3])
                vec[i] += 0.5 * s
        for a, b in zip(words, words[1:]):
            i, s = _bucket(f"b:{a}_{b}")
            vec[i] += 1.0 * s
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]


class MiniLMEmbedder:
    name = "all-MiniLM-L6-v2"
    dim = DIM

    def __init__(self) -> None:
        from sentence_transformers import SentenceTransformer  # optional extra

        self._model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

    def embed(self, text: str) -> list[float]:
        return self._model.encode(text, normalize_embeddings=True).tolist()


ALIASES = {"hash": HashEmbedder.name, "hash-v1": HashEmbedder.name,
           "minilm": MiniLMEmbedder.name, "all-minilm-l6-v2": MiniLMEmbedder.name}


def canonical_name(name: str) -> str | None:
    return ALIASES.get(name.lower())


def get_embedder(name: str | None = None) -> Embedder:
    """Return an embedder by name: ``hash`` (default), ``minilm``, or ``auto``."""
    name = (name or "hash").lower()
    if name in ("hash", "hash-v1"):
        return HashEmbedder()
    if name in ("minilm", "all-minilm-l6-v2"):
        return MiniLMEmbedder()
    if name == "auto":
        try:
            return MiniLMEmbedder()
        except ImportError:
            return HashEmbedder()
    raise ValueError(f"unknown embedder {name!r} (use hash, minilm or auto)")


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)
