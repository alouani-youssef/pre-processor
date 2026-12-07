from pathlib import Path

from app.documents import DictionaryEntry, DictionaryMatcher


def _matcher(
    *entries: tuple[str, list[str]], ambiguous: list[str] | None = None
) -> DictionaryMatcher:
    return DictionaryMatcher(
        [
            DictionaryEntry(
                code=code,
                aliases=aliases,
                ambiguous_aliases=[a for a in aliases if a in (ambiguous or [])],
            )
            for code, aliases in entries
        ]
    )


def _found(m: DictionaryMatcher, text: str) -> list[str]:
    return [x.code for x in m.match(text)]


def test_aliases_and_case() -> None:
    matches = _matcher(("nodejs", ["Node.js", "NodeJS"])).match("Node.js and nodejs.")
    assert [x.code for x in matches] == ["nodejs", "nodejs"]
    assert matches[1].text == "nodejs"
    assert (matches[0].start, matches[0].end) == (0, 7)


def test_boundaries() -> None:
    assert _found(_matcher(("go", ["Go"])), "We love Django") == []
    m = _matcher(("cpp", ["C++"]), ("csharp", ["C#"]), ("c", ["C"]))
    assert _found(m, "C++ and C#") == ["cpp", "csharp"]


def test_dotnet_and_slash() -> None:
    m = _matcher(("dotnet", [".NET"]), ("ci_cd", ["CI/CD"]))
    assert _found(m, ".NET and CI/CD") == ["dotnet", "ci_cd"]


def test_longest_wins() -> None:
    m = _matcher(("react", ["React"]), ("react_native", ["React Native"]))
    assert _found(m, "React Native apps") == ["react_native"]


def test_ambiguous_flag() -> None:
    (match,) = _matcher(("go", ["Go"]), ambiguous=["Go"]).match("Go services")
    assert match.ambiguous is True


def test_multiword_whitespace() -> None:
    (match,) = _matcher(("spring_boot", ["Spring Boot"])).match("Spring\n Boot apps")
    assert match.text == "Spring\n Boot"


def test_from_yaml(tmp_path: Path) -> None:
    path = tmp_path / "skills.yaml"
    path.write_text(
        "skills:\n  go:\n    aliases: [Go, Golang]\n    ambiguous_aliases: [Go]\n"
        "  sql:\n    aliases: [SQL]\n    ambiguous_aliases: []\n"
    )
    m = DictionaryMatcher.from_yaml(path, "skills")
    assert [(x.code, x.ambiguous) for x in m.match("Golang, Go and SQL")] == [
        ("go", False),
        ("go", True),
        ("sql", False),
    ]


def test_exact_case_flag() -> None:
    m = _matcher(("rest", ["REST"]))
    (upper,) = m.match("REST APIs")
    (lower,) = m.match("rest of it")
    assert upper.exact_case is True and lower.exact_case is False
