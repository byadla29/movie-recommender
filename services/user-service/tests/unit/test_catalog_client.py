"""The call to catalog-service, against a fake network (httpx.MockTransport). No catalog needed."""

import threading
import time
import uuid
from collections.abc import Callable

import httpx
import pytest

from user_service.catalog_client import (
    MAX_CONCURRENT_CHECKS,
    CatalogClient,
    CatalogUnavailable,
)
from user_service.request_context import request_id_var

MOVIE = uuid.UUID("0b6c1e5e-2f4a-4c1e-9d55-6a1f3e2b7c90")
Answer = Callable[[httpx.Request], httpx.Response]


class FakeCatalog:
    """Plays back one answer per call and remembers every request it got."""

    def __init__(self, *answers: Answer | int) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0)
        return httpx.Response(answer) if isinstance(answer, int) else answer(request)


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("too slow", request=request)


def _refused(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection refused", request=request)


def _client(fake: FakeCatalog) -> CatalogClient:
    return CatalogClient("http://catalog.test", transport=httpx.MockTransport(fake))


def test_existing_movie_is_confirmed_with_one_get() -> None:
    fake = FakeCatalog(200)

    assert _client(fake).movie_exists(MOVIE) is True
    [request] = fake.requests
    assert (request.method, request.url.path) == ("GET", f"/v1/movies/{MOVIE}")


def test_404_means_no_such_movie_and_is_not_retried() -> None:
    fake = FakeCatalog(404)

    assert _client(fake).movie_exists(MOVIE) is False
    assert len(fake.requests) == 1  # a real answer: asking again would not change it


@pytest.mark.parametrize("first_failure", [_timeout, _refused, 500, 502, 503])
def test_one_retry_after_a_failure_that_might_pass(first_failure: Answer | int) -> None:
    fake = FakeCatalog(first_failure, 200)

    assert _client(fake).movie_exists(MOVIE) is True
    assert len(fake.requests) == 2


def test_gives_up_after_two_failures() -> None:
    fake = FakeCatalog(_timeout, 503)

    with pytest.raises(CatalogUnavailable, match="503"):
        _client(fake).movie_exists(MOVIE)
    assert len(fake.requests) == 2  # never more than one retry


@pytest.mark.parametrize("status", [400, 401, 422, 429])
def test_other_4xx_is_unusable_and_not_retried(status: int) -> None:
    fake = FakeCatalog(status)

    with pytest.raises(CatalogUnavailable):
        _client(fake).movie_exists(MOVIE)
    assert len(fake.requests) == 1


def test_missing_url_fails_closed_without_any_request() -> None:
    with pytest.raises(CatalogUnavailable, match="not configured"):
        CatalogClient(None).movie_exists(MOVIE)


def test_request_id_is_forwarded() -> None:
    fake = FakeCatalog(200)
    token = request_id_var.set("req-42")
    try:
        _client(fake).movie_exists(MOVIE)
    finally:
        request_id_var.reset(token)

    assert fake.requests[0].headers["X-Request-ID"] == "req-42"


def test_real_timeout_setting_is_used() -> None:
    fake = FakeCatalog(200)
    client = CatalogClient(
        "http://catalog.test", timeout_seconds=0.5, transport=httpx.MockTransport(fake)
    )

    client.movie_exists(MOVIE)

    assert fake.requests[0].extensions["timeout"] == {
        "connect": 0.5,
        "read": 0.5,
        "write": 0.5,
        "pool": 0.5,
    }


class Hang:
    """A catalog call that blocks (like the slow DNS lookup found in step 3.6) until released."""

    def __init__(self) -> None:
        self.release = threading.Event()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.release.wait(timeout=10)
        return httpx.Response(200)


def test_a_hanging_call_still_gives_up_at_the_deadline() -> None:
    hang = Hang()
    client = CatalogClient(
        "http://catalog.test", deadline_seconds=0.2, transport=httpx.MockTransport(hang)
    )
    started = time.perf_counter()
    try:
        with pytest.raises(CatalogUnavailable, match=r"no answer within 0\.2 s"):
            client.movie_exists(MOVIE)
        assert time.perf_counter() - started < 1.0
    finally:
        hang.release.set()  # let the stuck worker finish


def test_when_every_worker_is_stuck_new_checks_still_answer_by_their_deadline() -> None:
    hang = Hang()
    client = CatalogClient(
        "http://catalog.test", deadline_seconds=0.2, transport=httpx.MockTransport(hang)
    )
    started = time.perf_counter()
    try:
        for _ in range(MAX_CONCURRENT_CHECKS + 2):  # more checks than workers
            with pytest.raises(CatalogUnavailable):
                client.movie_exists(MOVIE)
        # each check waited about one deadline (0.2 s), none waited for a stuck worker
        assert time.perf_counter() - started < (MAX_CONCURRENT_CHECKS + 2) * 0.2 + 1.0
    finally:
        hang.release.set()
