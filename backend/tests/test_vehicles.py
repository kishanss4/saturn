import json
from datetime import UTC, datetime

import httpx
import pytest
import respx

from saturn.scraping.fetcher import Fetcher, SourceError
from saturn.sources import vehicles
from saturn.sources.vehicles import API, Vehicles

MAKES = ["LAND", "LAND ROVER", "TESLA"]
MODELS = ["MODEL 3", "MODEL 3", "MODEL Y  5-SEAT", "MODEL S (ALL VARIANTS)"]
COMPLAINT = {
    "odiNumber": 11783693,
    "manufacturer": "Tesla, Inc.",
    "crash": True,
    "fire": False,
    "numberOfInjuries": 2,
    "numberOfDeaths": 0,
    "dateOfIncident": "12/08/2026",
    "dateComplaintFiled": "12/09/2026",
    "vin": "5YJ3E1EA6NF",
    "components": "ENGINE, AIR,STEERING",
    "summary": "Braked by itself. VIN 5YJ3E1EA6NF000001. Call (555) 010-4477 or mail a.b@mail.test\x00",
    "products": [],
}


def reply(results, status=200):
    body = {"count": len(results), "message": "Results returned successfully", "results": results}
    return httpx.Response(status, json=body)


@pytest.fixture(autouse=True)
def nhtsa():
    vehicles.forget()
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{API}/products/vehicle/makes", name="makes").mock(
            return_value=reply([{"make": m} for m in MAKES])
        )
        mock.get(f"{API}/products/vehicle/models", name="models").mock(
            return_value=reply([{"model": m} for m in MODELS])
        )
        mock.get(f"{API}/complaints/complaintsByVehicle", name="complaints").mock(
            return_value=reply([COMPLAINT])
        )
        yield mock


@pytest.fixture
def fetcher():
    with Fetcher(min_interval=0, sleep=lambda _: None) as fetcher:
        yield fetcher


def source():
    return Vehicles(sleep=lambda _: None)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("2022/TESLA/MODEL 3", "2022/TESLA/MODEL 3"),
        (" 2022/tesla/model 3 ", "2022/TESLA/MODEL 3"),
        ("https://www.nhtsa.gov/vehicle/2022/TESLA/MODEL%20Y%20%205-SEAT", "2022/TESLA/MODEL Y  5-SEAT"),
        ("https://www.nhtsa.gov/vehicle/2020/BMW/M%2FROADSTER", "2020/BMW/M/ROADSTER"),
        ("2022 Tesla Model 3", None),
        ("https://www.nhtsa.gov.evil.test/vehicle/2022/TESLA/MODEL%203", None),
        ("2064/READ ONLY/MEMORIES", None),
        ("620", None),
    ],
)
def test_match(query, expected):
    assert source().match(query) == expected


@pytest.mark.parametrize(
    ("query", "names"),
    [
        ("2022 tesla model y", ["2022 TESLA MODEL Y 5-SEAT"]),
        (
            "2022 Tesla",
            ["2022 TESLA MODEL 3", "2022 TESLA MODEL Y 5-SEAT", "2022 TESLA MODEL S (ALL VARIANTS)"],
        ),
        ("2022 Tesla Cybertruck", []),
        ("2022 Tessla Model 3", []),
        ("2022 land rover model 3", ["2022 LAND ROVER MODEL 3"]),
    ],
)
def test_search_uses_nhtsas_own_spelling(query, names, fetcher):
    assert [f.name for f in source().search(fetcher, query)] == names


def test_search_results_can_be_started_by_link_or_id(fetcher):
    for found in source().search(fetcher, "2022 tesla"):
        assert source().match(found.url) == source().match(found.external_id) == found.external_id


@pytest.mark.parametrize("query", ["portal 2", "2022", "2048 game", "1800 something"])
def test_other_searches_never_reach_nhtsa(query, fetcher, nhtsa):
    assert source().search(fetcher, query) == []
    assert not nhtsa.calls


