"""Text embeddings for semantic matching.

Backend chosen by EMBEDDINGS in .env:
- "st"   : local sentence-transformers model (default all-MiniLM-L6-v2, 384-dim, runs on CPU,
           nothing leaves your machine).
- "lite" : built-in hashed bag-of-words (unigrams + bigrams, sublinear TF, L2-normalised,
           1024 dims). No download, deterministic, good enough for keyword-ish similarity.
- "auto" : try "st", fall back to "lite" if the package/model is unavailable.

All vectors are L2-normalised, so cosine similarity == dot product.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from functools import lru_cache

import numpy as np

from . import config

log = logging.getLogger("jobpilot.embeddings")
LITE_DIM = 1024
_TOKEN = re.compile(r"[a-z0-9+#.]+")
_STOP = set("a an the and or of to in for on with at by from as is are be we you our your will this that it its "
            "who what job role work team teams company us about can have has more etc using use".split())


@lru_cache(maxsize=1)
def _st_model():
    s = config.settings
    if s.embeddings == "lite":
        return None
    try:
        from sentence_transformers import SentenceTransformer

        m = SentenceTransformer(s.st_model, device="cpu")
        log.info("Using sentence-transformers model %s", s.st_model)
        return m
    except Exception as e:
        if s.embeddings == "st":
            log.warning("sentence-transformers unavailable (%s); using lite embeddings", e)
        return None


def backend() -> str:
    return f"st:{config.settings.st_model}" if _st_model() is not None else "lite"


def _lite(text: str) -> np.ndarray:
    words = [w.strip(".") for w in _TOKEN.findall(text.lower())]
    words = [w for w in words if w and w not in _STOP]
    feats = words + [f"{a}_{b}" for a, b in zip(words, words[1:])]
    v = np.zeros(LITE_DIM, dtype=np.float32)
    counts: dict[str, int] = {}
    for f in feats:
        counts[f] = counts.get(f, 0) + 1
    for f, c in counts.items():
        h = int(hashlib.md5(f.encode()).hexdigest()[:8], 16)
        sign = 1.0 if (h >> 31) & 1 else -1.0
        v[h % LITE_DIM] += sign * (1 + math.log(c))
    n = np.linalg.norm(v)
    return v / n if n else v


def embed(texts: list[str]) -> np.ndarray:
    m = _st_model()
    if m is not None:
        return np.asarray(m.encode(texts, normalize_embeddings=True, batch_size=32), dtype=np.float32)
    return np.stack([_lite(t) for t in texts]) if texts else np.zeros((0, LITE_DIM), np.float32)


def to_blob(v: np.ndarray) -> bytes:
    return v.astype(np.float32).tobytes()


def from_blob(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype=np.float32)


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    if a.shape != b.shape:
        return 0.0
    return float(np.dot(a, b))
