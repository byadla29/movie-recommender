"""A polite client for the Wikidata Query Service (SPARQL over HTTP).

Politeness rules we follow (Wikimedia's User-Agent and query-service policies):
* Identify ourselves with a contact (email or URL) in the User-Agent; otherwise: HTTP 403.
* One query at a time, with a pause between queries.
* When told to slow down (429) or the service is busy (502/503/504), wait and retry a few
  times. Retry-After from the server wins; otherwise wait 2, 4, 8, 16 s ("exponential
  backoff"). Then give up with a clear error rather than hammering the service.
* A malformed query (400) is our bug: never retried.

The contact is a secret-ish personal detail: it is sent only in the header, never logged.
"""

import time
from collections.abc import Callable
from typing import Any

import httpx

RETRY_STATUSES = {429, 502, 503, 504}
CLIENT_NAME = "movie-recommender-learning-project/0.1"


class WikidataError(Exception):
    """The query service could not answer (after retries) or refused us."""


def user_agent(contact: str) -> str:
    return f"{CLIENT_NAME} ({contact}) python-httpx/{httpx.__version__}"


class SparqlClient:
    def __init__(
        self,
        *,
        endpoint: str,
        contact: str,
        min_interval_seconds: float = 1.0,
        max_attempts: int = 5,
        timeout_seconds: float = 75.0,  # the service itself stops queries at 60 s
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not contact.strip():
            raise ValueError("a contact (email or URL) is required by Wikimedia's policy")
        self._endpoint = endpoint
        self._min_interval = min_interval_seconds
        self._max_attempts = max_attempts
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None
        self.requests_sent = 0
        self._http = httpx.Client(
            headers={
                "User-Agent": user_agent(contact),
                "Accept": "application/sparql-results+json",
            },
            timeout=timeout_seconds,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "SparqlClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _wait_for_turn(self) -> None:
        if self._last_request is not None:
            remaining = self._min_interval - (self._clock() - self._last_request)
            if remaining > 0:
                self._sleep(remaining)
        self._last_request = self._clock()

    def query(self, sparql: str) -> list[dict[str, str]]:
        """Run a SELECT query; return rows as {variable: value} (missing OPTIONALs absent)."""
        for attempt in range(1, self._max_attempts + 1):
            self._wait_for_turn()
            self.requests_sent += 1
            try:
                response = self._http.post(self._endpoint, data={"query": sparql})
            except (httpx.TimeoutException, httpx.TransportError) as error:
                problem = f"network problem ({type(error).__name__})"
                wait = None
            else:
                if response.status_code == 200:
                    return _rows(response.json())
                if response.status_code == 403:
                    raise WikidataError(
                        "Wikidata refused the request (HTTP 403). Its User-Agent policy needs "
                        "a contact: set WIKIDATA_CONTACT to your email or a URL."
                    )
                if response.status_code not in RETRY_STATUSES:
                    raise WikidataError(f"query failed with HTTP {response.status_code}")
                problem = f"HTTP {response.status_code}"
                wait = _retry_after(response)
            if attempt == self._max_attempts:
                raise WikidataError(f"gave up after {attempt} attempts: {problem}")
            self._sleep(wait if wait is not None else min(2.0**attempt, 60.0))
        raise AssertionError("unreachable")  # pragma: no cover


def _retry_after(response: httpx.Response) -> float | None:
    """Seconds the server asked us to wait (only the plain-number form; capped at 5 min)."""
    value = response.headers.get("Retry-After", "")
    return min(float(value), 300.0) if value.isdigit() else None


def _rows(payload: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {name: cell["value"] for name, cell in binding.items()}
        for binding in payload["results"]["bindings"]
    ]