def test_vehicle_lists_are_kept(fetcher, nhtsa):
    source().search(fetcher, "2022 tesla model 3")
    source().search(fetcher, "2022 tesla model y")
    assert nhtsa["makes"].call_count == nhtsa["models"].call_count == 1


def test_lookup_refuses_an_unknown_vehicle(fetcher):
    assert source().lookup(fetcher, "2022/TESLA/MODEL Y  5-SEAT").name == "2022 TESLA MODEL Y 5-SEAT"
    with pytest.raises(SourceError, match="no complaints"):
        source().lookup(fetcher, "2022/TESLA/MODEL 9")


def test_complaint_is_kept_without_vehicle_number_or_contact_details(fetcher):
    (page,) = source().pages(fetcher, "2022/TESLA/MODEL 3", 100)
    (review,) = page.reviews
    assert (review.external_id, review.rating, review.author_hash) == ("11783693", None, None)
    assert review.body.startswith("Braked by itself. VIN [vehicle number removed].")
    assert review.written_at == datetime(2026, 12, 9, tzinfo=UTC)
    assert review.meta == {
        "incident_date": "2026-12-08",
        "components": ["ENGINE, AIR", "STEERING"],
        "crash": True,
        "fire": False,
        "injuries": 2,
        "deaths": 0,
        "typed_by_staff": False,
    }
    for secret in ("5YJ3E1EA6NF", "010-4477", "mail.test", "\\u0000"):
        assert secret not in page.raw + review.body + json.dumps(review.meta)


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("COUNTERPRODUCTIVE", True),
        ("5yj3e1ea6nf000001", False),
        ("1234567890123456789", True),
        ("odometer 12,000 on 12/08/2026", True),
        ("555.010.4477", False),
    ],
)
def test_what_is_removed(text, kept):
    assert (vehicles.without_personal_details(text) == text) == kept


def test_newest_first_within_the_limit_and_repeats_dropped(fetcher, nhtsa):
    rows = [{**COMPLAINT, "odiNumber": n, "dateComplaintFiled": f"01/0{n}/2026"} for n in (1, 3, 2, 3)]
    nhtsa["complaints"].mock(return_value=reply(rows))
    (page,) = source().pages(fetcher, "2022/TESLA/MODEL 3", 2)
    assert [r.external_id for r in page.reviews] == ["3", "2"]
    assert page.note == "The newest 2 of 3 complaints were read."
    assert len(json.loads(page.raw)) == 2


def test_empty_answer_is_retried_then_reported(fetcher, nhtsa):
    route = nhtsa["complaints"]
    route.mock(side_effect=[reply([], 400), reply([]), reply([COMPLAINT])])
    assert len(list(source().pages(fetcher, "2022/TESLA/MODEL 3", 9))) == 1
    route.mock(side_effect=None, return_value=reply([], 400))
    with pytest.raises(SourceError, match="empty"):
        list(source().pages(fetcher, "2022/TESLA/MODEL 3", 9))


def test_unexpected_format_is_an_error(fetcher, nhtsa):
    nhtsa["complaints"].mock(return_value=httpx.Response(200, json={"hello": 1}))
    with pytest.raises(SourceError, match="unexpected format"):
        list(source().pages(fetcher, "2022/TESLA/MODEL 3", 9))


@pytest.mark.parametrize(
    ("summary", "staff"),
    [
        ("The contact owns a 2022 Tesla Model 3. The contact stated the brakes failed.", True),
        ("TL* THE CONTACT RENTED A 2012 FORD FOCUS.", True),
        ("I called the contact number and nobody answered.", False),
    ],
)
def test_complaints_typed_up_by_staff_are_marked(fetcher, nhtsa, summary, staff):
    nhtsa["complaints"].mock(return_value=reply([{**COMPLAINT, "summary": summary}]))
    (page,) = source().pages(fetcher, "2022/TESLA/MODEL 3", 9)
    assert page.reviews[0].meta["typed_by_staff"] is staff
