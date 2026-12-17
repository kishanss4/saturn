import numpy as np
import pytest

from saturn.understand.themes import LEAST, Sentence, find, usable, words

BATTERY = [
    ("english", "The battery dies within hours"),
    ("english", "My battery drains far too quickly"),
    ("russian", "Батарея быстро садится на морозе"),
]
SCREEN = [
    ("english", "That screen scratches very easily"),
    ("english", "The screen is bright and sharp"),
    ("russian", "Мой экран яркий и чёткий"),
]
SUPPORT = [
    ("english", "The support team never answered"),
    ("english", "I wrote to support and waited weeks"),
    ("russian", "Мне поддержка не отвечает неделями"),
]


def corpus(*groups, each=10, seed=0):
    """Each group is a subject with its own direction, whatever the language."""
    rng = np.random.default_rng(seed)
    centres = np.linalg.qr(rng.normal(size=(384, len(groups))))[0].T
    sentences, vectors = [], []
    for centre, group in zip(centres, groups, strict=True):
        for language, text in group:
            for _ in range(each):
                number = len(sentences)
                sentences.append(Sentence(number, 0, text, f"a{number}", language, -0.5))
                vectors.append(centre + rng.normal(scale=0.02, size=384))
    vectors = np.array(vectors, np.float32)
    return sentences, vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def test_three_subjects_in_two_languages_come_back_as_three_themes():
    sentences, vectors = corpus(BATTERY, SCREEN, SUPPORT)
    found = find(sentences, vectors)
    assert len(found.themes) == 3
    assert {t.accounts for t in found.themes} == {30}
    for subject, word in enumerate(("battery", "screen", "support")):
        (label,) = set(found.labels[subject * 30 : subject * 30 + 30])
        assert word in found.themes[label].name.lower()
        assert found.themes[label].sentiment == pytest.approx(-0.5)


def test_one_account_cannot_make_a_theme():
    sentences, vectors = corpus(BATTERY, SCREEN, SUPPORT)
    for number in range(60, 90):
        sentences[number] = Sentence(number, 0, sentences[number].text, "same", "english", 0.0)
    found = find(sentences, vectors)
    assert len(found.themes) == 2
    assert set(found.labels[60:]) == {-1}


def test_reviews_without_an_account_count_once_each():
    sentences, vectors = corpus(BATTERY, SCREEN, SUPPORT)
    # Thirty sentences about support, but only LEAST - 1 reviews wrote them.
    for number, s in enumerate(sentences):
        review = 60 + number % (LEAST - 1) if number >= 60 else number
        sentences[number] = Sentence(review, number, s.text, None, s.language, 0.0)
    assert [t.accounts for t in find(sentences, vectors).themes] == [30, 30]


def test_the_same_reviews_give_the_same_themes_in_any_order():
    sentences, vectors = corpus(BATTERY, SCREEN, SUPPORT)
    order = np.random.default_rng(1).permutation(len(sentences))
    first, again = find(sentences, vectors), find([sentences[i] for i in order], vectors[order])
    assert first.themes == again.themes
    assert (first.labels[order] == again.labels).all()


def test_examples_are_three_different_texts_by_different_accounts():
    sentences, vectors = corpus(BATTERY, SCREEN, SUPPORT)
    texts = {(s.review_id, s.position): s.text for s in sentences}
    for theme in find(sentences, vectors).themes:
        assert len({texts[key] for key in theme.examples}) == 3


def test_function_words_never_name_a_theme_in_any_language():
    sentences, vectors = corpus(BATTERY, SCREEN, SUPPORT)
    used = {w for t in find(sentences, vectors).themes for w in t.words}
    assert not used & {"the", "my", "and", "to", "i", "и", "на", "не"}


def test_a_mostly_foreign_theme_is_not_named_after_that_languages_common_words():
    # Every Russian sentence is in one theme, so "очень" is rare elsewhere without saying anything.
    russian = [("russian", f"очень {word} сервер") for word in ("плохой", "слабый", "старый")]
    chat = [("russian", f"очень {word} чат") for word in ("плохой", "слабый", "старый")]
    sentences, vectors = corpus(BATTERY[:2], SCREEN[:2], russian, chat)
    names = [t.name.lower() for t in find(sentences, vectors).themes]
    assert not any("очень" in name for name in names)


