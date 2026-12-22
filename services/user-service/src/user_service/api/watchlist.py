"""HTTP layer for the watchlist. Like every "/v1/me" route: the token's `sub` is the only
way to name a user, so nobody can read or change someone else's list.

Adding a movie is the one place user-service calls another service:

    1. Already saved?          -> 200, no catalog call (works even while catalog is down)
    2. List full?               -> 409
    3. Ask catalog: exists?     -> no: 404; no usable answer: 503 (nothing stored)
    4. Save it                  -> 201

The catalog call happens OUTSIDE any database transaction: we never keep a database
connection (or a row lock) waiting on the network.
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel

from user_service.api.deps import AUTH_ERRORS, DbSession
from user_service.auth import CurrentUser
from user_service.catalog_client import Catalog, CatalogUnavailable
from user_service.domain.watchlist import (
    MAX_CONTAINS_IDS,
    MAX_WATCHLIST_ITEMS,
    Position,
    decode_cursor,
    encode_cursor,
    parse_movie_ids,
)
from user_service.errors import problem_doc
from user_service.repositories import users
from user_service.repositories import watchlist as repo
from user_service.repositories.watchlist import StoredItem

router = APIRouter(prefix="/v1/me/watchlist", tags=["watchlist"])

CATALOG_RETRY_AFTER_SECONDS = "5"


class WatchlistItemResponse(BaseModel):
    movie_id: uuid.UUID
    added_at: datetime

    @classmethod
    def from_stored(cls, stored: StoredItem) -> "WatchlistItemResponse":
        return cls(movie_id=stored.movie_id, added_at=stored.added_at)


class WatchlistPage(BaseModel):
    items: list[WatchlistItemResponse]
    next_cursor: str | None


class WatchlistContains(BaseModel):
    movie_ids: list[uuid.UUID]  # the asked-for ids that ARE saved, in the order asked


def _full() -> HTTPException:
    return HTTPException(
        status_code=409, detail=f"Watchlist is full ({MAX_WATCHLIST_ITEMS} movies)"
    )


@router.get(
    "",
    response_model=WatchlistPage,
    summary="List my watchlist, newest first",
    description="Pass `next_cursor` back as `cursor` for the next page; null = last page.",
    responses={**AUTH_ERRORS, 422: problem_doc("Bad limit or cursor")},
)
def list_my_watchlist(
    user: CurrentUser,
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> WatchlistPage:
    after = decode_cursor(cursor) if cursor else None
    with session.begin():
        user_id = users.find_user_id(session, user.sub)  # reading never creates a user
        rows = (
            repo.list_page(session, user_id, limit=limit + 1, after=after)
            if user_id is not None
            else []
        )
    page, more = rows[:limit], len(rows) > limit  # one extra row = "there is a next page"
    last = page[-1] if page else None
    return WatchlistPage(
        items=[WatchlistItemResponse.from_stored(item) for item in page],
        next_cursor=(
            encode_cursor(Position(last.added_at, last.movie_id)) if more and last else None
        ),
    )


@router.get(
    "/contains",
    response_model=WatchlistContains,
    summary="Which of these movies are in my watchlist?",
    description=f"For saved badges on movie cards: 1 to {MAX_CONTAINS_IDS} comma-separated ids.",
    responses={**AUTH_ERRORS, 422: problem_doc("No ids, too many ids, or an id is not a UUID")},
)
def watchlist_contains(
    user: CurrentUser,
    session: DbSession,
    movie_ids: Annotated[str, Query(max_length=MAX_CONTAINS_IDS * 40)],
) -> WatchlistContains:
    asked = parse_movie_ids(movie_ids)
    with session.begin():
        user_id = users.find_user_id(session, user.sub)
        present = repo.present_ids(session, user_id, asked) if user_id is not None else set()
    return WatchlistContains(movie_ids=[movie_id for movie_id in asked if movie_id in present])


@router.put(
    "/{movie_id}",
    response_model=WatchlistItemResponse,
    status_code=201,
    summary="Add a movie to my watchlist",
    description=(
        "Idempotent: 201 when added, 200 when it was already there (keeps the first "
        "`added_at`). catalog-service confirms the movie exists before it is stored."
    ),
    responses={
        **AUTH_ERRORS,
        200: {"description": "Already in the watchlist", "model": WatchlistItemResponse},
        404: problem_doc("catalog-service has no such movie"),
        409: problem_doc(f"Watchlist is full ({MAX_WATCHLIST_ITEMS} movies)"),
        422: problem_doc("movie_id is not a UUID"),
        503: problem_doc(
            "Authentication or database unavailable, or the catalog could not confirm the "
            "movie (nothing was stored; retry later)"
        ),
    },
)
def add_to_my_watchlist(
    movie_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
    catalog: Catalog,
    response: Response,
) -> WatchlistItemResponse:
    with session.begin():
        user_id = users.find_user_id(session, user.sub)
        existing = repo.get_item(session, user_id, movie_id) if user_id else None
        count = repo.count_items(session, user_id) if user_id else 0
    if existing is not None:
        response.status_code = 200
        return WatchlistItemResponse.from_stored(existing)
    if count >= MAX_WATCHLIST_ITEMS:
        raise _full()

    try:
        exists = catalog.movie_exists(movie_id)
    except CatalogUnavailable:
        raise HTTPException(
            status_code=503,
            detail="Could not confirm the movie with the catalog; nothing was saved",
            headers={"Retry-After": CATALOG_RETRY_AFTER_SECONDS},
        ) from None
    if not exists:
        raise HTTPException(status_code=404, detail="No such movie in the catalog")

    with session.begin():  # check again under the lock: things may have changed meanwhile
        user_id = users.get_or_create_user_id(session, user.sub)
        repo.lock_user(session, user_id)
        existing = repo.get_item(session, user_id, movie_id)
        if existing is None and repo.count_items(session, user_id) >= MAX_WATCHLIST_ITEMS:
            raise _full()
        stored = existing or repo.add_item(session, user_id, movie_id)
    if existing is not None:
        response.status_code = 200
    return WatchlistItemResponse.from_stored(stored)


@router.delete(
    "/{movie_id}",
    status_code=204,
    response_class=Response,
    summary="Remove a movie from my watchlist",
    description="Idempotent: 204 whether or not it was there. Never calls the catalog.",
    responses={**AUTH_ERRORS, 422: problem_doc("movie_id is not a UUID")},
)
def remove_from_my_watchlist(
    movie_id: uuid.UUID, user: CurrentUser, session: DbSession
) -> Response:
    with session.begin():
        user_id = users.find_user_id(session, user.sub)
        if user_id is not None:
            repo.remove_item(session, user_id, movie_id)
    return Response(status_code=204)
