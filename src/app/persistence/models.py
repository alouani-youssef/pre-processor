"""ORM models. Dataset versions are insert-only: a recorded row is never updated."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _now() -> datetime:
    return datetime.now(UTC)


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = (UniqueConstraint("name", "language", "split", name="uq_datasets_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    language: Mapped[str] = mapped_column(String(10))
    split: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    versions: Mapped[list["DatasetVersion"]] = relationship(back_populates="dataset")


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (
        # Explicit names: the naming convention would give both the same name.
        UniqueConstraint("dataset_id", "checksum", name="uq_dataset_versions_dataset_id"),
        UniqueConstraint("dataset_id", "version", name="uq_dataset_versions_version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"))
    version: Mapped[str] = mapped_column(String(50))
    checksum: Mapped[str] = mapped_column(String(64))
    example_count: Mapped[int]
    entity_schema_version: Mapped[int | None]
    report: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    dataset: Mapped[Dataset] = relationship(back_populates="versions")


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("use_case", "version", name="uq_model_versions_use_case"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    use_case: Mapped[str] = mapped_column(String(200))
    version: Mapped[str] = mapped_column(String(50))
    ontology_version: Mapped[int]
    package_path: Mapped[str] = mapped_column(String(500))
    checksum: Mapped[str] = mapped_column(String(64))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    evaluation_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    artifacts: Mapped[list["ModelArtifact"]] = relationship(
        back_populates="model_version", cascade="all, delete-orphan"
    )
    deployments: Mapped[list["Deployment"]] = relationship(back_populates="model_version")


class ModelArtifact(Base):
    __tablename__ = "model_artifacts"
    __table_args__ = (
        UniqueConstraint(
            "model_version_id", "relative_path", name="uq_model_artifacts_model_version_id"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    model_version_id: Mapped[int] = mapped_column(ForeignKey("model_versions.id"))
    relative_path: Mapped[str] = mapped_column(String(500))
    checksum: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    model_version: Mapped[ModelVersion] = relationship(back_populates="artifacts")


class Deployment(Base):
    __tablename__ = "deployments"

    id: Mapped[int] = mapped_column(primary_key=True)
    use_case: Mapped[str] = mapped_column(String(200))
    environment: Mapped[str] = mapped_column(String(50), default="default")
    model_version_id: Mapped[int] = mapped_column(ForeignKey("model_versions.id"))
    previous_deployment_id: Mapped[int | None] = mapped_column(
        ForeignKey("deployments.id"), nullable=True
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    deployed_by: Mapped[str] = mapped_column(String(100), default="cli")
    deployed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    model_version: Mapped[ModelVersion] = relationship(back_populates="deployments")
    previous_deployment: Mapped["Deployment | None"] = relationship(remote_side=[id])
