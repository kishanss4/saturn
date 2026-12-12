import gzip

import httpx
import pytest
import respx

from saturn.scraping import robots, safety
from saturn.scraping.fetcher import SourceError

PUBLIC = "93.184.215.14"


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    """No waiting, no real name lookups, and no robots rules left from another test."""
    monkeypatch.setattr(safety, "_sleep", lambda _: None)
    monkeypatch.setattr(safety, "_resolve", lambda host, port: [PUBLIC])
    robots.forget()


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "100.64.0.1",
        "169.254.169.254",
        "0.0.0.0",
        "224.0.1.1",
        "255.255.255.255",
        "::1",
        "::",
        "fe80::1",
        "fe80::1%eth0",
        "fd00::1",
        "ff0e::1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
        "::127.0.0.1",
        "64:ff9b::10.0.0.1",
        "2002:7f00:1::",
        "2001:0:4136:e378:8000:63bf:3fff:fdd2",
    ],
)
def test_internal_addresses_are_not_public(address):
    assert not safety.is_public(address)


@pytest.mark.parametrize("address", [PUBLIC, "2606:4700::1111", "::ffff:8.8.8.8", "64:ff9b::8.8.8.8"])
def test_public_addresses_are_allowed(address):
    assert safety.is_public(address)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://shop.test/",
        "gopher://shop.test/",
        "http://shop.test:8000/",
        "http://shop.test:22/",
        "http://user:pass@shop.test/",
        "http://user@shop.test/",
        "http://",
        "http:///path",
        "http://[::1",
        "not a url",
        "http://shop.test/\x00",
    ],
)
def test_unsafe_urls_are_refused_before_any_lookup(url, monkeypatch):
    monkeypatch.setattr(safety, "_resolve", lambda *_: pytest.fail("looked up the name"))
    with pytest.raises(SourceError):
        safety.fetch(url)


@respx.mock
def test_one_private_answer_among_public_ones_is_refused(monkeypatch):
    monkeypatch.setattr(safety, "_resolve", lambda *_: [PUBLIC, "10.0.0.5"])
    with pytest.raises(SourceError, match="not a public address"):
        safety.fetch("https://shop.test/")
    assert not respx.calls


@pytest.mark.parametrize("url", ["http://127.1/", "http://2130706433/", "http://0x7f.1/", "http://[::1]/"])
def test_odd_spellings_of_loopback_are_refused(url, monkeypatch):
    monkeypatch.undo()  # the real resolver: literal addresses need no network
    with pytest.raises(SourceError):
        safety.fetch(url)


@respx.mock
def test_connection_goes_to_the_address_that_was_checked(monkeypatch):
    """The name is looked up once. A server that answers differently the second time gains nothing."""
    answers = iter([[PUBLIC], ["127.0.0.1"]])
    monkeypatch.setattr(safety, "_resolve", lambda *_: next(answers))
    route = respx.get(f"https://{PUBLIC}/item?a=1").mock(return_value=httpx.Response(200, text="ok"))
    page = safety.fetch("https://shop.test/item?a=1")
    request = route.calls[0].request
    assert request.headers["host"] == "shop.test"
    assert request.extensions["sni_hostname"] == "shop.test"
    assert (page.url, page.body, next(answers)) == ("https://shop.test/item?a=1", b"ok", ["127.0.0.1"])


@respx.mock
def test_ipv6_answer_is_pinned_too(monkeypatch):
    monkeypatch.setattr(safety, "_resolve", lambda *_: ["2606:4700::1111"])
    route = respx.get("https://[2606:4700::1111]/").mock(return_value=httpx.Response(200, text="ok"))
    safety.fetch("https://shop.test/")
    assert route.called


@respx.mock
def test_redirects_are_checked_again(monkeypatch):
    where = {"shop.test": [PUBLIC], "inside.test": ["192.168.0.1"]}
    monkeypatch.setattr(safety, "_resolve", lambda host, _: where[host])
    respx.get(f"https://{PUBLIC}/").mock(
        return_value=httpx.Response(302, headers={"Location": "http://inside.test/admin"})
    )
    with pytest.raises(SourceError, match="not a public address"):
        safety.fetch("https://shop.test/")
    assert respx.calls.call_count == 1


@respx.mock
def test_relative_redirect_keeps_the_name_and_runs_the_check_on_each_hop():
    respx.get(f"https://{PUBLIC}/a").mock(return_value=httpx.Response(301, headers={"Location": "/b"}))
    respx.get(f"https://{PUBLIC}/b").mock(return_value=httpx.Response(200, text="end"))
    asked = []
    assert safety.fetch("https://shop.test/a", before=asked.append).url == "https://shop.test/b"
    assert asked == ["https://shop.test/a", "https://shop.test/b"]


