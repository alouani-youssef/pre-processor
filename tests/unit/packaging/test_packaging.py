from pathlib import Path

import pytest

from app.classification.model import TextClassifier
from app.packaging import PackageError, build_package, verify_package
from app.use_cases.loader import load_use_case


def _make_fake_artifacts(root: Path) -> None:
    for lang in ("en", "fr"):
        cls_dir = root / "classifiers" / lang
        clf = TextClassifier().fit(
            ["book table", "cancel booking"],
            ["reservation.create", "reservation.cancel"],
        )
        clf.save(cls_dir / "intent.joblib")
        clf.save(cls_dir / "policy_topic.joblib")
        clf.save(cls_dir / "feedback_rating.joblib")
        slot_dir = root / "slots" / lang / "model"
        slot_dir.mkdir(parents=True, exist_ok=True)
        (slot_dir / "meta.json").write_text('{"lang": "' + lang + '"}\n', encoding="utf-8")


def test_build_and_verify_package(tmp_path: Path) -> None:
    use_case = load_use_case(Path("uses_cases/reservation_management/def.yaml"))
    artifacts = tmp_path / "artifacts"
    packages = tmp_path / "packages"
    _make_fake_artifacts(artifacts)

    pkg_dir, manifest = build_package(
        version="1.0.0",
        use_case=use_case,
        artifacts_dir=artifacts,
        packages_dir=packages,
        evaluation={"recommended_thresholds": {"language": 0.8, "intent": 0.45, "slot": 0.4}},
    )
    assert manifest.version == "1.0.0"
    assert (pkg_dir / "ontology.json").is_file()
    assert (pkg_dir / "manifest.json").is_file()
    assert verify_package(pkg_dir) == manifest

    # Immutable: cannot overwrite an existing version
    with pytest.raises(PackageError, match="already exists"):
        build_package(
            version="1.0.0",
            use_case=use_case,
            artifacts_dir=artifacts,
            packages_dir=packages,
        )

    # Tamper detection: modifying any packaged file fails verification
    (pkg_dir / "metadata.json").write_text('{"tampered": true}\n', encoding="utf-8")
    with pytest.raises(PackageError, match="checksum mismatch"):
        verify_package(pkg_dir)
