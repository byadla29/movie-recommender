"""Public catalog reads: movie details, batch-get, genres, languages.

No authentication: movie metadata isn't personal data (docs/service-communication.md).
Routes stay thin: validate the request shape, call the repository, shape the response.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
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
from catalog_service.errors import problem_doc
from catalog_service.repositories import movies as repo
from catalog_service.settings import get_settings
from catalog_service.vocabulary import load_vocabulary

router = APIRouter(prefix="/v1", tags=["catalog"])
DbSession = Annotated[Session, Depends(get_session)]

MAX_BATCH = 100
VALIDATION_ERROR: dict[int | str, dict[str, Any]] = {422: problem_doc("Invalid request")}


class PopularityOut(BaseModel):
    value: float
    source: str = Field(description="Who measured it, e.g. 'tmdb' or 'fixture' (fictional)")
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
    release_date: date | None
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
