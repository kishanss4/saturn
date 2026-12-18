"""Build the fixed Steam test set and the development set for comparing sentiment models.

    python research/sentiment_data.py fetch    download reviews into var/research/sentiment/raw (cached)
    python research/sentiment_data.py build    write dev.jsonl and test.jsonl and print what is in them

The label is the reviewer's thumbs up or down.

Test: 20 games that are neither in the database nor used for development, reviews written from
2026-06-01 to 2026-11-30, at most 40 per game and language, drawn at random from the newest 100 in each
of two windows. The reviews are newer than every candidate model's training data. Build it once and
never choose anything by looking at it.

Dev: the Steam reviews in the database (5 games, collected 2026-12-12), plus up to 100 reviews per game and
language of 15 other games, written from 2025-06-01 to 2026-05-31.

Reviews come from Valve's keyless review API, the same one the Steam source uses, one request at a time
with at least 1.2 s between requests. Its host's robots.txt disallows everything; the project treats it as
the official API (see CLAUDE.md), and the store's robots-allowed review page redirects automated clients.
"""

import hashlib
import json
import random
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import UTC, datetime

from saturn.config import ROOT
from saturn.scraping.fetcher import Fetcher
from saturn.sources.steam import REVIEWS, parse

HERE = ROOT / "var" / "research" / "sentiment"
RAW = HERE / "raw"

# Steam's language codes, grouped as people read them.
GROUPS = {
    "English": ["english"],
    "Russian": ["russian"],
    "Chinese": ["schinese"],
    "Chinese (Trad.)": ["tchinese"],
    "Spanish": ["spanish", "latam"],
    "Portuguese": ["brazilian", "portuguese"],
    "German": ["german"],
    "French": ["french"],
    "Korean": ["koreana"],
    "Turkish": ["turkish"],
    "Polish": ["polish"],
    "Japanese": ["japanese"],
    "Ukrainian": ["ukrainian"],
    "Italian": ["italian"],
}
GROUP_OF = {code: group for group, codes in GROUPS.items() for code in codes}

TEST_GAMES = {
    1623730: "Palworld",
    2358720: "Black Myth: Wukong",
    2246340: "Monster Hunter Wilds",
    2767030: "Marvel Rivals",
    1966720: "Lethal Company",
    990080: "Hogwarts Legacy",
    2622380: "Elden Ring Nightreign",
    1903340: "Clair Obscur: Expedition 33",
    1771300: "Kingdom Come: Deliverance II",
    3164500: "Schedule I",
    3241660: "R.E.P.O.",
    2807960: "Battlefield 6",
    1030300: "Hollow Knight: Silksong",
    1627720: "Lies of P",
    1643320: "S.T.A.L.K.E.R. 2",
    2694490: "Path of Exile 2",
    2073850: "The Finals",
    2456740: "inZOI",
    2507950: "Delta Force",
    3527290: "PEAK",
}
# The five games already in the database, then ten more. None is a test game.
DEV_GAMES = {
    620: "Portal 2",
    271590: "Grand Theft Auto V Legacy",
    413150: "Stardew Valley",
    275850: "No Man's Sky",
    553850: "HELLDIVERS 2",
    1599340: "Lost Ark",
    582660: "Black Desert",
    578080: "PUBG: Battlegrounds",
    261550: "Mount & Blade II: Bannerlord",
    236390: "War Thunder",
    1172470: "Apex Legends",
    1245620: "Elden Ring",
    739630: "Phasmophobia",
    892970: "Valheim",
    1172620: "Sea of Thieves",
}
DB_GAMES = [620, 271590, 413150, 275850, 553850]


def day(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp())


TEST_WINDOWS = [(day("2026-06-01"), day("2026-09-01")), (day("2026-09-01"), day("2026-12-01"))]
DEV_WINDOWS = [(day("2025-06-01"), day("2026-06-01"))]
TEST_CAP = 40  # per game and language group
EMPTY_RETRIES = 3


def page(fetcher: Fetcher, app: int, code: str, window: tuple[int, int]) -> list[dict]:
    """The newest 100 reviews in the window, or fewer if that is all there are."""
    path = RAW / f"{app}-{code}-{window[0]}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf8"))
    request = {
        "appid": app,
        "filter": 1,  # newest first
        "languages": [code],
        "purchase_type": 1,
        "filter_offtopic_activity": False,  # as the Steam source does
        "num_per_page": 100,
        "cursor": "*",
        "date_range_start": window[0],
        "date_range_end": window[1] - 1,
    }
    for attempt in range(EMPTY_RETRIES + 1):
        body = fetcher.get(REVIEWS, {"input_json": json.dumps(request)}).json()
        total = body.get("response", {}).get("query_summary", {}).get("total_reviews", 0)
        items = body.get("response", {}).get("reviews", [])
        if items or not total:
            break
        # Steam sometimes answers with nothing although reviews exist.
        if attempt == EMPTY_RETRIES:
            raise RuntimeError(f"Steam sent no reviews for app {app} in {code}, although it counts {total}.")
        time.sleep(2.0 ** (attempt + 1))
    raw = {str(r["recommendationid"]): r for r in items}
    found = []
    for review in parse(body, url="").reviews:
        item = raw[review.external_id]
        found.append(
            {
                "id": review.external_id,
                "app": app,
                "code": item.get("language") or code,
                "text": review.body,
                "up": int(item["voted_up"]),
                "created": item["timestamp_created"],
                "updated": item["timestamp_updated"],
            }
        )
    RAW.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"total": total, "reviews": found}, ensure_ascii=False), encoding="utf8")
    return json.loads(path.read_text(encoding="utf8"))


