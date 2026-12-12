from saturn.sources.base import Source
from saturn.sources.steam import Steam

SOURCES: dict[str, Source] = {source.name: source for source in [Steam()]}


def match(query: str) -> tuple[Source, str] | None:
    for source in SOURCES.values():
        if external_id := source.match(query):
            return source, external_id
    return None
