import os

import pytest

# Set before saturn.config is read, so tests never touch a developer's data.
TEST_DATABASE = os.environ.get("TEST_DATABASE_URL")
os.environ["AUTHOR_HASH_KEY"] = "test-key"
os.environ["CAPTURE_TOKEN"] = "test-token"
os.environ["ALLOWED_HOSTS"] = '["testserver"]'
os.environ["DATABASE_URL"] = TEST_DATABASE or "postgresql+psycopg://unused:unused@127.0.0.1:1/unused"


@pytest.fixture(scope="session")
def migrated():
    if not TEST_DATABASE:
        pytest.skip("TEST_DATABASE_URL is not set")
    from saturn.cli import migrate

    migrate()


@pytest.fixture
def session(migrated):
    from sqlalchemy import text

    from saturn.db.models import Base
    from saturn.db.session import open_session

    with open_session() as session:
        names = ", ".join(table.name for table in Base.metadata.sorted_tables)
        session.execute(text(f"TRUNCATE {names}, procrastinate_jobs RESTART IDENTITY CASCADE"))
        session.commit()
        yield session


def fake_embed(texts: list[str], **_):
    """Texts that share words point the same way. Deterministic, and needs no model."""
    import re
    import zlib

    import numpy as np

    vectors = np.zeros((len(texts), 384), np.float32)
    for row, text in enumerate(texts):
        for word in re.findall(r"\w+", text.lower()):
            vectors[row, zlib.crc32(word.encode()) % 383] += 1
        vectors[row, 383] = 0.05  # so no vector is empty
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


@pytest.fixture(autouse=True)
def no_embedding_model(request, monkeypatch):
    """Only tests marked `model` may load the real embedding model."""
    if request.node.get_closest_marker("model") is None:
        from saturn.understand import embed

        monkeypatch.setattr(embed, "embed", fake_embed)
