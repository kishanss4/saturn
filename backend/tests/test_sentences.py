import pytest

from saturn.understand.sentences import LONGEST, MOST, split


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Great story. bad servers! Would I buy it again? yes", 4),
        ("这个产品很好。电池不行！还会买吗？会的", 4),
        ("बैटरी अच्छी है। कैमरा खराब है।", 2),
        ("هل هو جيد؟ نعم جيد جدا.", 2),
        ("No full stops here\nbut two lines", 2),
        ("Servers are down.The game is dead.", 2),
        # A dot does not always end a sentence.
        ("Patch 1.2 runs at 59.9 fps on my PC", 1),
        ("It beats other shooters, e.g. the last one, vs. the older ones", 1),
        ("1. Buy it", 1),
        ("The new changes are... terrible", 1),
        ("I waited... Nothing happened?!", 2),
    ],
)
def test_sentences_end_where_a_reader_would_end_them(body, expected):
    assert len(split(body)) == expected


def test_markup_links_and_decoration_are_removed():
    body = "[h1]Pros[/h1]\n[list][*]Good [b]battery[/b][/list]\n[url=https://x.com/a]my video[/url] https://y.com/b"
    assert split(body) == ["Pros", "Good battery", "my video"]
    assert split("~~~ Sound ~~~\n- great bass") == ["Sound", "great bass"]


def test_brackets_that_are_not_markup_stay():
    assert split("[Early access] runs badly [edit: fixed]") == ["[Early access] runs badly [edit: fixed]"]


@pytest.mark.parametrize(
    "body", ["", ".", "👍👍👍", "♥♥♥♥", "⣿⣿⣿⡿⠛\n⣿⠛⠿⣿⣿", "-----\n=====", "10/10", "___|o_o|___/\\___"]
)
def test_text_without_words_gives_nothing(body):
    assert split(body) == []


def test_only_the_ticked_lines_of_a_checklist_are_the_reviewers_words():
    body = "---{ Graphics }---\n☐ Beautiful\n☑ Decent\n☐ Awful\n---{ Price }---\n🔲 Cheap\n✅ Too expensive"
    assert split(body) == ["Graphics", "Decent", "Price", "Too expensive"]


def test_a_long_review_is_sampled_from_start_to_end():
    parts = split(" ".join(f"Sentence number {n}." for n in range(100)))
    assert len(parts) == MOST
    assert parts[0] == "Sentence number 0."
    assert parts[-1] == "Sentence number 99."


@pytest.mark.parametrize("word", ["word ", "word, ", "游戏很好玩，", "x"])
def test_text_without_full_stops_is_cut_into_readable_pieces(word):
    parts = split(word * 200)
    assert len(parts) > 1 or len(word * 200) <= LONGEST
    assert all(len(p) <= LONGEST for p in parts)


def test_short_reviews_in_any_script_are_kept():
    for body in (
        "good",
        "круто",
        "神作",
        "好",
        "FOR DEMOCRACY!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!",
        "เกมดีมาก",
        "बढ़िया",
    ):
        assert split(body) == [body]