@respx.mock
def test_redirect_loop_ends():
    route = respx.get(f"https://{PUBLIC}/").mock(return_value=httpx.Response(302, headers={"Location": "/"}))
    with pytest.raises(SourceError, match="redirect"):
        safety.fetch("https://shop.test/")
    assert route.call_count == safety.MAX_REDIRECTS + 1


@respx.mock
def test_reading_stops_at_the_limit():
    sent = []

    def endless():
        while True:
            sent.append(1)
            yield b"x" * 1000

    respx.get(f"https://{PUBLIC}/").mock(return_value=httpx.Response(200, content=endless()))
    with pytest.raises(SourceError, match="too large"):
        safety.fetch("https://shop.test/", max_bytes=10_000)
    assert len(sent) < 20


@respx.mock
def test_limit_counts_unpacked_bytes_and_odd_packing_is_refused():
    packed = gzip.compress(b"x" * 100_000)
    route = respx.get(f"https://{PUBLIC}/")
    route.mock(return_value=httpx.Response(200, content=packed, headers={"Content-Encoding": "gzip"}))
    with pytest.raises(SourceError, match="too large"):
        safety.fetch("https://shop.test/", max_bytes=10_000)
    route.mock(
        return_value=httpx.Response(
            200, stream=httpx.ByteStream(b"x"), headers={"Content-Encoding": "gzip, gzip"}
        )
    )
    with pytest.raises(SourceError, match="packed"):
        safety.fetch("https://shop.test/")


@respx.mock
def test_slow_page_is_given_up(monkeypatch):
    clock = iter(range(0, 100_000, 30))
    monkeypatch.setattr(safety, "_now", lambda: next(clock))
    respx.get(f"https://{PUBLIC}/").mock(
        return_value=httpx.Response(200, content=(b"x" for _ in range(1000)))
    )
    with pytest.raises(SourceError, match="too slow"):
        safety.fetch("https://shop.test/")


@respx.mock
def test_refusal_is_final_but_a_busy_server_is_retried():
    route = respx.get(f"https://{PUBLIC}/")
    route.mock(return_value=httpx.Response(403))
    with pytest.raises(SourceError, match="refused"):
        safety.fetch("https://shop.test/")
    assert route.call_count == 1
    route.mock(side_effect=[httpx.Response(503), httpx.ConnectError("x"), httpx.Response(200, text="ok")])
    assert safety.fetch("https://shop.test/").body == b"ok"


@respx.mock
def test_requests_to_one_host_are_spaced(monkeypatch):
    waits = []
    monkeypatch.setattr(safety, "_sleep", waits.append)
    respx.get(f"https://{PUBLIC}/").mock(return_value=httpx.Response(200, text="ok"))
    safety.fetch("https://paced.test/")
    safety.fetch("https://paced.test/", interval=5)
    assert len(waits) == 1 and 4 < waits[0] <= 5


# robots.txt


def rules(text: str = "", status: int = 200):
    return respx.get(f"https://{PUBLIC}/robots.txt").mock(return_value=httpx.Response(status, text=text))


@respx.mock
def test_robots_rules_are_obeyed_and_fetched_once():
    route = rules("User-agent: *\nDisallow: /reviews\nAllow: /reviews/open\nCrawl-delay: 4")
    assert robots.check("https://shop.test/item") == 4
    robots.check("https://shop.test/reviews/open/1")
    with pytest.raises(SourceError, match="robots.txt"):
        robots.check("https://shop.test/reviews/1?page=2")
    assert route.call_count == 1


@respx.mock
def test_rules_for_our_own_name_win():
    rules("User-agent: review-analytics\nDisallow: /\n\nUser-agent: *\nAllow: /")
    with pytest.raises(SourceError):
        robots.check("https://shop.test/item")


@respx.mock
@pytest.mark.parametrize(
    ("status", "allowed"), [(404, True), (410, True), (401, False), (403, False), (503, False)]
)
def test_missing_rules_allow_and_unreadable_rules_do_not(status, allowed):
    rules(status=status)
    if allowed:
        robots.check("https://shop.test/item")
    else:
        with pytest.raises(SourceError):
            robots.check("https://shop.test/item")


@respx.mock
def test_rules_are_read_again_after_a_day(monkeypatch):
    time = [0.0]
    monkeypatch.setattr(robots, "_now", lambda: time[0])
    route = rules("User-agent: *\nAllow: /")
    robots.check("https://shop.test/item")
    time[0] = robots.KEEP_SECONDS + 1
    robots.check("https://shop.test/item")
    assert route.call_count == 2


@respx.mock
def test_a_failed_read_is_not_kept():
    route = rules(status=503)
    with pytest.raises(SourceError):
        robots.check("https://shop.test/item")
    route.mock(return_value=httpx.Response(200, text="User-agent: *\nAllow: /"))
    robots.check("https://shop.test/item")
