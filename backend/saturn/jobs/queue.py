"""Background jobs, queued in PostgreSQL."""

import logging
from datetime import timedelta

import procrastinate
from sqlalchemy import update

from saturn.config import settings
from saturn.db.models import Run, TextCheck, now
from saturn.db.session import open_session
from saturn.scraping.fetcher import SourceError

log = logging.getLogger(__name__)

app = procrastinate.App(connector=procrastinate.PsycopgConnector(conninfo=settings().libpq_url))


@app.task(queue="analysis")
def run_analysis(run_id: int) -> None:
    from saturn.jobs.pipeline import execute  # loads torch, which the API never needs

    with open_session() as session:
        run = session.get(Run, run_id)
        if run is None or run.status != "queued":
            return
        try:
            execute(session, run)
        except Exception as error:
            session.rollback()
            run = session.get(Run, run_id)
            run.status, run.finished_at = "failed", now()
            run.error = (
                str(error) if isinstance(error, SourceError) else "Analysis failed. See the worker log."
            )
            session.commit()
            if not isinstance(error, SourceError):
                raise


@app.task(queue="checks")
def run_text_check(check_id: int) -> None:
    from saturn.jobs.text_check import check

    with open_session() as session:
        row = session.get(TextCheck, check_id)
        if row is None:
            return
        try:
            row.result = check(row.text)
        except Exception:
            row.error = "The check failed. See the worker log."
            raise
        finally:
            session.commit()


@app.periodic(cron="* * * * *")
@app.task(queue="checks", pass_context=False)
def fail_abandoned_runs(timestamp: int) -> None:
    """A worker that is killed cannot report its own failure."""
    with open_session() as session:
        session.execute(
            update(Run)
            .where(Run.status == "running", Run.updated_at < now() - timedelta(minutes=15))
            .values(status="failed", error="The worker stopped before finishing.", finished_at=now())
        )
        session.commit()
