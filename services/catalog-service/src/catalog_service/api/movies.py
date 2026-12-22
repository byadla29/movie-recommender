"""Public catalog reads: movie details, batch-get, genres, languages.

No authentication: movie metadata isn't personal data (docs/service-communication.md).
Routes stay thin: validate the request shape, call the repository, shape the response.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from catalog_service.db import get_session
from catalog_service.domain.movies import (
    POSTER_SIZE_CARD,
    POSTER_SIZE_DETAILS,
    MovieData,
    pick_popularity,
    pick_rating,
    poster_url,
)
from catalog_service.domain.search import (
    InvalidCursor,
    Position,
    SearchFilters,
    Sort,
    decode_cursor,
    default_sort,
    encode_cursor,
)
from catalog_service.errors import problem_doc
from catalog_service.repositories import movies as repo
from catalog_service.repositories import search as search_repo
from catalog_service.settings import get_settings
from catalog_service.vocabulary import load_vocabulary

router = APIRouter(prefix="/v1", tags=["catalog"])
DbSession = Annotated[Session, Depends(get_session)]

MAX_BATCH = 100
MAX_PAGE = 100
VALIDATION_ERROR: dict[int | str, dict[str, Any]] = {422: problem_doc("Invalid request")}


class PopularityOut(BaseModel):
    value: float
    metric: str = Field(
        description="What kind of number: 'sitelinks' (Wikidata: Wikipedia language editions "
        "with an article on the film) or 'popularity' (provider score). Different kinds "
        "are not on one scale."
    )
    source: str = Field(description="Who measured it: 'wikidata', or 'fixture' (fictional)")
    as_of: datetime


class RatingOut(BaseModel):
    mean: float
    count: int
    source: str
    as_of: datetime


class MovieSummary(BaseModel):
    """What a movie card needs. Genre and language CODES; the frontend has the names."""

    id: uuid.UUID
    title: str
    original_title: str | None
    release_date: date | None = Field(description="Only when known to the exact day")
    release_year: int | None = Field(description="Set whenever the year is known")
    runtime_minutes: int | None
    original_language: str | None
    spoken_languages: list[str]
    genres: list[str]
    poster_url: str | None = Field(description="w342 image, or null when there is no poster")
    popularity: PopularityOut | None
    rating: RatingOut | None


class ReleaseOut(BaseModel):
    country: str
    release_date: date | None


class MovieDetails(MovieSummary):
    """Everything about one movie. `poster_url` is the larger w500 image here."""

    overview: str | None
    production_countries: list[str]
    releases: list[ReleaseOut]
    external_ids: dict[str, str] = Field(description="source -> id there, e.g. {'tmdb': '123'}")
    updated_at: datetime


class BatchGetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_BATCH)


class BatchGetResponse(BaseModel):
    items: list[MovieSummary] = Field(description="Found movies, in the order requested")
    missing: list[uuid.UUID] = Field(description="Requested ids that don't exist (any more)")


class GenreOut(BaseModel):
    slug: str
    name: str
    movie_count: int


class GenreList(BaseModel):
    items: list[GenreOut]


class LanguageOut(BaseModel):
    code: str
    name: str | None = Field(description="null if the code isn't in our vocabulary yet")
    native_name: str | None
    movie_count: int


class LanguageList(BaseModel):
    items: list[LanguageOut]


def _summary_fields(movie: MovieData, poster_size: str) -> dict[str, Any]:
    popularity, rating = pick_popularity(movie), pick_rating(movie)
    return {
        "id": movie.id,
        "title": movie.title,
        "original_title": movie.original_title,
        "release_date": movie.release_date,
        "release_year": movie.release_year,
        "runtime_minutes": movie.runtime_minutes,
        "original_language": movie.original_language,
        "spoken_languages": list(movie.spoken_languages),
        "genres": list(movie.genres),
        "poster_url": poster_url(get_settings().poster_base_url, poster_size, movie.poster_path),
        "popularity": PopularityOut(**vars(popularity)) if popularity else None,
        "rating": RatingOut(**vars(rating)) if rating else None,
    }


def to_summary(movie: MovieData) -> MovieSummary:
    return MovieSummary(**_summary_fields(movie, POSTER_SIZE_CARD))


def to_details(movie: MovieData) -> MovieDetails:
    return MovieDetails(
        **_summary_fields(movie, POSTER_SIZE_DETAILS),
        overview=movie.overview,
        production_countries=list(movie.production_countries),
        releases=[ReleaseOut(country=c, release_date=d) for c, d in movie.releases],
        external_ids=movie.external_ids,
        updated_at=movie.updated_at,
    )


def _known_genre(slug: str) -> str:
    if slug not in load_vocabulary().genre_names:
        raise ValueError("unknown genre code (see GET /v1/genres)")
    return slug


LanguageCode = Annotated[str, Field(pattern=r"^[a-z]{2,3}$")]
CountryCode = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
GenreCode = Annotated[str, AfterValidator(_known_genre)]
Year = Annotated[int, Field(ge=1870, le=2100)]


class SearchParams(BaseModel):
    """Query parameters of GET /v1/movies. Unknown parameters are rejected (typo safety)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    q: str | None = Field(None, min_length=1, max_length=100, description="Title search")
    genre: list[GenreCode] = Field([], max_length=10, description="Repeatable; any of them")
    language: list[LanguageCode] = Field([], max_length=10, description="Original language")
    country: list[CountryCode] = Field([], max_length=10, description="Released in")
    year_from: Year | None = None
    year_to: Year | None = None
    sort: Sort | None = Field(None, description="Default: relevance with q, else popularity")
    limit: int = Field(20, ge=1, le=MAX_PAGE)
    cursor: str | None = Field(None, max_length=500, description="next_cursor of the last page")

    @model_validator(mode="after")
    def _consistent(self) -> "SearchParams":
        if self.year_from and self.year_to and self.year_from > self.year_to:
            raise ValueError("year_from must not be after year_to")
        if self.sort is Sort.RELEVANCE and not self.q:
            raise ValueError("sort=relevance needs a search text (q)")
        return self

    def filters(self) -> SearchFilters:
        # Sorted + de-duplicated, so the same search always has the same cursor fingerprint.
        return SearchFilters(
            q=self.q,
            genres=tuple(sorted(set(self.genre))),
            languages=tuple(sorted(set(self.language))),
            countries=tuple(sorted(set(self.country))),
            year_from=self.year_from,
            year_to=self.year_to,
        )


