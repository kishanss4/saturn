"""Vehicle complaints filed with the US safety regulator, NHTSA. Public, no key."""

import json
import re
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from urllib.parse import quote, unquote

from saturn.scraping.fetcher import Fetcher, SourceError
from saturn.sources.base import Found, Page, RawReview, clean

API = "https://api.nhtsa.gov"
SITE = "https://www.nhtsa.gov/vehicle/"
TRIES = 3

VIN = re.compile(r"\b(?=[A-Z]*\d)[A-HJ-NPR-Z0-9]{17}\b", re.I | re.A)
PHONE = re.compile(r"(?<![\w-])(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}(?![\w-])", re.A)
EMAIL = re.compile(r"[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+", re.A)
BY_PHONE = re.compile(r"\W*(?:TL\W*)?the contact\b", re.I)

_lists: dict[tuple, list[str]] = {}  # NHTSA's makes and models, which change rarely


class Vehicles:
    name = "vehicles"
    label = "NHTSA vehicle complaints"
    kind = "complaints"
    continuous = False

    def __init__(self, sleep=time.sleep):
        self._sleep = sleep

    def match(self, query: str) -> str | None:
        query = query.strip()
        if query.startswith(SITE):
            query = unquote(query.removeprefix(SITE)).strip("/")
        year, make, model = [*query.split("/", 2), "", ""][:3]
        if not _is_year(year) or not make or not model or len(query) > 200:
            return None
        return query.upper()

    def lookup(self, fetcher: Fetcher, external_id: str) -> Found:
        year, make, model = external_id.split("/", 2)
        if make not in _makes(fetcher, year) or model not in _models(fetcher, year, make):
            raise SourceError(f"NHTSA lists no complaints for a {_name(external_id)}.")
        return _found(year, make, model)

    def search(self, fetcher: Fetcher, query: str) -> list[Found]:
        """For "2022 Tesla Model 3". Other searches cost no request."""
        year, _, rest = query.strip().partition(" ")
        rest = _plain(rest)
        if not _is_year(year) or not rest:
            return []
        makes = [m for m in _makes(fetcher, year) if f"{rest} ".startswith(f"{_plain(m)} ")]
        if not makes:
            return []
        make = max(makes, key=len)  # LAND ROVER, not LAND
        wanted = rest.removeprefix(_plain(make)).strip()
        return [_found(year, make, m) for m in _models(fetcher, year, make) if _plain(m).startswith(wanted)]

    def pages(self, fetcher: Fetcher, external_id: str, limit: int) -> Iterator[Page]:
        year, make, model = external_id.split("/", 2)
        params = {"make": make, "model": model, "modelYear": year}
        rows = self._complaints(fetcher, params, _name(external_id))
        unique = {str(row["odiNumber"]): row for row in rows}
        newest = sorted(
            unique.values(), key=lambda row: _date(row["dateComplaintFiled"]) or _NEVER, reverse=True
        )
        kept = [_review(row) for row in newest[:limit]]
        note = f"The newest {limit} of {len(unique)} complaints were read." if len(unique) > limit else None
        raw = [
            {"id": r.external_id, "filed": r.written_at and r.written_at.date(), "text": r.body, **r.meta}
            for r in kept
        ]
        yield Page(
            url=f"{API}/complaints/complaintsByVehicle?make={quote(make)}&model={quote(model)}&modelYear={year}",
            raw=json.dumps(raw, ensure_ascii=False, default=str),
            reviews=kept,
            note=note,
        )

    def _complaints(self, fetcher: Fetcher, params: dict, name: str) -> list[dict]:
        # `lookup` has seen this vehicle on NHTSA's own list, so an empty answer is a fault.
        for attempt in range(TRIES):
            if rows := _results(fetcher, "/complaints/complaintsByVehicle", params):
                return rows
            if attempt + 1 < TRIES:
                self._sleep(2.0**attempt)
        raise SourceError(f"NHTSA gave an empty answer {TRIES} times for a {name}. Try again later.")


def forget() -> None:
    _lists.clear()


def without_personal_details(text: str) -> str:
    """People type their vehicle number, phone and email into complaints. None of it is needed."""
    text = VIN.sub("[vehicle number removed]", clean(text))
    text = PHONE.sub("[phone number removed]", text)
    return EMAIL.sub("[email removed]", text).strip()


def _review(row: dict) -> RawReview:
    incident = _date(row.get("dateOfIncident"))
    body = without_personal_details(row.get("summary") or "")
    return RawReview(
        external_id=str(row["odiNumber"]),
        body=body,
        language="english",
        written_at=_date(row["dateComplaintFiled"]),
        meta={
            "incident_date": incident.date().isoformat() if incident else None,
            # A comma and a space belong to one name: "SERVICE BRAKES, AIR".
            "components": [c for c in re.split(r",(?! )", row.get("components") or "") if c],
            "crash": bool(row.get("crash")),
            "fire": bool(row.get("fire")),
            "injuries": row.get("numberOfInjuries") or 0,
            "deaths": row.get("numberOfDeaths") or 0,
            # Staff type up phone complaints in set phrases, so they all read alike.
            "typed_by_staff": bool(BY_PHONE.match(body)),
        },
    )


def _found(year: str, make: str, model: str) -> Found:
    external_id = f"{year}/{make}/{model}"
    return Found(
        external_id, _name(external_id), SITE + "/".join(quote(p, safe="") for p in (year, make, model))
    )


def _name(external_id: str) -> str:
    return " ".join(external_id.replace("/", " ", 2).split())


def _is_year(text: str) -> bool:
    return (
        bool(re.fullmatch(r"(?:19|20)\d\d", text, re.A)) and 1949 <= int(text) <= datetime.now(UTC).year + 2
    )


def _plain(text: str) -> str:
    return " ".join(text.upper().split())


_NEVER = datetime.min.replace(tzinfo=UTC)


def _date(text: str | None) -> datetime | None:
    try:
        return datetime.strptime(text or "", "%m/%d/%Y").replace(tzinfo=UTC)
    except ValueError:
        return None


def _makes(fetcher: Fetcher, year: str) -> list[str]:
    return _list(fetcher, "makes", "make", {"modelYear": year})


def _models(fetcher: Fetcher, year: str, make: str) -> list[str]:
    return _list(fetcher, "models", "model", {"modelYear": year, "make": make})


def _list(fetcher: Fetcher, path: str, field: str, params: dict) -> list[str]:
    key = (path, *params.values())
    if key not in _lists:
        rows = _results(fetcher, f"/products/vehicle/{path}", {**params, "issueType": "c"})
        names = list(dict.fromkeys(row[field] for row in rows))
        if not names:
            return []
        _lists[key] = names
    return _lists[key]


def _results(fetcher: Fetcher, path: str, params: dict) -> list[dict]:
    try:
        payload = fetcher.get(API + path, params).json()
    except SourceError as error:
        # NHTSA answers 400 with an empty list when it has nothing for a vehicle.
        if "HTTP 400" in str(error):
            return []
        raise
    except ValueError:
        payload = None
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise SourceError("NHTSA returned a reply in an unexpected format.")
    return payload["results"]
