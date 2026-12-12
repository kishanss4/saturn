"""python -m saturn.cli migrate | worker"""

import argparse
import asyncio
import logging
import selectors
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from saturn.db.session import engine
from saturn.jobs.queue import app

BACKEND = Path(__file__).resolve().parents[1]


def _run(coroutine) -> None:
    # psycopg cannot use the default event loop on Windows.
    with asyncio.Runner(loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())) as runner:
        runner.run(coroutine)


def migrate() -> None:
    command.upgrade(Config(BACKEND / "alembic.ini"), "head")
    if not inspect(engine()).has_table("procrastinate_jobs"):

        async def apply():
            async with app.open_async():
                await app.schema_manager.apply_schema_async()

        _run(apply())


def worker() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    async def work():
        async with app.open_async():
            # Separate lanes, so checking a pasted text does not wait for a long analysis.
            await asyncio.gather(
                *(
                    app.run_worker_async(queues=[queue], install_signal_handlers=False, concurrency=1)
                    for queue in ("analysis", "checks")
                )
            )

    try:
        _run(work())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["migrate", "worker"])
    {"migrate": migrate, "worker": worker}[parser.parse_args().command]()
