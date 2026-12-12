"""HTTP client with per-host pacing and retries."""

import time
from threading import Lock
from urllib.parse import urlsplit

import httpx

from saturn.config import settings

RETRY_STATUS = {429, 500, 502, 503, 504}


# Shared by every Fetcher in the process, so parallel requests still keep their distance.
_next_turn: dict[str, float] = {}
_turns = Lock()


class SourceError(Exception):
    """The source failed. The message is shown to the user."""


class Fetcher:
    def __init__(self, min_interval: float = 1.0, attempts: int = 4, sleep=time.sleep):
        self._client = httpx.Client(
            headers={"User-Agent": settings().user_agent}, timeout=30, follow_redirects=False
        )
        self._min_interval = min_interval
        self._attempts = attempts
        self._sleep = sleep

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._client.close()

    def get(self, url: str, params: dict | None = None) -> httpx.Response:
        host = urlsplit(url).hostname or ""
        reason = ""
        for attempt in range(self._attempts):
            self._pace(host)
            wait = 2.0**attempt
            try:
                response = self._client.get(url, params=params)
            except httpx.TransportError as error:
                reason = type(error).__name__
            else:
                if response.is_success:
                    return response
                reason = f"HTTP {response.status_code}"
                if response.status_code not in RETRY_STATUS:
                    raise SourceError(f"{host} refused the request ({reason}).")
                wait = max(wait, _retry_after(response))
            if attempt + 1 < self._attempts:
                self._sleep(min(wait, 60))
        raise SourceError(f"{host} did not answer after {self._attempts} tries ({reason}).")

    def _pace(self, host: str) -> None:
        with _turns:
            now = time.monotonic()
            turn = max(now, _next_turn.get(host, now))
            _next_turn[host] = turn + self._min_interval
        if turn > now:
            self._sleep(turn - now)


def _retry_after(response: httpx.Response) -> float:
    value = response.headers.get("Retry-After", "")
    return float(value) if value.isdigit() else 0.0
