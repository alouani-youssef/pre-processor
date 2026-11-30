import pytest

from app.language.processing import normalize


def test_plain_text_identity() -> None:
    n = normalize("Book a table")
    assert (n.text, n.lowered, n.original) == ("Book a table", "book a table", "Book a table")
    assert n.spans == [(i, i + 1) for i in range(12)]


def test_whitespace_collapsed_and_stripped() -> None:
    n = normalize("  a \t\n b  ")
    assert n.text == "a b"
    assert n.spans == [(2, 3), (3, 7), (7, 8)]


def test_curly_quotes() -> None:
    assert normalize("l’adresse “ici”").text == 'l\'adresse "ici"'


def test_bang_runs_collapsed() -> None:
    n = normalize("merci !!!")
    assert n.text == "merci !"
    assert n.spans[-1] == (6, 9)


def test_question_runs_collapsed() -> None:
    assert normalize("vraiment ???").text == "vraiment ?"


def test_ellipsis_kept() -> None:
    assert normalize("bon...").text == "bon..."


def test_nfc_cluster_maps_to_both_chars() -> None:
    n = normalize("café ok")
    assert n.text == "café ok"
    assert n.spans[3] == (3, 5)
    assert n.to_original(0, 4) == (0, 5)


def test_lowered_same_length() -> None:
    n = normalize("İstanbul ÉTÉ")
    assert len(n.lowered) == len(n.text)
    assert n.lowered.endswith("été")


def test_to_original_bounds() -> None:
    n = normalize("abc")
    with pytest.raises(ValueError):
        n.to_original(2, 2)
    with pytest.raises(ValueError):
        n.to_original(0, 4)


def test_blank_normalizes_to_empty() -> None:
    n = normalize(" \n\t ")
    assert (n.text, n.lowered, n.spans) == ("", "", [])
