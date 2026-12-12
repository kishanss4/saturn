"""run coverage and notes, subject kind"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("subjects", sa.Column("kind", sa.String(16), nullable=False, server_default="reviews"))
    op.add_column("runs", sa.Column("note", sa.Text()))
    op.add_column("runs", sa.Column("covered_from", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("runs", "covered_from")
    op.drop_column("runs", "note")
    op.drop_column("subjects", "kind")
