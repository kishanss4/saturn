"""Fetch a URL that a user supplied, without letting it reach anything that is not public."""

import ipaddress
import socket
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from threading import Lock

import httpx

from saturn.config import settings
from saturn.scraping.fetcher import RETRY_STATUS, SourceError

MAX_BYTES = 8 * 1024 * 1024
MAX_REDIRECTS = 5
MAX_SECONDS = 60
ATTEMPTS = 3
TIMEOUT = httpx.Timeout(15, connect=10)
PORTS = {"http": 80, "https": 443}
NAT64 = ipaddress.ip_network("64:ff9b::/96")
PUBLIC_V6 = ipaddress.ip_network("2000::/3")

_last: dict[str, float] = {}
_turns = Lock()
_now = time.monotonic
_sleep = time.sleep


@dataclass
class Fetched:
    url: str  # after redirects
    status: int
    type: str
    body: bytes


class _TryAgain(Exception):
    pass


def fetch(
    url: str,
    *,
    before: Callable[[str], float | None] | None = None,
    missing_ok: bool = False,
    interval: float = 1.0,
    max_bytes: int = MAX_BYTES,
) -> Fetched:
    """GET `url`, following redirects by hand.

    `before` runs ahead of every hop. It may raise, or return seconds to leave between requests.
    With `missing_ok`, a 4xx answer is returned instead of raised.
    """
    for _ in range(MAX_REDIRECTS + 1):
        target = _parse(url)
        wait = max(interval, (before and before(url)) or 0)
        answer, location = _with_retries(target, wait, missing_ok, max_bytes)
        if location is None:
            return answer
        try:
            url = str(target.join(location))
        except httpx.InvalidURL as error:
            raise SourceError(f"{target.host} redirected to a link that is not valid.") from error
    raise SourceError("The link redirects too many times.")


def is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6:
        inner = ip.ipv4_mapped
        if ip in NAT64:
            inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if inner:
            ip = inner
        # 6to4 and Teredo also carry an IPv4 address. Nothing needs them, so they are refused.
        elif ip not in PUBLIC_V6 or ip.sixtofour or ip.teredo:
            return False
    return ip.is_global and not ip.is_multicast


def _parse(url: str) -> httpx.URL:
    try:
        target = httpx.URL(url)
    except httpx.InvalidURL as error:
        raise SourceError("That is not a valid link.") from error
    if target.scheme not in PORTS or not target.host:
        raise SourceError("Only http and https links can be read.")
    if target.userinfo:
        raise SourceError("Links that contain a user name or password are not read.")
    if target.port not in (None, *PORTS.values()):
        raise SourceError("Only links on the standard web ports can be read.")
    return target


def _check_address(target: httpx.URL) -> str:
    """The address to connect to. Every address the name has must be public."""
    host = target.raw_host.decode("ascii")
    addresses = _resolve(host, target.port or PORTS[target.scheme])
    if not addresses or not all(map(is_public, addresses)):
        raise SourceError(f"{target.host} is not a public address.")
    return addresses[0]


def _resolve(host: str, port: int) -> list[str]:
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise SourceError(f"{host} could not be found.") from error
    return [address[0] for *_, address in found]


def _with_retries(
    target: httpx.URL, wait: float, missing_ok: bool, max_bytes: int
) -> tuple[Fetched, str | None]:
    reason = ""
    for attempt in range(ATTEMPTS):
        _pace(target.host, wait)
        try:
            # Looked up again for each try, and connected to exactly the address that was checked.
            return _request(target, _check_address(target), missing_ok, max_bytes)
        except (_TryAgain, httpx.RequestError) as error:
            reason = str(error) if isinstance(error, _TryAgain) else type(error).__name__
        if attempt + 1 < ATTEMPTS:
            _sleep(2.0**attempt)
    raise SourceError(f"{target.host} did not answer after {ATTEMPTS} tries ({reason}).")


def _request(target: httpx.URL, address: str, missing_ok: bool, max_bytes: int) -> tuple[Fetched, str | None]:
    host = target.raw_host.decode("ascii")
    headers = {
        "Host": target.netloc.decode("ascii"),
        "User-Agent": settings().user_agent,
        "Accept-Encoding": "gzip",
    }
    started = _now()
    # One client per hop. A shared one could reuse a connection whose certificate was
    # checked for another name on the same address. Proxies would undo the pinning.
    with (
        httpx.Client(verify=_tls(), timeout=TIMEOUT, trust_env=False) as client,
        client.stream(
            "GET", target.copy_with(host=address), headers=headers, extensions={"sni_hostname": host}
        ) as response,
    ):
        status = response.status_code
        if response.has_redirect_location:
            return None, response.headers["Location"]
        if status in RETRY_STATUS:
            raise _TryAgain(f"HTTP {status}")
        if not response.is_success and not (missing_ok and 400 <= status < 500):
            raise SourceError(f"{target.host} refused the request (HTTP {status}).")
        if response.headers.get("Content-Encoding", "identity").strip().lower() not in ("gzip", "identity"):
            raise SourceError(f"{target.host} sent a page packed in a way we did not ask for.")
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > max_bytes:
                raise SourceError(f"The page is too large (over {max_bytes / 1024 / 1024:.0f} MB).")
            if _now() - started > MAX_SECONDS:
                raise SourceError(f"{target.host} was too slow to send the page.")
    return Fetched(str(target), status, response.headers.get("Content-Type", ""), bytes(body)), None


@lru_cache
def _tls() -> ssl.SSLContext:
    return httpx.create_ssl_context(trust_env=False)


def _pace(host: str, interval: float) -> None:
    with _turns:
        now = _now()
        turn = _last[host] = max(now, _last.get(host, float("-inf")) + interval)
    if turn > now:
        _sleep(turn - now)
