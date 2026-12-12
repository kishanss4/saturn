import json
from datetime import date, datetime
from pathlib import Path

import httpx
import pytest
import respx

from saturn.safety import records
from saturn.safety.records import CPSC, NHTSA, for_product, for_vehicle
from saturn.safety.timeline import component_series
from saturn.scraping.fetcher import Fetcher

PAGES = Path(__file__).parent / "pages"
VEHICLE_PAGE = json.loads((PAGES / "recalls_nhtsa.json").read_text(encoding="utf8"))
PRODUCT_PAGE = json.loads((PAGES / "recalls_cpsc.json").read_text(encoding="utf8"))


@pytest.fixture
def fetcher():
    with Fetcher(min_interval=0, attempts=2, sleep=lambda _: None) as fetcher:
        yield fetcher


@respx.mock
def test_vehicle_recalls_are_read_with_day_first_dates(fetcher):
    respx.get(NHTSA).mock(return_value=httpx.Response(200, json=VEHICLE_PAGE))
    found = for_vehicle(fetcher, 2022, "Tesla", "Model 3")
    assert found.error is None
    belts, window, hood = found.records
    assert (belts.record_id, belts.published, belts.match) == ("22V045000", date(2022, 2, 1), "exact")
    assert window.component == "VISIBILITY"
    assert hood.categories == ["crash"]


@respx.mock
def test_risk_during_a_crash_is_not_a_crash_hazard(fetcher):
    respx.get(NHTSA).mock(return_value=httpx.Response(200, json=VEHICLE_PAGE))
    assert for_vehicle(fetcher, 2022, "Tesla", "Model 3").records[0].categories == ["injury"]


@respx.mock
def test_rows_for_another_vehicle_are_left_out(fetcher):
    other = json.loads(json.dumps(VEHICLE_PAGE))
    other["results"][0]["ModelYear"] = "2021"
    other["results"][1]["Model"] = "MODEL Y"
    respx.get(NHTSA).mock(return_value=httpx.Response(200, json=other))
    assert [r.record_id for r in for_vehicle(fetcher, 2022, "tesla", "model 3").records] == ["24V554000"]


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(503),
        # The live service gives this both for a misspelt model and for one without recalls.
        httpx.Response(400, json={"Count": 0, "Message": "Results returned successfully", "results": []}),
        httpx.Response(200, json={"Count": 0, "results": []}),
        httpx.Response(200, json={"message": "changed format"}),
        httpx.Response(200, json=["changed format"]),
        httpx.Response(200, json={"results": [{"Make": "TESLA", "Model": "MODEL 3", "ModelYear": "2022"}]}),
        httpx.Response(200, text="<html>maintenance</html>"),
    ],
)
@respx.mock
def test_vehicle_lookup_without_an_answer_is_could_not_check(fetcher, reply):
    respx.get(NHTSA).mock(return_value=reply)
    found = for_vehicle(fetcher, 2022, "Tesla", "Model 3")
    assert found.records == []
    assert found.error.startswith("Could not check")


@respx.mock
def test_product_needs_brand_and_another_word(fetcher):
    respx.get(CPSC).mock(return_value=httpx.Response(200, json=PRODUCT_PAGE))
    found = for_product(fetcher, "COSORI Pro II Air Fryer 5.8QT")
    assert found.error is None
    assert [r.record_id for r in found.records] == ["23130"]
    [recall] = found.records
    assert (recall.match, recall.published, recall.categories) == ("possible", date(2023, 2, 23), ["fire"])
    assert recall.title.startswith("Two Million COSORI")


@respx.mock
def test_same_brand_different_product_is_not_matched(fetcher):
    respx.get(CPSC).mock(return_value=httpx.Response(200, json=PRODUCT_PAGE))
    found = for_product(fetcher, "Cosori Digital Electric Kettle")
    assert (found.records, found.error) == ([], None)


@respx.mock
def test_same_product_type_different_brand_is_not_matched(fetcher):
    respx.get(CPSC).mock(return_value=httpx.Response(200, json=PRODUCT_PAGE))
    assert for_product(fetcher, "Philips Air Fryer XXL").records == []


@respx.mock
def test_model_number_in_the_description_counts(fetcher):
    respx.get(CPSC).mock(return_value=httpx.Response(200, json=PRODUCT_PAGE))
    assert [r.record_id for r in for_product(fetcher, "Gourmia GTF7530").records] == ["27069"]


@respx.mock
def test_half_failed_product_lookup_keeps_matches_and_says_so(fetcher):
    respx.get(CPSC, params__contains={"RecallTitle": "cosori"}).mock(
        return_value=httpx.Response(200, json=PRODUCT_PAGE)
    )
    respx.get(CPSC, params__contains={"ProductName": "cosori"}).mock(side_effect=httpx.ReadTimeout("slow"))
    found = for_product(fetcher, "Cosori Air Fryer")
    assert len(found.records) == 1
    assert found.error.startswith("Could not check")


@pytest.mark.parametrize("name", ["Gourmia", "Portable Charger 10000mAh", "", "  "])
def test_names_that_cannot_be_matched_are_could_not_check(fetcher, name):
    assert for_product(fetcher, name).error.startswith("Could not check")


def test_series_counts_complaints_before_each_recall():
    recall = records.Record(
        "NHTSA", "24V1", date(2024, 3, 10), "SEAT BELTS", "", ["injury"], "", "exact", "SEAT BELTS"
    )
    complaints = [
        (datetime(2024, 1, 5), ["SEAT BELTS", "STEERING"]),
        (datetime(2024, 3, 9), ["SEAT BELTS"]),
        (datetime(2024, 3, 10), ["SEAT BELTS"]),
        (datetime(2024, 3, 11), ["STEERING"]),
        (None, ["SEAT BELTS"]),
    ]
    [series] = component_series(complaints, [recall])
    assert series["months"] == [
        {"month": "2024-01", "count": 1},
        {"month": "2024-02", "count": 0},
        {"month": "2024-03", "count": 2},
    ]
    assert series["recalls"] == [{"record_id": "24V1", "published": "2024-03-10", "complaints_before": 2}]
    assert series["undated"] == 1


def test_component_names_with_a_comma_still_match():
    recall = records.Record(
        "NHTSA",
        "24V1",
        date(2024, 3, 10),
        "",
        "",
        [],
        "",
        "exact",
        records.component("SERVICE BRAKES, AIR:HOSE"),
    )
    [series] = component_series([(datetime(2024, 1, 5), ["SERVICE BRAKES", "AIR"])], [recall])
    assert series["component"] == "SERVICE BRAKES"
    assert series["recalls"][0]["complaints_before"] == 1
