"""Asks catalog-service whether a movie exists: user-service's only call to another service.

Rules (docs/service-communication.md, row 9):
* Every attempt has a short timeout (0.5 s). A slow catalog must not hang a watchlist request.
* Retry once, and only when catalog might answer differently next time: a timeout, a lost
  connection or a 5xx. A 404 is a real answer ("no such movie"), so it is never retried.
  GET is safe to repeat: asking twice changes nothing.
* The whole check (both attempts) has a hard DEADLINE (1.5 s). Found in step 3.6: httpx's
  timeout starts only after the host name is resolved, and with catalog's container stopped
  Docker's DNS took 3-7 s to say "no such name", so one check took 10 s. The check therefore
  runs on a small worker pool and we stop waiting at the deadline, whatever it is stuck on.
* Anything we cannot interpret becomes CatalogUnavailable. The caller then refuses to add
  the movie (503) rather than storing an id nobody confirmed.
* The request ID goes along, so one user action can be followed through both services' logs.
"""

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as DeadlineExceeded
from functools import lru_cache
from typing import Annotated

import httpx
from fastapi import Depends

from user_service.request_context import REQUEST_ID_HEADER, request_id_var
from user_service.settings import get_settings

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2  # the first try + one retry
# At most this many checks run at once. During an outage stuck checks occupy these workers;
# further checks wait in line and still give up at their own deadline, so threads never pile up.
MAX_CONCURRENT_CHECKS = 4


class CatalogUnavailable(Exception):
    """Catalog did not give a usable answer (down, slow, 5xx, unexpected reply, unset URL)."""


class CatalogClient:
    def __init__(
        self,
        base_url: str | None,
        *,
        timeout_seconds: float = 0.5,
        deadline_seconds: float = 1.5,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._deadline = deadline_seconds
        self._http = (
            httpx.Client(base_url=base_url, timeout=timeout_seconds, transport=transport)
            if base_url
            else None
        )
        self._workers = ThreadPoolExecutor(
            max_workers=MAX_CONCURRENT_CHECKS, thread_name_prefix="catalog-check"
        )

    def movie_exists(self, movie_id: uuid.UUID) -> bool:
        """True = catalog has this movie; False = catalog says it does not (404).

        Raises CatalogUnavailable when there is no trustworthy answer within the deadline.
        """
        if self._http is None:
            raise CatalogUnavailable("catalog-service URL is not configured")
        # Read the request ID here: context variables do not follow work onto another thread.
        check = self._workers.submit(self._ask, self._http, movie_id, request_id_var.get())
        try:
            return check.result(timeout=self._deadline)
        except DeadlineExceeded:
            check.cancel()  # if it has not started yet, it never will
            logger.warning("catalog check missed its deadline", extra={"deadline": self._deadline})
            raise CatalogUnavailable(f"no answer within {self._deadline} s") from None

    @staticmethod
    def _ask(http: httpx.Client, movie_id: uuid.UUID, request_id: str | None) -> bool:
        headers = {REQUEST_ID_HEADER: request_id} if request_id else {}
        # movie_id is a UUID object, so the path cannot contain "/", "?" or "..".
        path = f"/v1/movies/{movie_id}"

        reason = ""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = http.get(path, headers=headers)
            except httpx.TransportError as exc:  # timeout, refused, reset, DNS...
                reason = type(exc).__name__
            else:
                if response.status_code == 200:
                    return True
                if response.status_code == 404:
                    return False
                if response.status_code < 500:  # 4xx other than 404: asking again won't help
                    raise CatalogUnavailable(f"catalog answered {response.status_code}")
                reason = f"catalog answered {response.status_code}"
            logger.warning("catalog check failed", extra={"attempt": attempt, "reason": reason})
        raise CatalogUnavailable(reason)


@lru_cache
def _client_from_settings() -> CatalogClient:
    settings = get_settings()
    # One client per process: it keeps connections to catalog open between requests.
    return CatalogClient(
        settings.catalog_service_url,
        timeout_seconds=settings.catalog_timeout_seconds,
        deadline_seconds=settings.catalog_deadline_seconds,
    )


def get_catalog_client() -> CatalogClient:
    """FastAPI dependency; tests replace it with a fake via app.dependency_overrides."""
    return _client_from_settings()


Catalog = Annotated[CatalogClient, Depends(get_catalog_client)]
