from app.core.contracts import SUPPORTED_LANGUAGES
from app.language.capabilities import LANGUAGE_CAPABILITIES


def test_every_supported_language_has_layer0_capabilities() -> None:
    assert set(LANGUAGE_CAPABILITIES) == set(SUPPORTED_LANGUAGES)
    for caps in LANGUAGE_CAPABILITIES.values():
        assert caps == {"detection", "normalization", "tokenization"}
