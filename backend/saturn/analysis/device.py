from functools import lru_cache
from threading import RLock

import torch

from saturn.config import settings

# Two queues run in one worker process, and a 4 GB card cannot hold two batches at once.
model_lock = RLock()


@lru_cache
def device() -> str:
    wanted = settings().device
    if wanted == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    return wanted


def dtype() -> torch.dtype:
    return torch.float16 if device() == "cuda" else torch.float32
