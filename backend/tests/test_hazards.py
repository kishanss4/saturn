import pytest

from saturn.safety.hazards import MAX_WORDS, candidates, categories, find, sentences, unread
from saturn.trust.signals import Item


def yes(texts):
    return [0.99] * len(texts)


def no(texts):
    return [0.01] * len(texts)


def found(items, kind="physical", score=yes):
    return {(h.review_id, h.category) for h in find(items, kind, score)}


@pytest.mark.parametrize(
    ("sentence", "category"),
    [
        ("The charger caught fire overnight.", "fire"),
        ("It burned my hand badly", "fire"),
        ("I got an electric shock from the handle", "shock"),
        ("It shocked me when I touched the metal", "shock"),
        ("The blade slipped and I needed stitches", "injury"),
        ("My son started choking on a loose button", "choking"),
        ("Everyone who ate it got food poisoning", "poisoning"),
        ("Exhaust fumes enter the cabin", "poisoning"),
        ("The brakes suddenly failed on the highway", "crash"),
        ("I lost all control of the car", "crash"),
        ("The flashing triggered an epileptic seizure", "seizure"),
        ("THIS IS VERY DANGEROUS", "injury"),
    ],
)
def test_hazard_words_make_a_candidate(sentence, category):
    assert category in candidates(sentence)


@pytest.mark.parametrize("sentence", ["I hired a plumber", "Great shot, very firm", "Rashid liked it"])
def test_words_that_only_contain_a_hazard_word_do_not(sentence):
    assert candidates(sentence) == []


@pytest.mark.parametrize(
    "sentence", ["I was shocked at the price", "Front shocks were replaced", "What a shock"]
)
def test_surprise_and_car_parts_are_not_electric_shocks(sentence):
    assert "shock" not in candidates(sentence)


def test_the_word_hazard_names_no_category_of_its_own():
    assert categories("Recalled Due to Fire and Burn Hazards") == ["fire"]


def test_only_the_hazardous_sentence_is_kept():
    item = Item(7, "Works fine at first. Then it caught fire! Refund took weeks.")
    [hazard] = find([item], "physical", yes)
    assert (hazard.review_id, hazard.category, hazard.sentence) == (7, "fire", "Then it caught fire!")


def test_model_can_reject_a_candidate():
    assert found([Item(1, "This game is fire")], score=no) == set()


def test_best_sentence_per_review_and_category():
    item = Item(1, "Smoke came out. Flames came out.")
    [hazard] = find([item], "physical", lambda texts: [0.8, 0.9])
    assert hazard.sentence == "Flames came out."


@pytest.mark.parametrize("kind", ["software", "media"])
def test_software_and_media_keep_only_seizures(kind):
    items = [Item(1, "My gun caught fire and I died in the crash"), Item(2, "The strobe gave me a seizure")]
    assert found(items, kind) == {(2, "seizure")}


def test_form_flags_are_used_without_the_model():
    item = Item(1, "It stopped working on the road.", meta={"crash": True, "fire": False, "injuries": 2})
    assert found([item], score=no) == {(1, "crash"), (1, "injury")}


def test_model_is_not_loaded_when_there_is_nothing_to_check():
    def fail(_):
        raise AssertionError("scored")

    assert find([Item(1, "Lovely colour"), Item(2, "")], "physical", fail) == []


def test_unreadable_languages_are_counted_not_passed_as_safe():
    items = [
        Item(1, "It caught fire", language="english"),
        Item(2, "Se incendió en la cocina", language="spanish"),
        Item(3, "充电器着火了"),
    ]
    assert found(items) == {(1, "fire")}
    assert unread(items) == 2


def test_long_run_on_text_is_cut():
    parts = sentences("word " * 120 + "\nnext line")
    assert [len(p.split()) for p in parts] == [MAX_WORDS, MAX_WORDS, 20, 2]


def test_a_ticked_box_prefers_a_sentence_that_shows_harm():
    text = "The contact owned a car. The airbag tore the skin on both arms and it was unsafe."
    item = Item(1, text, language="english", meta={"injuries": 1})
    (better,) = find([item], "physical", lambda texts: [0.9] * len(texts))
    assert better.sentence.startswith("The airbag")
    (fallback,) = find([Item(1, "The contact owned a car.", meta={"injuries": 1})], "physical", list)
    assert (fallback.sentence, fallback.score) == ("The contact owned a car.", 0.0)
