"""Reviews from a CSV or JSON file the user uploads."""

import csv
import hashlib
import io
import json
from pathlib import PurePath

from saturn.extract import embedded
from saturn.extract.candidates import Candidate, read_object, to_reviews
from saturn.scraping.fetcher import SourceError
from saturn.sources.base import Found, RawReview, clean

NOTHING = "No reviews were found in the file."


def read_file(filename: str, data: bytes) -> tuple[Found, list[RawReview]]:
    """The product is the file's content: two files called reviews.csv are two products."""
    path = PurePath(clean(filename))
    if not data.strip():
        raise SourceError("The file is empty.")
    text = _decode(data)
    kind = path.suffix.lower()
    if kind in (".json", ".jsonl", ".ndjson"):
        candidates = _from_json(text)
    elif kind in (".csv", ".tsv", ".txt"):
        candidates = _from_csv(text)
    else:
        raise SourceError("Upload a CSV or JSON file.")
    key = hashlib.sha256(data).hexdigest()[:32]
    reviews = to_reviews(candidates, site="file", product=key)
    if not reviews:
        raise SourceError(NOTHING)
    return Found(external_id=key, name=path.stem[:200] or "Uploaded file"), reviews


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _from_json(text: str) -> list[Candidate]:
    try:
        data = json.loads(text, strict=False)
    except RecursionError as error:
        raise SourceError("The file is nested too deeply to read.") from error
    except ValueError:
        try:
            data = [json.loads(line, strict=False) for line in text.splitlines() if line.strip()]
        except (ValueError, RecursionError) as error:
            raise SourceError("The file is not valid JSON.") from error
    if found := embedded.find([data]):
        return found
    # The user says these are reviews, so in a plain list the text alone is enough.
    return _rows(data) if isinstance(data, list) else []


def _from_csv(text: str) -> list[Candidate]:
    csv.field_size_limit(1024 * 1024)
    first_line = text.split("\n", 1)[0]
    delimiter = max(",;\t|", key=first_line.count)
    try:
        rows = csv.DictReader(io.StringIO(clean(text), newline=""), delimiter=delimiter)
        found, headings = _rows(rows), rows.fieldnames or []
    except csv.Error as error:
        raise SourceError(f"The CSV file could not be read ({error}).") from error
    if not found and read_object(dict.fromkeys(headings, "x")) is None:
        raise SourceError(
            f"No column looks like review text. Name one 'text'. Found: {', '.join(headings)[:200]}."
        )
    return found


def _rows(rows) -> list[Candidate]:
    return [found for row in rows if isinstance(row, dict) and (found := read_object(row))]