def fetch() -> None:
    jobs = [(app, code, w) for app in TEST_GAMES for code in GROUP_OF for w in TEST_WINDOWS]
    jobs += [(app, code, w) for app in DEV_GAMES for code in GROUP_OF for w in DEV_WINDOWS]
    failed = []
    with Fetcher(min_interval=1.2) as fetcher:
        for n, (app, code, window) in enumerate(jobs, 1):
            try:
                got = page(fetcher, app, code, window)
            except Exception as error:  # noqa: BLE001 - report and go on
                failed.append((app, code, window[0], str(error)))
                print(f"FAILED {app} {code}: {error}", flush=True)
                continue
            if n % 25 == 0 or n == len(jobs):
                print(
                    f"{n}/{len(jobs)} app {app} {code}: {len(got['reviews'])} of {got['total']}", flush=True
                )
    print(f"Failed requests: {len(failed)}")
    for item in failed:
        print("  ", item)


def units(text: str) -> int:
    """Rough length in words. Chinese and Japanese have no spaces, so 2 characters count as a word."""
    wide = sum(unicodedata.east_asian_width(c) == "W" and c.isalpha() for c in text)
    return len(text.split()) + wide // 2


def build() -> None:
    from saturn.db.models import Review, Subject
    from saturn.db.session import open_session
    from sqlalchemy import select

    def row(app, game, review_id, code, text, up, created, origin):
        return {
            "id": f"{app}-{review_id}",
            "app": app,
            "game": game,
            "group": GROUP_OF.get(code, "Other"),
            "code": code,
            "text": text,
            "label": up,
            "created": created,
            "units": units(text),
            "origin": origin,
        }

    # Test.
    test = []
    for app, game in TEST_GAMES.items():
        for group, codes in GROUPS.items():
            pool = {}
            for code in codes:
                for window in TEST_WINDOWS:
                    path = RAW / f"{app}-{code}-{window[0]}.json"
                    if not path.exists():
                        sys.exit(f"Missing {path.name}: run fetch first.")
                    for r in json.loads(path.read_text(encoding="utf8"))["reviews"]:
                        if r["text"].strip() and window[0] <= r["created"] < window[1]:
                            pool[r["id"]] = r
            keys = sorted(pool)
            seed = int(hashlib.sha256(f"{app}:{group}".encode()).hexdigest()[:8], 16)
            for key in sorted(random.Random(seed).sample(keys, min(TEST_CAP, len(keys)))):
                r = pool[key]
                test.append(row(app, game, key, r["code"], r["text"], r["up"], r["created"], "api"))

    # Development: the database first, then the fetched pool.
    dev, seen = [], set()
    with open_session() as session:
        query = (
            select(
                Subject.external_id,
                Subject.name,
                Review.external_id,
                Review.language,
                Review.body,
                Review.rating,
                Review.written_at,
            )
            .join(Review)
            .where(Subject.source == "steam")
            .order_by(Review.id)
        )
        for app, name, review_id, code, body, rating, written in session.execute(query):
            if not body.strip() or rating is None:
                continue
            app = int(app)
            seen.add((app, review_id))
            dev.append(
                row(
                    app,
                    DEV_GAMES.get(app, name),
                    review_id,
                    code or "",
                    body,
                    int(rating >= 0.5),
                    int(written.timestamp()),
                    "database",
                )
            )
    for app, game in DEV_GAMES.items():
        for code in GROUP_OF:
            for window in DEV_WINDOWS:
                path = RAW / f"{app}-{code}-{window[0]}.json"
                if not path.exists():
                    sys.exit(f"Missing {path.name}: run fetch first.")
                for r in json.loads(path.read_text(encoding="utf8"))["reviews"]:
                    if r["text"].strip() and (app, r["id"]) not in seen:
                        seen.add((app, r["id"]))
                        dev.append(
                            row(app, game, r["id"], r["code"], r["text"], r["up"], r["created"], "api")
                        )

    assert not {r["app"] for r in test} & {r["app"] for r in dev}, "a game is in both sets"

    # Not Steam: a look at other kinds of text (complaints, film reviews). Not used to choose anything.
    other = []
    with open_session() as session:
        query = (
            select(
                Subject.source,
                Subject.name,
                Review.id,
                Review.language,
                Review.title,
                Review.body,
                Review.rating,
            )
            .join(Review)
            .where(Subject.source != "steam")
            .order_by(Review.id)
        )
        for source, name, review_id, code, title, body, rating in session.execute(query):
            if body.strip():
                other.append(
                    {
                        "id": f"db-{review_id}",
                        "source": source,
                        "subject": name,
                        "code": code or "",
                        "text": body,
                        "rating": rating,
                        "label": None if rating is None else int(rating > 0.5),
                    }
                )
    (HERE / "other.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in other), "utf8"
    )
    print(
        f"other: {len(other)} reviews: "
        + ", ".join(f"{k} {v}" for k, v in Counter(r["source"] for r in other).items())
    )

    for name, rows in (("dev", dev), ("test", test)):
        path = HERE / f"{name}.jsonl"
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf8")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        print(f"\n{name}: {len(rows)} reviews, {len({r['app'] for r in rows})} games, sha256 {digest}")
        groups = Counter(r["group"] for r in rows)
        ups = defaultdict(int)
        for r in rows:
            ups[r["group"]] += r["label"]
        for group, n in groups.most_common():
            games = len({r["app"] for r in rows if r["group"] == group})
            print(f"  {group:16} {n:6}  thumbs down {1 - ups[group] / n:6.1%}  games {games}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    if command == "fetch":
        fetch()
    elif command == "build":
        build()
    else:
        sys.exit(__doc__)
