from pathlib import Path

import pytest
import yaml

from app.language.processing import SpacyTokenizer, TextProcessor, normalize

REPO_ROOT = Path(__file__).resolve().parents[3]
MODELS = {"en": "en_core_web_md", "fr": "fr_core_news_md"}


@pytest.fixture(scope="module")
def processor() -> TextProcessor:
    return TextProcessor(SpacyTokenizer(MODELS))


def test_token_offsets_slice_original(processor: TextProcessor) -> None:
    text = "  C’est\tpour  4\npersonnes !!! REF-1 "
    result = processor.process(text, "fr")
    for tok in result.tokens:
        assert normalize(text[tok.start : tok.end]).text == tok.text, tok


def test_blank_text(processor: TextProcessor) -> None:
    result = processor.process(" \n ", "en")
    assert result.tokens == [] and result.normalized.text == ""


def test_collapsed_run_covers_original(processor: TextProcessor) -> None:
    result = processor.process("merci !!!", "fr")
    bang = result.tokens[-1]
    assert bang.text == "!" and (bang.start, bang.end) == (6, 9)


def test_original_unchanged(processor: TextProcessor) -> None:
    text = "L’adresse  ici"
    result = processor.process(text, "fr")
    assert result.original == text == "L’adresse  ici" and result.language == "fr"


def test_dataset_offsets_round_trip(processor: TextProcessor) -> None:
    for lang in ("en", "fr"):
        for split in ("train", "eval"):
            path = REPO_ROOT / f"uses_cases/reservation_management/{lang}/reservation_management_{split}.yaml"
            for example in yaml.safe_load(path.read_text())["dataset"]["examples"]:
                text = example["text"]
                result = processor.process(text, lang)
                assert result.tokens, example["id"]
                for tok in result.tokens:
                    assert 0 <= tok.start < tok.end <= len(text), (example["id"], tok)
                    assert normalize(text[tok.start : tok.end]).text == tok.text, (
                        example["id"],
                        tok,
                    )
