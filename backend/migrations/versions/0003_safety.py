"""hazard reports and official records"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "subjects", sa.Column("product_kind", sa.String(16), nullable=False, server_default="physical")
    )
    op.add_column("subjects", sa.Column("safety_checked_at", sa.DateTime(timezone=True)))
    op.add_column("subjects", sa.Column("safety_error", sa.Text()))
    op.add_column("subjects", sa.Column("safety_unread", sa.Integer(), nullable=False, server_default="0"))
    op.execute("UPDATE subjects SET product_kind = 'software' WHERE source = 'steam'")
    op.create_table(
        "hazards",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "review_id", sa.BigInteger(), sa.ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("sentence", sa.Text(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("version", sa.String(32), nullable=False),
        sa.UniqueConstraint("review_id", "category"),
    )
    op.create_table(
        "official_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "subject_id", sa.Integer(), sa.ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("authority", sa.String(16), nullable=False),
        sa.Column("record_id", sa.String(32), nullable=False),
        sa.Column("published", sa.Date(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("categories", postgresql.JSONB(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("match", sa.String(16), nullable=False),
        sa.Column("component", sa.Text()),
        sa.UniqueConstraint("subject_id", "authority", "record_id"),
    )


def downgrade() -> None:
    op.drop_table("official_records")
    op.drop_table("hazards")
    for name in ("safety_unread", "safety_error", "safety_checked_at", "product_kind"):
        op.drop_column("subjects", name)
