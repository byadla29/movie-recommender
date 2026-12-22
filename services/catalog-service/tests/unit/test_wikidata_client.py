"""The polite SPARQL client, against a fake HTTP server (httpx.MockTransport). No network."""

import httpx
import pytest

from catalog_service.importing.wikidata.client import SparqlClient, WikidataError

OK = {"results": {"bindings": [{"film": {"type": "uri", "value": "http://x/Q1"}}]}}
CONTACT = "owner@example.invalid"


class FakeTime:
    """A clock that only moves when we 'sleep': retries are tested without waiting."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def clock(self) -> float:
        return self.now


def _client(
    responses: list[httpx.Response | Exception], fake: FakeTime, **options: float
) -> tuple[SparqlClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        reply = responses.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    client = SparqlClient(
        endpoint="https://wdqs.test/sparql",
        contact=CONTACT,
        transport=httpx.MockTransport(handler),
        sleep=fake.sleep,
        clock=fake.clock,
        **options,  # type: ignore[arg-type]
    )
    return client, seen


def test_identifies_itself_with_the_contact_and_returns_rows() -> None:
    client, seen = _client([httpx.Response(200, json=OK)], FakeTime())

    rows = client.query("SELECT ...")

    assert rows == [{"film": "http://x/Q1"}]
    agent = seen[0].headers["User-Agent"]
    assert agent.startswith("movie-recommender-learning-project/0.1 (owner@example.invalid)")
    assert seen[0].headers["Accept"] == "application/sparql-results+json"


def test_a_contact_is_required() -> None:
    with pytest.raises(ValueError, match="contact"):
        SparqlClient(endpoint="https://wdqs.test/sparql", contact="  ")


def test_queries_are_spaced_out() -> None:
    fake = FakeTime()
    client, _ = _client([httpx.Response(200, json=OK)] * 2, fake, min_interval_seconds=1.0)

    client.query("q1")
    client.query("q2")

    assert fake.sleeps == [1.0]  # waited before the 2nd query, not before the 1st


def test_slow_down_respects_retry_after() -> None:
    fake = FakeTime()
    client, seen = _client(
        [httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200, json=OK)],
        fake,
        min_interval_seconds=0.0,
    )

    assert client.query("q") == [{"film": "http://x/Q1"}]
    assert fake.sleeps == [7.0] and len(seen) == 2


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(503), httpx.Response(504), httpx.ConnectTimeout("slow")],
    ids=["503", "504", "timeout"],
)
def test_busy_service_or_network_problems_are_retried_with_growing_waits(
    failure: httpx.Response | Exception,
) -> None:
    fake = FakeTime()
    client, _ = _client(
        [failure, failure, httpx.Response(200, json=OK)], fake, min_interval_seconds=0.0
    )

    client.query("q")

    assert fake.sleeps == [2.0, 4.0]  # exponential backoff


def test_gives_up_after_the_last_attempt() -> None:
    fake = FakeTime()
    client, seen = _client(
        [httpx.Response(503)] * 3, fake, min_interval_seconds=0.0, max_attempts=3
    )

    with pytest.raises(WikidataError, match="gave up after 3 attempts: HTTP 503"):
        client.query("q")
    assert len(seen) == 3


@pytest.mark.parametrize(
    ("status", "message"),
    [(403, "WIKIDATA_CONTACT"), (400, "HTTP 400"), (500, "HTTP 500")],
)
def test_refusals_and_our_own_bugs_are_not_retried(status: int, message: str) -> None:
    client, seen = _client([httpx.Response(status)], FakeTime())

    with pytest.raises(WikidataError, match=message):
        client.query("q")
    assert len(seen) == 1


def test_errors_never_contain_the_contact() -> None:
    client, _ = _client([httpx.Response(403)], FakeTime())

    with pytest.raises(WikidataError) as caught:
        client.query("q")

    assert CONTACT not in str(caught.value)
