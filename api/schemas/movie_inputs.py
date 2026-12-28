"""Bounds for movie write requests, not existing records or legacy imports."""

from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, Field

from api.utils.artwork_urls import validate_artwork_input


def _normalize_imdb_input(value):
    if isinstance(value, str):
        return value.strip().lower()
    return value


# Sizes for indexed/model VARCHAR columns match the database declaration.
TitleInput = Annotated[str, Field(max_length=300)]
VaultIdInput = Annotated[str, Field(max_length=20)]
CertificateInput = Annotated[str, Field(max_length=30)]
ProvenanceInput = Annotated[str, Field(max_length=128)]
ArtworkInput = Annotated[
    str,
    Field(
        max_length=500,
        description="HTTPS TMDb or IMDb/Amazon provider image URL; blank clears an edit",
    ),
    AfterValidator(validate_artwork_input),
]
SourceInput = Annotated[str, Field(max_length=50)]
ShortDateInput = Annotated[str, Field(max_length=64)]
ImdbIdInput = Annotated[
    str,
    Field(max_length=20, pattern=r"^(?:tt[0-9]{5,12})?$"),
    BeforeValidator(_normalize_imdb_input),
]
# Text/JSON columns are intentionally more generous than provider metadata.
PlotInput = Annotated[str, Field(max_length=20000)]
AwardsInput = Annotated[str, Field(max_length=4000)]
CollectionInput = Annotated[str, Field(max_length=600)]
LabelsInput = Annotated[list[Annotated[str, Field(max_length=100)]], Field(max_length=100)]
KeywordsInput = Annotated[list[Annotated[str, Field(max_length=150)]], Field(max_length=300)]
CodeListInput = Annotated[list[Annotated[str, Field(max_length=100)]], Field(max_length=100)]
CodeTextInput = Annotated[str, Field(max_length=2000)]
ProviderListInput = Annotated[list[Annotated[str, Field(max_length=180)]], Field(max_length=100)]

# PG Integer columns are signed 32-bit and SQLite accepts larger integers.
# Reserve the existing PATCH lower-bound error contract in movie_updates.py.
DbIntInput = Annotated[int, Field(le=2147483647)]
YearInput = Annotated[int, Field(ge=1888, le=2100)]
RuntimeInput = Annotated[int, Field(ge=0, le=10080)]
RuntimeUpdateInput = Annotated[int, Field(le=10080)]
PositiveIdInput = Annotated[int, Field(gt=0, le=2147483647)]
NonnegativeIntInput = Annotated[int, Field(ge=0, le=2147483647)]
RatingInput = Annotated[float, Field(ge=0, le=10, allow_inf_nan=False)]
PercentInput = Annotated[int, Field(ge=0, le=100)]
