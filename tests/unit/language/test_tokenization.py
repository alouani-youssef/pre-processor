import pytest

from app.language.processing import SpacyTokenizer, normalize

MODELS = {"en": "en_core_web_md", "fr": "fr_core_news_md"}


@pytest.fixture(scope="module")
def tokenizer() -> SpacyTokenizer:
    return SpacyTokenizer(MODELS)


def test_reference_is_one_token_en(tokenizer: SpacyTokenizer) -> None:
    tokens = tokenizer.tokenize(normalize("Check in REF-33291 now"), "en")
    ref = next(t for t in tokens if t.text == "REF-33291")
    assert ref.shape == "XXX-dddd" and (ref.start, ref.end) == (9, 18)


def test_french_tokens(tokenizer: SpacyTokenizer) -> None:
    texts = [t.text for t in tokenizer.tokenize(normalize("l’adresse à 18h30"), "fr")]
    assert texts == ["l'", "adresse", "à", "18h30"]


def test_features(tokenizer: SpacyTokenizer) -> None:
    tokens = {t.text: t for t in tokenizer.tokenize(normalize("A Table for 4 !"), "en")}
    assert tokens["4"].like_num and tokens["4"].is_digit
    assert tokens["Table"].has_vector and tokens["Table"].lower == "table"
    assert (tokens["Table"].prefix, tokens["Table"].suffix) == ("Tab", "ble")
    assert tokens["!"].is_punct and not tokens["!"].is_alpha


def test_unknown_language(tokenizer: SpacyTokenizer) -> None:
    with pytest.raises(ValueError, match="no spaCy model for language 'es'"):
        tokenizer.tokenize(normalize("hola"), "es")


def test_model_loaded_once(tokenizer: SpacyTokenizer) -> None:
    tokenizer.tokenize(normalize("one"), "en")
    first = tokenizer.loaded("en")
    tokenizer.tokenize(normalize("two"), "en")
    assert tokenizer.loaded("en") is first
