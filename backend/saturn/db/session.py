from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from saturn.config import settings


@lru_cache
def engine() -> Engine:
    return create_engine(
        settings().database_url, pool_pre_ping=True, connect_args={"options": "-c timezone=utc"}
    )


def open_session() -> Session:
    return Session(engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    with open_session() as session:
        yield session
