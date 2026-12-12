"""Find reviews in the JSON that pages carry for their own scripts. No rules for any one site."""

import json
from collections import deque

from bs4 import BeautifulSoup

from saturn.extract.candidates import Candidate, read_object


def blobs(soup: BeautifulSoup) -> list:
    """Every piece of JSON in the page. JSON-LD comes first, as one list, because it states its scales."""
    linked, others = [], []
    for script in soup.find_all("script", type=lambda kind: kind and "json" in kind.lower()):
        try:
            data = json.loads(script.string or "", strict=False)
        except (ValueError, RecursionError):
            continue
        if "ld+json" in script["type"].lower():
            linked += data if isinstance(data, list) else [data]
        else:
            others.append(_unpack_nuxt(data) if "NUXT" in (script.get("id") or "") else data)
    return [linked, *others]


def find(data: list) -> list[Candidate]:
    """The best group of sibling objects: rated ones first, then the most different texts."""
    best, best_size = [], (False, 0)
    for blob in data:
        groups, stores = _walk(blob)

        def follow(value, stores=stores):
            if isinstance(value, dict) and isinstance(link := value.get("__ref"), str):
                return next((store[link] for store in stores if link in store), None)
            return value

        for group in groups:
            found = [c for item in group if (c := _read(item, follow))]
            size = (sum(c.rating is not None for c in found) * 2 > len(found), len({c.text for c in found}))
            if size > best_size:
                best, best_size = found, size
    return best


def _read(item: dict, follow) -> Candidate | None:
    # A GraphQL list wraps each entry as {"node": ...}, others as {"review": ...}.
    for entry in (item, item.get("node"), item.get("review")):
        if isinstance(entry, dict) and (found := read_object(entry, follow)):
            if found.rating is not None or found.date is not None:
                return found
    return None


def walk(data):
    """Every list and object once, without recursion: page data can be deep, and can loop."""
    seen, queue = set(), deque([data])
    while queue:
        value = queue.popleft()
        if not isinstance(value, dict | list) or id(value) in seen:
            continue
        seen.add(id(value))
        yield value
        queue.extend(value.values() if isinstance(value, dict) else value)


def _walk(data) -> tuple[list[list[dict]], list[dict]]:
    """Groups of sibling objects, and the dictionaries that `__ref` links point into."""
    groups, stores = [], []
    for value in walk(data):
        children = [c for c in (value.values() if isinstance(value, dict) else value) if isinstance(c, dict)]
        if children:
            groups.append(children)
        if isinstance(value, dict) and any("__typename" in c for c in children):
            stores.append(value)
    return groups, stores


def _unpack_nuxt(data):
    """Nuxt writes one flat list in which every value is a position in that list."""
    if not isinstance(data, list) or not data:
        return data
    # Empty containers first, then fill them, so that loops and any depth are fine.
    shells = [{} if isinstance(v, dict) else [] if isinstance(v, list) else v for v in data]

    def at(position):
        for _ in range(10):  # Ref, Reactive and the like wrap one value
            if type(position) is not int or not 0 <= position < len(data):
                return None
            value = data[position]
            if not (isinstance(value, list) and len(value) == 2 and isinstance(value[0], str)):
                return shells[position]
            if value[0] in ("Date", "BigInt"):
                return value[1]
            position = value[1]
        return None

    for shell, value in zip(shells, data, strict=True):
        if isinstance(value, dict):
            shell.update((key, at(position)) for key, position in value.items())
        elif isinstance(value, list):
            shell.extend(at(position) for position in value if type(position) is int)
    return at(0)
