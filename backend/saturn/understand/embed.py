"""Text vectors: texts that mean the same are close, in over 50 languages."""

from functools import lru_cache

import numpy as np

from saturn.config import settings
from saturn.understand.sentences import plain

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
SIZE = 384
WINDOW = 128  # tokens, as the model was trained
MAX_WINDOWS = 8


@lru_cache
def _load(on: str):
    import torch
    from transformers import AutoModel, AutoTokenizer

    options = {"cache_dir": settings().model_dir, "revision": REVISION}
    tokenizer = AutoTokenizer.from_pretrained(MODEL, **options)
    precision = torch.float16 if on == "cuda" else torch.float32
    model = AutoModel.from_pretrained(MODEL, dtype=precision, use_safetensors=True, **options)
    return tokenizer, model.to(on).eval()


def embed(texts: list[str], batch_size: int = 64, progress=None, on: str | None = None) -> np.ndarray:
    """One vector of length 1 per text. Pass on="cpu" to leave the GPU alone.

    A long text is read in windows and their vectors are averaged by length.
    """
    import torch

    from saturn.analysis.device import device, model_lock

    vectors = np.zeros((len(texts), SIZE), np.float32)
    if not texts:
        return vectors
    on = on or device()
    with model_lock:
        tokenizer, model = _load(on)
    encoded = tokenizer(texts, truncation=True, max_length=WINDOW, return_overflowing_tokens=True)
    owners, windows, counts = [], [], [0] * len(texts)
    for owner, window in zip(encoded["overflow_to_sample_mapping"], encoded["input_ids"], strict=True):
        if counts[owner] < MAX_WINDOWS:
            counts[owner] += 1
            owners.append(owner)
            windows.append(window)

    # Similar lengths together, so little of each batch is padding.
    order = sorted(range(len(windows)), key=lambda i: len(windows[i]))
    for start in range(0, len(order), batch_size):
        chosen = order[start : start + batch_size]
        batch = tokenizer.pad({"input_ids": [windows[i] for i in chosen]}, return_tensors="pt").to(on)
        with model_lock, torch.inference_mode():
            # Full precision from here: a long sum overflows half precision.
            states = model(**batch).last_hidden_state.float()
            sums = (states * batch["attention_mask"].unsqueeze(-1)).sum(1).cpu().numpy()
        # Sums, not means, so windows add up to the mean over the whole text.
        np.add.at(vectors, [owners[i] for i in chosen], sums)
        if progress:
            progress(len(texts) * (start + len(chosen)) // len(order))
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def embed_reviews(bodies: list[str], **options) -> np.ndarray:
    """One vector per whole review, for finding reworded copies."""
    return embed([plain(body) for body in bodies], **options)


def pack(vector: np.ndarray) -> bytes:
    """Half precision, for the database: 768 bytes a sentence."""
    return vector.astype("<f2").tobytes()


def unpack(rows: list[bytes]) -> np.ndarray:
    return np.frombuffer(b"".join(rows), "<f2").reshape(len(rows), SIZE).astype(np.float32)
