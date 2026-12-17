"""Background jobs, queued in PostgreSQL."""

import logging

import procrastinate
from procrastinate.jobs import Status
from sqlalchemy import text

from saturn.config import settings
from saturn.db.models import Question, Run, TextCheck, now
from saturn.db.session import open_session
from saturn.scraping.fetcher import SourceError

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 3

app = procrastinate.App(connector=procrastinate.PsycopgConnector(conninfo=settings().libpq_url))


@app.task(queue="analysis")
def run_analysis(run_id: int) -> None:
    from saturn.jobs.pipeline import execute  # loads torch, which the API never needs

    with open_session() as session:
        run = session.get(Run, run_id)
        # "running" here means a worker died half-way. Every stage can be repeated.
        if run is None or run.status not in ("queued", "running"):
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


@app.task(queue="checks")
def answer_question(question_id: int) -> None:
    from saturn.understand.store import answer  # loads torch

    with open_session() as session:
        row = session.get(Question, question_id)
        if row is None:
            return
        try:
            row.result = answer(session, row.subject_id, row.text)
        except Exception:
            row.error = "The question could not be answered. See the worker log."
            raise
        finally:
            session.commit()


@app.periodic(cron="* * * * *")
@app.task(queue="checks", pass_context=False)
async def recover(timestamp: int) -> None:
    """Pick up jobs whose worker died, since a killed worker cannot report it."""
    for job in await app.job_manager.get_stalled_jobs():
        if job.attempts + 1 < MAX_ATTEMPTS:
            log.warning("Job %s lost its worker. Trying again.", job.id)
            await app.job_manager.retry_job(job)
        else:
            await app.job_manager.finish_job(job, Status.FAILED, delete_job=False)
    close_orphans()


CLOSE_RUNS = """
    UPDATE runs SET status = 'failed', finished_at = now(),
        error = 'The worker stopped before finishing. Start it again.'
    WHERE status IN ('queued', 'running') AND NOT EXISTS (
        SELECT FROM procrastinate_jobs job
        WHERE job.status IN ('todo', 'doing') AND (job.args ->> 'run_id')::bigint = runs.id
    )"""
CLOSE_CHECKS = """
    UPDATE text_checks SET error = 'The worker stopped before finishing. Try again.'
    WHERE result IS NULL AND error IS NULL AND NOT EXISTS (
        SELECT FROM procrastinate_jobs job
        WHERE job.status IN ('todo', 'doing') AND (job.args ->> 'check_id')::bigint = text_checks.id
    )"""
CLOSE_QUESTIONS = """
    UPDATE questions SET error = 'The worker stopped before finishing. Ask again.'
    WHERE result IS NULL AND error IS NULL AND NOT EXISTS (
        SELECT FROM procrastinate_jobs job
        WHERE job.status IN ('todo', 'doing') AND (job.args ->> 'question_id')::bigint = questions.id
    )"""


def close_orphans() -> None:
    """End runs and checks that no waiting or working job will ever finish."""
    with open_session() as session:
        session.execute(text(CLOSE_RUNS))
        session.execute(text(CLOSE_CHECKS))
        session.execute(text(CLOSE_QUESTIONS))
        session.commit()