class MovieList(BaseModel):
    items: list[MovieSummary]
    next_cursor: str | None = Field(description="Pass as ?cursor= for the next page; null = end")


@router.get(
    "/movies",
    response_model=MovieList,
    summary="Search and browse movies",
    description=(
        "Typo-tolerant title search (`q`) plus filters. Different filters combine with AND; "
        "repeated values of one filter with OR (`?language=te&language=hi`). Sorted "
        "best-first; ties broken by id. Pagination: pass `next_cursor` back as `cursor` "
        "with the same other parameters."
    ),
    responses=VALIDATION_ERROR,
)
def search_movies(params: Annotated[SearchParams, Query()], session: DbSession) -> MovieList:
    filters = params.filters()
    sort = params.sort or default_sort(filters)
    after = None
    if params.cursor:
        try:
            after = decode_cursor(params.cursor, filters, sort)
        except InvalidCursor as error:
            raise RequestValidationError(
                [{"loc": ("query", "cursor"), "msg": str(error), "type": "invalid_cursor"}]
            ) from None

    # Ask for one extra row: if it exists, there is a next page.
    rows = search_repo.search_page(session, filters, sort, params.limit + 1, after)
    page, has_more = rows[: params.limit], len(rows) > params.limit
    movies = repo.load_movies(session, [movie_id for movie_id, _ in page])
    next_cursor = None
    if has_more:
        last_id, last_key = page[-1]
        next_cursor = encode_cursor(Position(key=last_key, id=last_id), filters, sort)
    return MovieList(
        items=[to_summary(movies[movie_id]) for movie_id, _ in page if movie_id in movies],
        next_cursor=next_cursor,
    )


@router.get(
    "/movies/{movie_id}",
    response_model=MovieDetails,
    summary="One movie's details",
    responses={404: problem_doc("No such movie"), **VALIDATION_ERROR},
)
def get_movie(movie_id: uuid.UUID, session: DbSession) -> MovieDetails:
    movie = repo.load_movies(session, [movie_id]).get(movie_id)
    if movie is None:
        raise HTTPException(status_code=404, detail="Movie not found")
    return to_details(movie)


@router.post(
    "/movies/batch-get",
    response_model=BatchGetResponse,
    summary=f"Up to {MAX_BATCH} movies by id, in the requested order",
    description=(
        "A read, sent as POST only because 100 ids don't fit comfortably in a URL. "
        "Safe to retry. Duplicate ids are returned once (first position wins)."
    ),
    responses=VALIDATION_ERROR,
)
def batch_get(body: BatchGetRequest, session: DbSession) -> BatchGetResponse:
    ids = list(dict.fromkeys(body.ids))  # drop duplicates, keep first-seen order
    found = repo.load_movies(session, ids)
    return BatchGetResponse(
        items=[to_summary(found[i]) for i in ids if i in found],
        missing=[i for i in ids if i not in found],
    )


@router.get("/genres", response_model=GenreList, summary="Genres with movie counts")
def list_genres(session: DbSession) -> GenreList:
    return GenreList(items=[GenreOut(**vars(g)) for g in repo.genre_counts(session)])


@router.get(
    "/languages",
    response_model=LanguageList,
    summary="Original languages present in the catalog, most common first",
)
def list_languages(session: DbSession) -> LanguageList:
    names = load_vocabulary().language_names
    return LanguageList(
        items=[
            LanguageOut(
                code=row.code,
                name=names[row.code][0] if row.code in names else None,
                native_name=names[row.code][1] if row.code in names else None,
                movie_count=row.movie_count,
            )
            for row in repo.language_counts(session)
        ]
    )
