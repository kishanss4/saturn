"""Official recalls: NHTSA for vehicles, CPSC for other consumer products (both US).

A lookup without a usable answer says "Could not check". It never reads as "no recalls".
"""

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime

from saturn.safety.hazards import categories
from saturn.scraping.fetcher import Fetcher, SourceError

NHTSA = "https://api.nhtsa.gov/recalls/recallsByVehicle"
CPSC = "https://www.saferproducts.gov/RestWebServices/Recall"
EXACT, POSSIBLE = "exact", "possible"

# Words that many unrelated products of one brand share.
GENERIC = set(
    "the a an and or of for with in on to by from new pro plus max mini ultra series edition model version "
    "pack set kit inch size small medium large black white red blue green grey gray silver steel "
    "stainless digital electric electronic portable wireless smart automatic rechargeable cordless home "
    "kitchen premium "
    "recall recalls recalled due hazard hazards".split()
)
# "Risk of injury during a crash" is about injury; the product does not cause the crash.
CIRCUMSTANCE = re.compile(r"\b(?:during|in|in the event of) an? (?:crash|collision|accident)\b", re.I)


@dataclass(frozen=True)
class Record:
    authority: str
    record_id: str
    published: date
    title: str
    summary: str
    categories: list[str]
    url: str
    match: str
    component: str | None = None

    def as_dict(self) -> dict:
        return asdict(self) | {"published": self.published.isoformat()}


@dataclass
class Lookup:
    records: list[Record] = field(default_factory=list)
    error: str | None = None


def for_vehicle(fetcher: Fetcher, year: int, make: str, model: str) -> Lookup:
    wanted = (str(year), make.casefold(), model.casefold())

    def read(body: dict) -> list[Record]:
        rows = [
            _vehicle_recall(row)
            for row in body["results"]
            if (row["ModelYear"], row["Make"].casefold(), row["Model"].casefold()) == wanted
        ]
        if not rows:
            raise SourceError("NHTSA lists nothing under this exact name.")
        return rows

    params = {"make": make, "model": model, "modelYear": year}
    found = _ask(fetcher, NHTSA, params, read)
    if found.error:
        found.error += " The vehicle may have no recalls, or NHTSA may use another model name."
    return found


def for_product(fetcher: Fetcher, name: str, brand: str | None = None) -> Lookup:
    """Recalls naming the brand and a further distinctive word. The brand is the first word unless given."""
    brand = (brand or next(iter(name.split()), "")).casefold()
    brand_words = _words(brand)
    others = _words(name) - brand_words - GENERIC
    others = {word for word in others if len(word) > 2 and not word.isdigit()}
    if not brand_words - GENERIC or not others:
        return Lookup(error="Could not check CPSC recalls: that needs a brand and a product name.")

    def read(body: list) -> list[Record]:
        return [_product_recall(row) for row in body if _names_product(row, brand_words, others)]

    # A brand can be in the title only ("Best Buy Recalls Insignia...") or in the product name only.
    lookups = [
        _ask(fetcher, CPSC, {"format": "json", key: brand}, read) for key in ("RecallTitle", "ProductName")
    ]
    records = {record.record_id: record for lookup in lookups for record in lookup.records}
    return Lookup(
        sorted(records.values(), key=lambda r: r.published, reverse=True),
        next((lookup.error for lookup in lookups if lookup.error), None),
    )


def component(name: str) -> str:
    """The top level of an NHTSA component: "SERVICE BRAKES, AIR:HOSE" gives "SERVICE BRAKES"."""
    return re.split(r"[:,]", name)[0].strip().upper()


def _ask(fetcher: Fetcher, url: str, params: dict, read: Callable[..., list[Record]]) -> Lookup:
    authority = "NHTSA" if url == NHTSA else "CPSC"
    try:
        return Lookup(read(fetcher.get(url, params).json()))
    except SourceError as error:
        reason = str(error)
    except (ValueError, KeyError, TypeError, AttributeError):
        reason = "the reply was in an unexpected format."
    return Lookup(error=f"Could not check {authority} recalls: {reason}")


def _vehicle_recall(row: dict) -> Record:
    number = row["NHTSACampaignNumber"]
    return Record(
        authority="NHTSA",
        record_id=number,
        published=datetime.strptime(row["ReportReceivedDate"], "%d/%m/%Y").date(),
        title=row["Component"],
        summary=f"{row['Summary']} {row['Consequence']}",
        categories=categories(CIRCUMSTANCE.sub("", row["Consequence"])),
        url=f"https://www.nhtsa.gov/recalls?nhtsaId={number}",
        match=EXACT,
        component=component(row["Component"]),
    )


def _product_recall(row: dict) -> Record:
    hazards = " ".join(hazard["Name"] for hazard in row["Hazards"])
    return Record(
        authority="CPSC",
        record_id=row["RecallNumber"],
        published=datetime.fromisoformat(row["RecallDate"]).date(),
        title=row["Title"],
        summary=hazards,
        categories=categories(f"{row['Title']} {hazards}"),
        url=row["URL"],
        match=POSSIBLE,
    )


def _names_product(row: dict, brand: set[str], others: set[str]) -> bool:
    named = _words(" ".join([row["Title"], *(f"{p['Name']} {p['Model']}" for p in row["Products"])]))
    models = {word for word in _words(row["Description"]) if re.search(r"\d", word)}
    return brand <= named and bool(others & (named | models))


def _words(text: str) -> set[str]:
    """Lower-case words without a plural s, so "fryers" meets "fryer"."""
    return {re.sub(r"(?<=\w{3})(?<!s)s$", "", word) for word in re.findall(r"\w+", text.casefold())}
