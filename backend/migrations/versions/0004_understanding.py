"""sentences, themes, questions and opinion changes; which detector scored each review"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "subjects", sa.Column("changes", postgresql.JSONB(), nullable=False, server_default="[]")
    )
    op.add_column("subjects", sa.Column("understood_at", sa.DateTime(timezone=True)))
    op.add_column("reviews", sa.Column("split_version", sa.String(64)))
    op.add_column("trust", sa.Column("ai_model", sa.String(160)))
    # Only one detector has ever been used, so earlier scores can be kept.
    op.execute(
        "UPDATE trust SET ai_model = 'fakespot-ai/roberta-base-ai-text-detection-v1' "
        "WHERE ai_score IS NOT NULL"
    )
    op.create_table(
        "themes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "subject_id", sa.Integer(), sa.ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("words", postgresql.JSONB(), nullable=False),
        sa.Column("accounts", sa.Integer(), nullable=False),
        sa.Column("sentiment", sa.Float()),
        sa.Column("examples", postgresql.JSONB(), nullable=False),
    )
    op.create_index("ix_themes_subject_id", "themes", ["subject_id"])
    op.create_table(
        "sentences",
        sa.Column(
            "review_id", sa.BigInteger(), sa.ForeignKey("reviews.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("sentiment", sa.Float()),
        sa.Column("vector", sa.LargeBinary(), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("theme_id", sa.Integer(), sa.ForeignKey("themes.id", ondelete="SET NULL")),
    )
    op.create_index("ix_sentences_theme_id", "sentences", ["theme_id"])
    op.create_table(
        "questions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "subject_id", sa.Integer(), sa.ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("result", postgresql.JSONB()),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_questions_subject_id", "questions", ["subject_id"])


def downgrade() -> None:
    op.drop_table("questions")
    op.drop_table("sentences")
    op.drop_table("themes")
    op.drop_column("trust", "ai_model")
    op.drop_column("reviews", "split_version")
    op.drop_column("subjects", "understood_at")
    op.drop_column("subjects", "changes")
