"""Generic selection rules shared by Library and Ask Flic, not tag writers."""

from sqlalchemy import func

from api.models.movie import Genre, Mood, Movie

FAMILY_CERTIFICATES = ("G", "PG")
LIGHT_MOOD = "light"
SPOOKY_MOOD = "scary"


def family_eligible(certificate, genres):
    return "family" in genres and (certificate or "").strip().upper() in FAMILY_CERTIFICATES


def family_predicate():
    return Movie.genres.any(func.lower(Genre.name) == "family") & func.upper(
        func.trim(Movie.certificate)
    ).in_(FAMILY_CERTIFICATES)


def mood_eligible(name, moods):
    return name in moods


def mood_predicate(name):
    return Movie.moods.any(func.lower(Mood.name) == name)
