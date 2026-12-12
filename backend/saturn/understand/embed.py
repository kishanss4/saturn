"""Sentence vectors: texts that mean the same are close, in over 50 languages."""

from functools import lru_cache

import numpy as np

from saturn.config import settings

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
SIZE = 384
WINDOW = 128  # tokens, as the model was trained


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
    """One vector of length 1 per text. Pass on="cpu" to leave the GPU alone."""
    import torch

    from saturn.analysis.device import device

    vectors = np.zeros((len(texts), SIZE), np.float32)
    if not texts:
        return vectors
    on = on or device()
    tokenizer, model = _load(on)
    tokens = tokenizer(texts, truncation=True, max_length=WINDOW)["input_ids"]
    # Similar lengths together, so little of each batch is padding.
    order = sorted(range(len(texts)), key=lambda i: len(tokens[i]))
    for start in range(0, len(order), batch_size):
        chosen = order[start : start + batch_size]
        batch = tokenizer.pad({"input_ids": [tokens[i] for i in chosen]}, return_tensors="pt").to(on)
        with torch.inference_mode():
            # Full precision from here: a long sum overflows half precision.
            states = model(**batch).last_hidden_state.float()
        mask = batch["attention_mask"].unsqueeze(-1)
        means = (states * mask).sum(1) / mask.sum(1)
        vectors[chosen] = torch.nn.functional.normalize(means).cpu().numpy()
        if progress:
            progress(start + len(chosen))
    return vectors


def pack(vector: np.ndarray) -> bytes:
    """Half precision, for the database: 768 bytes a sentence."""
    return vector.astype("<f2").tobytes()


def unpack(rows: list[bytes]) -> np.ndarray:
    return np.frombuffer(b"".join(rows), "<f2").reshape(len(rows), SIZE).astype(np.float32)
