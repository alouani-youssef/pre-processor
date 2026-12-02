from app.documents import segment

POSTING = (
    "Who We Are\n\nFlosum builds software for enterprises.\n\nRequirements:\n\n"
    " * 5+ years of Node.js\n * TypeScript"
)


def test_headings_bullets_paragraphs() -> None:
    segments = segment(POSTING)
    assert [s.kind for s in segments] == ["heading", "paragraph", "heading", "bullet", "bullet"]
    bullets = [s for s in segments if s.kind == "bullet"]
    assert [b.text for b in bullets] == ["5+ years of Node.js", "TypeScript"]
    assert all(b.heading == "Requirements" for b in bullets)
    assert segments[1].heading == "Who We Are"


def test_offsets_are_exact_slices() -> None:
    text = POSTING + "\nA\r\n\t * B\n   \n   \nC."
    segments = segment(text)
    for s in segments:
        assert text[s.start : s.end] == s.text
        assert s.text and s.text == s.text.strip()
    assert [s.text for s in segments][-3:] == ["A", "B", "C."]


def test_long_paragraph_is_split() -> None:
    text = (
        "First sentence "
        + "x" * 130
        + ". Second sentence "
        + "y" * 130
        + ". Third sentence "
        + "z" * 130
        + "."
    )
    assert len(text) > 400
    segments = segment(text, max_chars=400)
    assert [s.kind for s in segments] == ["paragraph"] * 3
    for s in segments:
        assert text[s.start : s.end] == s.text


def test_numbered_bullets() -> None:
    segments = segment("1. Python\n2) SQL")
    assert [(s.kind, s.text) for s in segments] == [("bullet", "Python"), ("bullet", "SQL")]


def test_empty_text() -> None:
    assert segment("") == []
