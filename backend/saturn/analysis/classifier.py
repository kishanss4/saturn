"""Batched text classification that covers long reviews in full."""

from collections.abc import Callable

import numpy as np
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from saturn.analysis.device import device, dtype, model_lock
from saturn.config import settings

WINDOW = 256
MAX_WINDOWS = 8


class Classifier:
    def __init__(self, model_id: str, revision: str = "main"):
        options = {"cache_dir": settings().model_dir, "revision": revision}
        self.tokenizer = AutoTokenizer.from_pretrained(model_id, **options)
        self.model = (
            AutoModelForSequenceClassification.from_pretrained(model_id, dtype=dtype(), **options)
            .to(device())
            .eval()
        )
        self.labels = [self.model.config.id2label[i].lower() for i in range(self.model.config.num_labels)]

    def predict(
        self, texts: list[str], batch_size: int = 32, progress: Callable[[int], None] | None = None
    ) -> np.ndarray:
        """Class probabilities, one row per text.

        A long text is split into windows, and their probabilities are averaged
        by length. Texts beyond MAX_WINDOWS windows are judged on the first ones.
        """
        if not texts:
            return np.zeros((0, len(self.labels)))
        encoded = self.tokenizer(texts, truncation=True, max_length=WINDOW, return_overflowing_tokens=True)
        owners, windows, counts = [], [], [0] * len(texts)
        for index, owner in enumerate(encoded["overflow_to_sample_mapping"]):
            if counts[owner] < MAX_WINDOWS:
                counts[owner] += 1
                owners.append(owner)
                windows.append(encoded["input_ids"][index])

        totals = np.zeros((len(texts), len(self.labels)))
        weights = np.zeros((len(texts), 1))
        # Similar lengths together, so little of each batch is padding.
        order = sorted(range(len(windows)), key=lambda i: len(windows[i]))
        for start in range(0, len(order), batch_size):
            chosen = order[start : start + batch_size]
            batch = self.tokenizer.pad({"input_ids": [windows[i] for i in chosen]}, return_tensors="pt").to(
                device()
            )
            with model_lock, torch.inference_mode():
                logits = self.model(**batch).logits.float()
            for i, row in zip(chosen, logits.softmax(-1).cpu().numpy(), strict=True):
                totals[owners[i]] += row * len(windows[i])
                weights[owners[i]] += len(windows[i])
            if progress:
                progress(int(len(texts) * min(start + batch_size, len(order)) / len(order)))
        return totals / weights
