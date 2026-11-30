"""baseline

Revision ID: 97c5a63859ca
Revises: 
Create Date: 2026-11-30 12:07:30.358027

"""
from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = '97c5a63859ca'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
