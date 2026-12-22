"""Run one import and record it in `import_runs`.

Transactions, in order:
1. Insert the import_runs row as 'running' and COMMIT, so the run is visible (and stays on
   record) even if the process crashes half-way.
2. Write ALL movies plus the run's final 'succeeded' status and counts in ONE transaction.
   All-or-nothing: if movie 17 of 30 fails, movies 1-16 are rolled back too, so the catalog
   is never left half-imported.
3. On failure: roll back step 2, then mark the run 'failed' in its own small transaction.
"""

import logging
import uuid
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from catalog_service.importing.records import MovieRecord
from catalog_service.importing.writer import Outcome, upsert_genres, upsert_movie
from catalog_service.models import ImportRun

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ImportSummary:
    run_id: uuid.UUID
    inserted: int
    updated: int
    skipped: int  # already up to date: nothing written


def import_movies(
    session: Session,
    *,
    source: str,
    license_note: str,
    as_of: datetime,
    records: Iterable[MovieRecord],
    genre_names: Mapping[str, str],
) -> ImportSummary:
    run = ImportRun(source=source, license_note=license_note)
    session.add(run)
    session.commit()  # step 1
    run_id = run.id

    try:
        upsert_genres(session, genre_names)
        counts = Counter(
            upsert_movie(session, source=source, record=record, as_of=as_of) for record in records
        )
        summary = ImportSummary(
            run_id=run_id,
            inserted=counts[Outcome.INSERTED],
            updated=counts[Outcome.UPDATED],
            skipped=counts[Outcome.UNCHANGED],
        )
        _finish(session, run_id, "succeeded", summary)
        session.commit()  # step 2: movies and the final status together
    except Exception:
        session.rollback()
        logger.exception("import failed", extra={"import_run_id": str(run_id), "source": source})
        _finish(session, run_id, "failed", None)
        session.commit()  # step 3
        raise

    logger.info(
        "import succeeded",
        extra={
            "import_run_id": str(run_id),
            "source": source,
            "inserted": summary.inserted,
            "updated": summary.updated,
            "skipped": summary.skipped,
        },
    )
    return summary


def _finish(
    session: Session, run_id: uuid.UUID, status: str, summary: ImportSummary | None
) -> None:
    counts = (
        {"inserted": summary.inserted, "updated": summary.updated, "skipped": summary.skipped}
        if summary
        else {}
    )
    # clock_timestamp() = the real time now. (now() would be the start of THIS transaction.)
    session.execute(
        update(ImportRun)
        .where(ImportRun.id == run_id)
        .values(status=status, finished_at=func.clock_timestamp(), **counts)
    )
