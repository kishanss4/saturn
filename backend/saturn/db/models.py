from datetime import UTC, date, datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_N_label)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True), dict: JSONB, list: JSONB}


class Subject(Base):
    """One product, on one source."""

    __tablename__ = "subjects"
    __table_args__ = (UniqueConstraint("source", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(Text)
    # "reviews", or "complaints" when the source only records problems.
    kind: Mapped[str] = mapped_column(String(16), default="reviews", server_default="reviews")
    # Totals the platform itself publishes, kept to compare with our sample.
    platform_totals: Mapped[dict] = mapped_column(default=dict)
    # Product-level trust findings: surges, clusters, what could not be checked.
    trust_summary: Mapped[dict] = mapped_column(default=dict)
    # "physical", "software" or "media": decides which hazards make sense.
    product_kind: Mapped[str] = mapped_column(String(16), default="physical", server_default="physical")
    safety_checked_at: Mapped[datetime | None]
    safety_error: Mapped[str | None] = mapped_column(Text)
    safety_unread: Mapped[int] = mapped_column(default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(default=now)


class Run(Base):
    """One collect-and-analyse pass. `updated_at` doubles as a heartbeat."""

    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    stage: Mapped[str] = mapped_column(String(32), default="queued")
    requested: Mapped[int]
    fetched: Mapped[int] = mapped_column(default=0)
    added: Mapped[int] = mapped_column(default=0)
    done: Mapped[int] = mapped_column(default=0)
    total: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    # Every review from this moment until the run started was collected.
    covered_from: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)
    finished_at: Mapped[datetime | None]

    subject: Mapped[Subject] = relationship()


class RawPage(Base):
    """A source response with reviewer ids already hashed, for replaying parsers."""

    __tablename__ = "raw_pages"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(Text)
    body_gz: Mapped[bytes] = mapped_column(LargeBinary)
    fetched_at: Mapped[datetime] = mapped_column(default=now)


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint("subject_id", "external_id"),
        Index("ix_reviews_subject_written", "subject_id", "written_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(255))
    author_hash: Mapped[str | None] = mapped_column(String(32), index=True)
    # 0 is the worst rating the source allows, 1 the best.
    rating: Mapped[float | None] = mapped_column(Float)
    title: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(32))
    written_at: Mapped[datetime | None]
    meta: Mapped[dict] = mapped_column(default=dict)
    collected_at: Mapped[datetime] = mapped_column(default=now)

    sentiment: Mapped["Sentiment | None"] = relationship(back_populates="review")
    trust: Mapped["Trust | None"] = relationship(back_populates="review")


class Sentiment(Base):
    __tablename__ = "sentiments"

    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"), primary_key=True)
    model: Mapped[str] = mapped_column(String(160))
    label: Mapped[str] = mapped_column(String(16), index=True)
    score: Mapped[float]  # -1 negative to 1 positive
    confidence: Mapped[float]

    review: Mapped[Review] = relationship(back_populates="sentiment")


class Trust(Base):
    __tablename__ = "trust"

    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"), primary_key=True)
    version: Mapped[str] = mapped_column(String(32))
    risk: Mapped[int] = mapped_column(Integer)  # 0 to 100
    tier: Mapped[str] = mapped_column(String(16), index=True)
    signals: Mapped[list] = mapped_column(default=list)
    ai_score: Mapped[float | None]  # null when the text was too short or unsupported
    cluster: Mapped[int | None]

    review: Mapped[Review] = relationship(back_populates="trust")


class HazardReport(Base):
    """The sentence in which one review reports physical harm, or a risk of it."""

    __tablename__ = "hazards"
    __table_args__ = (UniqueConstraint("review_id", "category"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"))
    category: Mapped[str] = mapped_column(String(16))
    sentence: Mapped[str] = mapped_column(Text)
    score: Mapped[float]
    version: Mapped[str] = mapped_column(String(32))


class OfficialRecord(Base):
    """A recall published by an authority."""

    __tablename__ = "official_records"
    __table_args__ = (UniqueConstraint("subject_id", "authority", "record_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"))
    authority: Mapped[str] = mapped_column(String(16))
    record_id: Mapped[str] = mapped_column(String(32))
    published: Mapped[date]
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    categories: Mapped[list]
    url: Mapped[str] = mapped_column(Text)
    match: Mapped[str] = mapped_column(String(16))
    component: Mapped[str | None] = mapped_column(Text)


class TextCheck(Base):
    """A single pasted text, checked by the worker."""

    __tablename__ = "text_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    result: Mapped[dict | None]
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=now)
