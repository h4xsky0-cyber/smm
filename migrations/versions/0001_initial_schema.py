"""Initial NEXORA SMM schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-30
"""
from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Single source of truth: SQLAlchemy model metadata. Subsequent changes must
    # be added as normal Alembic revisions (e.g. flask db migrate / flask db upgrade).
    import app.models  # noqa: F401
    from app.extensions import db
    db.metadata.create_all(bind=op.get_bind())


def downgrade():
    import app.models  # noqa: F401
    from app.extensions import db
    db.metadata.drop_all(bind=op.get_bind())
