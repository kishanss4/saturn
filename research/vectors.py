"""Whole-review vectors for research scripts, cached on disk so each text is embedded once.

The cache is keyed by the text itself, so real and planted reviews share it.
Vectors are stored in half precision, as the database would store them.
"""

import hashlib
import sys
from pathlib import Path

import numpy as np

CACHE = Path(__file__).resolve().parents[1] / "var" / "research" / "review_vectors.npz"


def digest(text: str) -> str:
    return hashlib.sha1(text.encode("utf8"), usedforsecurity=False).hexdigest()


def vectors(texts: list[str], batch_size: int = 32) -> np.ndarray:
    """One vector per text, as `embed_reviews` gives it, from the cache where possible."""
    from saturn.understand.embed import SIZE, embed_reviews

    known = _load()
    missing = sorted({digest(t): t for t in texts if digest(t) not in known}.items())
    if missing:
        print(f"embedding {len(missing)} texts", file=sys.stderr, flush=True)
        found = embed_reviews([t for _, t in missing], batch_size=batch_size)
        known.update({d: v.astype("<f2") for (d, _), v in zip(missing, found, strict=True)})
        _save(known)
    if not texts:
        return np.zeros((0, SIZE), np.float32)
    return np.stack([known[digest(t)] for t in texts]).astype(np.float32)


def _load() -> dict[str, np.ndarray]:
    if not CACHE.exists():
        return {}
    with np.load(CACHE) as saved:
        return dict(zip(saved["keys"].tolist(), saved["vectors"], strict=True))


def _save(known: dict[str, np.ndarray]) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    keys = sorted(known)
    part = CACHE.with_suffix(".part.npz")
    np.savez(part, keys=np.array(keys), vectors=np.stack([known[k] for k in keys]))
    part.replace(CACHE)  # readers never see half a file
