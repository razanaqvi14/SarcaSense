from app.ml.preprocess_v2 import has_word, minimal_tokens


def test_minimal_tokens_keep_punctuation_and_apostrophes():
    assert minimal_tokens("Trump's tariffs hit farmers!") == ["trump", "'", "s", "tariffs", "hit", "farmers", "!"]


def test_unicode_normalised():
    # NFKC folds full-width letters
    assert minimal_tokens("ＡＢＣ no") == ["abc", "no"]


def test_has_word():
    assert not has_word(minimal_tokens("😊✨ !!"))
    assert has_word(minimal_tokens("50%"))