def test_groups_with_the_same_name_become_one_theme():
    praise = [("english", "The battery lasts forever"), ("english", "Excellent battery capacity")]
    sentences, vectors = corpus(BATTERY, praise, SCREEN, SUPPORT)
    assert sum("battery" in t.name.lower() for t in find(sentences, vectors).themes) == 1


def test_groups_that_most_writers_name_alike_become_one_theme():
    """Every writer in both groups says "screen", even when another word leads one group's name."""
    pixels = [("english", "Pixels die on the screen"), ("english", "Dead pixels across the screen")]
    sentences, vectors = corpus(SCREEN[:2], pixels, BATTERY, SUPPORT)
    assert sum("screen" in t.words for t in find(sentences, vectors).themes) == 1


def test_a_merge_that_cannot_be_named_keeps_both_themes(monkeypatch):
    """Joining two named groups must never lose them both."""
    from saturn.understand import themes

    sentences, vectors = corpus(BATTERY, SCREEN, SUPPORT)
    naming = themes._name

    def no_name_for_unions(sentences, vocabulary, inside, product):
        if inside.sum() > 30:  # a union of two groups
            return "", [], "english", []
        return naming(sentences, vocabulary, inside, product)

    monkeypatch.setattr(themes, "_name", no_name_for_unions)
    monkeypatch.setattr(themes, "_overlap", lambda a, b: True)  # every pair looks alike
    assert sum(t.accounts for t in themes.find(sentences, vectors).themes) == 90


def test_a_small_product_is_not_cut_into_more_groups_than_it_can_fill():
    """A hundred sentences on two subjects, each in its writer's own words, make two themes."""
    rng = np.random.default_rng(1)
    sentences, vectors = [], []
    for centre, subject in zip(
        np.linalg.qr(rng.normal(size=(384, 2)))[0].T, ("battery", "screen"), strict=True
    ):
        for n in range(50):
            number = len(sentences)
            sentences.append(Sentence(number, 0, f"The {subject} was {n}", f"a{number}", "english"))
            vectors.append(centre + rng.normal(scale=0.08, size=384))
    vectors = np.array(vectors, np.float32)
    found = find(sentences, vectors / np.linalg.norm(vectors, axis=1, keepdims=True))
    assert sorted(t.name for t in found.themes) == ["Battery", "Screen"]
    assert (found.labels >= 0).mean() > 0.8


@pytest.mark.parametrize(("product", "word"), [("Portal 2", "portal"), ("Grand Theft Auto V", "gta")])
def test_the_products_own_name_is_not_a_theme(product, word):
    chatter = [("english", f"{word} belongs on every shelf"), ("english", f"Bought {word} yesterday")]
    sentences, vectors = corpus(chatter, BATTERY, SCREEN)
    names = " ".join(t.name.lower() for t in find(sentences, vectors, product).themes)
    assert "battery" in names and "screen" in names and word not in names


@pytest.mark.parametrize("count", [0, 1, 5])
def test_too_few_sentences_give_no_themes(count):
    sentences, vectors = corpus(BATTERY)
    found = find(sentences[:count], vectors[:count])
    assert found.themes == []
    assert list(found.labels) == [-1] * count


def test_identical_sentences_do_not_break_clustering():
    sentences, vectors = corpus([("english", "Good game")], each=50)
    assert len(find(sentences, np.repeat(vectors[:1], 50, axis=0)).themes) <= 1


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Anti-cheat doesn’t work!!", {"anti-cheat", "doesn't", "work"}),
        ("电池不行", {"电池", "池不", "不行"}),
        ("バッテリーが悪い", {"バッテリー"}),
        ("बैटरी अच्छी", {"बैटरी", "अच्छी"}),
        ("60 fps ♥♥♥♥", {"fps"}),
    ],
)
def test_words_are_found_in_scripts_with_and_without_spaces(text, expected):
    assert words(text) == expected


def test_copied_and_strongly_flagged_reviews_are_left_out():
    assert usable("clear", None) and usable("some", None)
    assert not usable("strong", None)
    assert not usable("some", 4)
