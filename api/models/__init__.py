"""Model package initializer.
Import key models here so SQLAlchemy registers all mappers at import time.
"""

# Importing these ensures the classes exist when relationships use string names
# like relationship("MovieFlag") inside Movie.
from .maintenance import MaintenanceJob  # noqa: F401
from .mood_review import MoodReviewDecision  # noqa: F401
from .movie import Movie, MovieIngestProvenance  # noqa: F401
from .movie_flag import MovieFlag  # noqa: F401
from .movie_repair import MovieIdentityRepair  # noqa: F401
from .movie_review import MovieReviewCheck  # noqa: F401
from .person import Person, Role  # noqa: F401
from .profile import AppSetup, MoviePreference, Profile, ProfileCredential  # noqa: F401
from .semantic_search import AiCache, MovieDocument  # noqa: F401
from .source_sync import (  # noqa: F401
    OwnedMovieCopy,
    SourceFieldDecision,
    SourceMovieRow,
    SourceReconciliationMatch,
    SourceSnapshot,
)
from .usage_event import UsageEvent  # noqa: F401
from .vault_id import RetiredVaultId  # noqa: F401

__all__ = [
    "Movie",
    "MaintenanceJob",
    "MovieFlag",
    "MovieIngestProvenance",
    "MovieIdentityRepair",
    "MovieReviewCheck",
    "Person",
    "Role",
    "AppSetup",
    "Profile",
    "ProfileCredential",
    "MoviePreference",
    "AiCache",
    "MovieDocument",
    "SourceSnapshot",
    "SourceMovieRow",
    "SourceReconciliationMatch",
    "SourceFieldDecision",
    "OwnedMovieCopy",
    "UsageEvent",
    "RetiredVaultId",
]
