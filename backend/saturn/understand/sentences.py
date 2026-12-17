"""Split reviews into sentences, in any script."""

import re
import unicodedata

VERSION = "split-1"  # raise when the rules change, so stored sentences are split again
MOST = 12  # per review, so one very long review cannot dominate
LONGEST = 300  # characters; the embedding model reads about this much

TAGS = "h[1-6]|b|u|i|strike|spoiler|noparse|hr|list|olist|quote|code|table|tr|th|td|url|img"
MARKUP = re.compile(rf"\[/?(?:{TAGS})(?:=[^\]]*)?\]", re.I)
BLOCK = re.compile(r"\[\*\]|\[/?(?:h[1-6]|hr|list|olist|quote|tr|td|th|table)(?:=[^\]]*)?\]", re.I)
LINK = re.compile(r"(?:https?://|www\.)\S+", re.I)
UNTICKED = re.compile(r"^\W*[☐□⬜🔲🔳◻⬛]")
EDGES = re.compile(r"^\s*\d{1,2}[.)]\s+|^[^\w\"'“«¿¡(\[]+|[\s\-=~_*#|•{}<>:]+$")
ABBREVIATIONS = "".join(
    rf"(?<!\b{short}\.)" for short in (r"[^\W\d]", "vs", "[MD]r", "Mrs", "St", "etc", "approx")
)
END = re.compile(
    r"(?<=[。！？｡])(?![。！？｡」』”）)])"  # no space follows these
    rf"|(?<=[.!?…؟।॥۔]){ABBREVIATIONS}(?<!\.\.)\s+"
    r"|(?<=[^\W\d_]{2}[.!?])(?=[A-ZА-ЯЁ][^\W\d_A-ZА-ЯЁ])"  # "It broke.Then it died."
    r"|(?<=\.\.\.)\s+(?=[^\W\d_])(?![a-zа-яё])"  # a lower-case letter carries on after the dots
)
COMMA, SPACE = re.compile(r"[,;:]\s+|[，、；：]"), re.compile(r"\s+")
REPEAT = re.compile(r"([^\w\s])\1+")


def plain(text: str) -> str:
    """Without links and Steam markup."""
    return LINK.sub(" ", MARKUP.sub("", BLOCK.sub("\n", text)))


def split(text: str) -> list[str]:
    """The sentences of one review, at most MOST, taken evenly from start to end."""
    found = []
    for line in plain(text).splitlines():
        if UNTICKED.match(line):
            continue  # the option the reviewer did not choose
        for sentence in END.split(EDGES.sub("", " ".join(line.split()))):
            found.extend(piece for piece in _cut(sentence.strip()) if has_words(piece))
    if len(found) <= MOST:
        return found
    return [found[round(i * (len(found) - 1) / (MOST - 1))] for i in range(MOST)]


def has_words(text: str) -> bool:
    """False for emoji, scores, lines and text art."""
    visible = [c for c in REPEAT.sub(r"\1", text) if not c.isspace()]
    # Marks count: they are the vowels of Hindi, Thai and Arabic.
    letters = [c for c in visible if unicodedata.category(c)[0] in "LM"]
    # One letter says nothing, one Chinese character can be a word.
    return (len(letters) > 1 or any(c > "\u2e7f" for c in letters)) and len(letters) / len(visible) >= 0.4


def _cut(text: str) -> list[str]:
    pieces = []
    while len(text) > LONGEST:
        stops = (m.end() for pause in (COMMA, SPACE) for m in pause.finditer(text, LONGEST // 2, LONGEST))
        at = next(stops, LONGEST)
        pieces.append(text[:at].strip())
        text = text[at:].strip()
    return [*pieces, text]
