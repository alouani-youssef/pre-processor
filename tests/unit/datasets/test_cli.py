from pathlib import Path
from typing import Any

import yaml

from app.datasets.__main__ import main

ROOT = Path(__file__).resolve().parents[3]


def test_validate_real_data_passes(capsys: Any) -> None:
    assert main(["validate"]) == 0
    out = capsys.readouterr().out
    assert "en train" in out and "0 errors" in out


def test_validate_fails_on_errors(tmp_path: Path, capsys: Any) -> None:
    src = ROOT / "use_cases/reservation/en/reservation_management_eval.yaml"
    data = yaml.safe_load(src.read_text())
    data["dataset"]["examples"][0]["intent"] = "reservation.fly"
    (tmp_path / "en").mkdir()
    (tmp_path / "en/reservation_management_eval.yaml").write_text(yaml.safe_dump(data))
    code = main(["validate", "--language", "en", "--split", "eval", "--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 1 and "unknown_intent" in out and "reservation.fly" in out


def test_report_shows_counts_and_shortfalls(capsys: Any) -> None:
    assert main(["report", "--language", "fr", "--split", "train"]) == 0
    out = capsys.readouterr().out
    assert "reservation.create" in out and "shortfalls" in out


def test_missing_file_is_an_error(tmp_path: Path, capsys: Any) -> None:
    (tmp_path / "en").mkdir()
    src = ROOT / "use_cases/reservation/en/reservation_management_train.yaml"
    (tmp_path / "/en/reservation_management_train.yaml").write_text(src.read_text())
    code = main(["validate", "--language", "en", "--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 1 and "reservation_management_eval.yaml" in out and "missing" in out


def test_empty_and_invalid_yaml_are_reported(tmp_path: Path, capsys: Any) -> None:
    (tmp_path / "en").mkdir()
    (tmp_path / "en/reservation_management_train.yaml").write_text("")
    (tmp_path / "en/reservation_management_eval.yaml").write_text("dataset: [unclosed")
    code = main(["validate", "--language", "en", "--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 1 and "invalid YAML" in out and "structure" in out
