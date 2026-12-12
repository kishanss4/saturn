from functools import lru_cache

import torch

from saturn.config import settings


@lru_cache
def device() -> str:
    wanted = settings().device
    if wanted == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    return wanted


def dtype() -> torch.dtype:
    return torch.float16 if device() == "cuda" else torch.float32
