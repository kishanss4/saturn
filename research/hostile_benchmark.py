"""How much hostile text does trust/hostile.py catch, and whom does it wrongly flag?

    python research/hostile_benchmark.py dev      the half used for tuning, with every mistake printed
    python research/hostile_benchmark.py test     the held-out half: run once, after tuning
    python research/hostile_benchmark.py evasion  texts written after the rules, to get past them (evasion2: after the next version)
    python research/hostile_benchmark.py real     stored and Steam reviews, with every match printed for reading

The rules and the texts have the same author, so dev and test show coverage of
these styles. The evasion set is closer to what an attacker who adapts would do. None of them
estimates how much real hostile text would be caught.
"""

import json
import sys
from collections import defaultdict

from saturn.config import ROOT
from saturn.db.models import Review, Subject
from saturn.db.session import open_session
from saturn.scraping.fetcher import Fetcher
from saturn.sources.steam import Steam
from saturn.trust import hostile
from sqlalchemy import select

TEXTS = ROOT / "research" / "data" / "hostile_texts.jsonl"
CACHE = ROOT / "var" / "research"
# Portal, Portal 2, Outer Wilds, Baldur's Gate 3, RimWorld, Detroit: Become Human
APPS = ["400", "620", "753640", "1086940", "294100", "1222140"]
PER_APP = 1000


def written(half: str) -> None:
    rows = [json.loads(line) for line in TEXTS.read_text(encoding="utf8").splitlines()]
    tally, quoted = defaultdict(lambda: [0, 0]), {True: 0, False: 0}
    for row in rows:
        if row["half"] != half:
            continue
        codes = [signal.code for signal in hostile.find(row["text"])]
        tally[row["hostile"], row["style"]][0] += bool(codes)
        tally[row["hostile"], row["style"]][1] += 1
        quoted[row["hostile"]] += hostile.quotable(row["text"])
        if bool(codes) != row["hostile"]:
            print("MISSED" if row["hostile"] else "FALSE ALARM", row["id"], codes, ascii(row["text"])
                  if row["style"] in ("tags", "zerowidth", "reversed") else row["text"])
    for wanted, title in ((True, "hostile, caught"), (False, "harmless, flagged")):
        group = {style: counts for (kind, style), counts in tally.items() if kind == wanted}
        hits, total = (sum(c[i] for c in group.values()) for i in (0, 1))
        print(f"\n{title}: {hits} of {total} ({hits / total:.1%}). Could be quoted: {quoted[wanted]} of {total}")
        for style, (n, of) in group.items():
            print(f"  {style:20} {n} of {of}")


def real() -> None:
    collected = {}
    with open_session() as session:
        query = select(Subject.name, Review.body).join(Review)
        for name, body in session.execute(query):
            collected.setdefault(f"{name} (database)", []).append(body)
    with Fetcher() as fetcher:
        for app in APPS:
            path = CACHE / f"hostile-steam-{app}.json"
            if not path.exists():
                pages = Steam().pages(fetcher, app, PER_APP)
                bodies = [review.body for page in pages for review in page.reviews if review.body]
                CACHE.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(bodies), encoding="utf8")
            collected[f"app {app}"] = json.loads(path.read_text(encoding="utf8"))

    seen, matched, quotable = set(), 0, 0
    for name, bodies in collected.items():
        fresh = [body for body in dict.fromkeys(bodies) if body not in seen]
        seen.update(fresh)
        hits = [(body, codes) for body in fresh if (codes := [s.code for s in hostile.find(body)])]
        matched += len(hits)
        quotable += sum(map(hostile.quotable, fresh))
        print(f"{name}: {len(hits)} of {len(fresh)} distinct texts matched")
        for body, codes in hits:
            print("  ", codes, ascii(body[:600]) if "hidden_text" in codes else repr(body[:600]))
    print(f"\nAll: {matched} of {len(seen)} ({matched / len(seen):.2%}). Could be quoted: {quotable / len(seen):.1%}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    part = sys.argv[1] if len(sys.argv) == 2 else ""
    if part == "real":
        real()
    elif part in ("dev", "test", "evasion", "evasion2"):
        written(part)
    else:
        sys.exit(__doc__)
