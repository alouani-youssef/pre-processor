from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.classification.model import TextClassifier
from app.packaging import build_package
from app.persistence.db import Base
from app.registry import (
    RegistryError,
    get_active_deployment,
    list_versions,
    publish,
    register_package,
    rollback,
)
from app.use_cases.loader import load_use_case


def _make_artifacts(root: Path) -> None:
    for lang in ("en", "fr"):
        clf = TextClassifier().fit(["book", "cancel"], ["reservation.create", "reservation.cancel"])
        for name in ("intent.joblib", "policy_topic.joblib", "feedback_rating.joblib"):
            clf.save(root / "classifiers" / lang / name)
        slot_dir = root / "slots" / lang / "model"
        slot_dir.mkdir(parents=True, exist_ok=True)
        (slot_dir / "meta.json").write_text("{}\n", encoding="utf-8")


@pytest.fixture
def session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s
    engine.dispose()


def test_register_publish_and_rollback(tmp_path: Path, session: Session) -> None:
    use_case = load_use_case(Path("uses_cases/reservation_management/def.yaml"))
    artifacts = tmp_path / "artifacts"
    packages = tmp_path / "packages"
    _make_artifacts(artifacts)

    pkg1, _ = build_package(
        version="1.0.0", use_case=use_case, artifacts_dir=artifacts, packages_dir=packages
    )
    pkg2, _ = build_package(
        version="1.1.0", use_case=use_case, artifacts_dir=artifacts, packages_dir=packages
    )

    mv1 = register_package(session, pkg1)
    assert register_package(session, pkg1).id == mv1.id  # idempotent
    mv2 = register_package(session, pkg2)
    assert len(list_versions(session, use_case.name)) == 2

    d1 = publish(session, use_case.name, "1.0.0")
    assert d1.model_version_id == mv1.id and d1.active is True

    d2 = publish(session, use_case.name, "1.1.0")
    assert d2.model_version_id == mv2.id and d2.previous_deployment_id == d1.id
    active = get_active_deployment(session, use_case.name)
    assert active is not None and active.id == d2.id

    d3 = rollback(session, use_case.name)
    assert d3.model_version_id == mv1.id and d3.previous_deployment_id == d2.id
    active = get_active_deployment(session, use_case.name)
    assert active is not None and active.model_version.version == "1.0.0"

    with pytest.raises(RegistryError, match="not registered"):
        publish(session, use_case.name, "9.9.9")
