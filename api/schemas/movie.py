from datetime import datetime
from typing import Dict, List, Literal, Optional, Union

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_serializer,
    field_validator,
    model_validator,
)

from api.models.person import RoleType
from api.schemas.person import PersonRead
from api.schemas import movie_inputs as inputs
from api.utils.providers import split_providers
from api.utils.artwork_urls import provider_artwork_url
from core.enriched_csv import (
    countries_display_from_iso,
    languages_display_from_iso,
    normalize_countries,
    normalize_languages,
)


class GenreRead(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class MoodRead(BaseModel):
    id: int
    name: str
    emoji: Optional[str] = None
    description: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class MovieBase(BaseModel):
    title: str
    vault_id: Optional[str] = None
    year: Optional[int] = None
    runtime: Optional[int] = None
    plot: Optional[str] = None
    awards: Optional[str] = None
    certificate: Optional[str] = None
    keywords: Optional[List[str]] = None
    imdb_id: Optional[str] = None
    tmdb_id: Optional[int] = None
    imdb_rating: Optional[float] = None
    imdb_votes: Optional[int] = None
    metascore: Optional[int] = None
    tomato_meter: Optional[int] = None
    tomato_audience: Optional[int] = None
    rt_score: Optional[int] = None
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    where_to_watch: Optional[Union[str, List[str]]] = None
    languages: Optional[Union[str, List[str]]] = None
    countries: Optional[Union[str, List[str]]] = None
    collection: Optional[str] = None


class MovieCreate(MovieBase):
    # The read model stays permissive for historical data. Only write
    # requests have these limits; SQLite does not enforce VARCHAR lengths.
    title: inputs.TitleInput
    vault_id: Optional[inputs.VaultIdInput] = None
    year: Optional[inputs.YearInput] = None
    runtime: Optional[inputs.RuntimeInput] = None
    plot: Optional[inputs.PlotInput] = None
    awards: Optional[inputs.AwardsInput] = None
    certificate: Optional[inputs.CertificateInput] = None
    keywords: Optional[inputs.KeywordsInput] = None
    imdb_id: Optional[inputs.ImdbIdInput] = None
    tmdb_id: Optional[inputs.PositiveIdInput] = None
    imdb_rating: Optional[inputs.RatingInput] = None
    imdb_votes: Optional[inputs.NonnegativeIntInput] = None
    metascore: Optional[inputs.PercentInput] = None
    tomato_meter: Optional[inputs.PercentInput] = None
    tomato_audience: Optional[inputs.PercentInput] = None
    rt_score: Optional[inputs.PercentInput] = None
    poster_url: Optional[inputs.ArtworkInput] = None
    backdrop_url: Optional[inputs.ArtworkInput] = None
    where_to_watch: Optional[Union[inputs.CodeTextInput, inputs.ProviderListInput]] = None
    languages: Optional[Union[inputs.CodeTextInput, inputs.CodeListInput]] = None
    countries: Optional[Union[inputs.CodeTextInput, inputs.CodeListInput]] = None
    collection: Optional[inputs.CollectionInput] = None
    genres: inputs.LabelsInput = Field(default_factory=list)
    moods: inputs.LabelsInput = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _validate_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Title is required")
        return cleaned


class MovieRead(MovieBase):
    id: int
    genres: List[GenreRead] = Field(default_factory=list)
    moods: List[MoodRead] = Field(default_factory=list)
    flagged: bool = False
    last_tmdb_fetch_at: Optional[datetime] = None
    last_omdb_fetch_at: Optional[datetime] = None
    tmdb_etag: Optional[str] = None
    tmdb_payload_sha: Optional[str] = None
    omdb_payload_sha: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

    @computed_field(return_type=List[str])
    def languages_iso(self) -> List[str]:
        value = self.languages
        if value is None:
            return []
        if isinstance(value, list):
            text = "; ".join(str(item) for item in value if item is not None)
        else:
            text = str(value)
        return normalize_languages(text).iso

    @computed_field(return_type=List[str])
    def countries_iso(self) -> List[str]:
        value = self.countries
        if value is None:
            return []
        if isinstance(value, list):
            text = "; ".join(str(item) for item in value if item is not None)
        else:
            text = str(value)
        return normalize_countries(text).iso

    @field_serializer("languages")
    def _serialize_languages(self, value):
        if value is None:
            return None
        if isinstance(value, list):
            codes = normalize_languages(
                "; ".join(str(item) for item in value if item is not None)
            ).iso
            names = languages_display_from_iso(codes) if codes else [str(item) for item in value]
            return ", ".join(names)
        if isinstance(value, str):
            codes = normalize_languages(value).iso
            if not codes:
                return value
            return ", ".join(languages_display_from_iso(codes))
        return str(value)

    @field_serializer("countries")
    def _serialize_countries(self, value):
        if value is None:
            return None
        if isinstance(value, list):
            codes = normalize_countries(
                "; ".join(str(item) for item in value if item is not None)
            ).iso
            names = countries_display_from_iso(codes) if codes else [str(item) for item in value]
            return ", ".join(names)
        if isinstance(value, str):
            codes = normalize_countries(value).iso
            if not codes:
                return value
            return ", ".join(countries_display_from_iso(codes))
        return str(value)

    @computed_field(return_type=List[str])
    def where_to_watch_list(self) -> List[str]:
        return split_providers(self.where_to_watch)


class MovieUpdate(BaseModel):
    # Keep the existing service-level 400 errors for invalid numeric ranges
    # and blank titles. New constraints guard size/format and integer overflow.
    title: Optional[inputs.TitleInput] = None
    year: Optional[inputs.DbIntInput] = None
    runtime: Optional[inputs.RuntimeUpdateInput] = None
    plot: Optional[inputs.PlotInput] = None
    awards: Optional[inputs.AwardsInput] = None
    certificate: Optional[inputs.CertificateInput] = None
    keywords: Optional[inputs.KeywordsInput] = None
    imdb_id: Optional[inputs.ImdbIdInput] = None
    tmdb_id: Optional[inputs.DbIntInput] = None
    imdb_rating: Optional[float] = None
    imdb_votes: Optional[inputs.DbIntInput] = None
    metascore: Optional[inputs.DbIntInput] = None
    tomato_meter: Optional[inputs.DbIntInput] = None
    tomato_audience: Optional[inputs.DbIntInput] = None
    poster_url: Optional[inputs.ArtworkInput] = None
    backdrop_url: Optional[inputs.ArtworkInput] = None
    where_to_watch: Optional[inputs.ProviderListInput] = None
    languages: Optional[Union[inputs.CodeTextInput, inputs.CodeListInput]] = None
    countries: Optional[Union[inputs.CodeTextInput, inputs.CodeListInput]] = None
    collection: Optional[inputs.CollectionInput] = None
    rt_score: Optional[inputs.DbIntInput] = None
    last_tmdb_fetch_at: Optional[datetime] = None
    last_omdb_fetch_at: Optional[datetime] = None
    tmdb_etag: Optional[inputs.ProvenanceInput] = None
    tmdb_payload_sha: Optional[inputs.ProvenanceInput] = None
    omdb_payload_sha: Optional[inputs.ProvenanceInput] = None
    genres: Optional[inputs.LabelsInput] = None
    resolve_flag: bool = False


class MovieFacets(BaseModel):
    genres: Dict[str, int] = Field(default_factory=dict)
    moods: Dict[str, int] = Field(default_factory=dict)


class MovieLookupCandidate(BaseModel):
    title: str
    standardized_title: Optional[str] = None
    title_match: Optional[str] = None
    year: Optional[int] = None
    runtime: Optional[int] = None
    synopsis: str = ""
    overview: str = ""
    tmdb_id: Optional[int] = None
    imdb_id: Optional[str] = None
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    release_date: Optional[str] = None
    genres: List[str] = Field(default_factory=list)
    source: str = "tmdb"
    vault_id: Optional[int] = None
    vault_label: Optional[str] = None
    match_confidence: Optional[float] = None
    where_to_watch: List[str] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)
    certificate: Optional[str] = None

    @field_validator("poster_url", "backdrop_url", mode="before")
    @classmethod
    def _safe_candidate_artwork(cls, value: object) -> str | None:
        return provider_artwork_url(value)


class MovieLookupResponse(BaseModel):
    items: List[MovieLookupCandidate] = Field(default_factory=list)
    notice: Optional[str] = None


class MovieMatchSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    year: Optional[int] = Field(default=None, ge=1870, le=2100)
    source: Literal["tmdb", "omdb"]
    tmdb_id: Optional[int] = Field(default=None, gt=0)
    imdb_id: Optional[str] = Field(default=None, pattern=r"^tt\d{5,12}$")

    @model_validator(mode="after")
    def validate_provider_id(self):
        if self.source == "tmdb" and self.tmdb_id is None:
            raise ValueError("tmdb_id is required for a TMDB selection")
        if self.source == "omdb" and self.imdb_id is None:
            raise ValueError("imdb_id is required for an OMDb selection")
        return self


class MovieMatchApplyResponse(BaseModel):
    movie_id: int
    vault_id: Optional[str] = None
    title: str
    imdb_id: Optional[str] = None
    tmdb_id: Optional[int] = None
    flag_resolved: bool
    message: str


class MovieSearchResponse(BaseModel):
    items: List[MovieRead]
    total: int
    page: int
    page_size: int
    facets: MovieFacets

    model_config = ConfigDict(from_attributes=True)


class MovieDoubleFeature(BaseModel):
    primary: MovieRead
    secondary: MovieRead
    runtime_cap: int
    total_runtime: int

    model_config = ConfigDict(from_attributes=True)


FLAG_REASONS = (
    "Metadata cleanup",
    "Poster/backdrop issue",
    "Missing poster",
    "Broken link",
    "Movie mismatch",
    "Wrong runtime/year",
    "Needs runtime",
    "Other",
)

MovieFlagReason = Literal[
    "Metadata cleanup",
    "Poster/backdrop issue",
    "Missing poster",
    "Broken link",
    "Movie mismatch",
    "Wrong runtime/year",
    "Needs runtime",
    "Other",
    "Human review",
    "Verify identity",
]


class MovieFlagCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: MovieFlagReason = "Metadata cleanup"
    notes: Optional[str] = Field(default=None, max_length=500)


class MovieFlagRead(BaseModel):
    movie_id: int
    reason: Optional[str] = None
    notes: Optional[str] = None
    reported_by_profile_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RoleAttach(BaseModel):
    role_type: RoleType
    person_id: int
    character_name: Optional[str] = None
    billing_order: Optional[int] = None


class RoleRead(BaseModel):
    id: int
    movie_id: int
    person_id: int
    role_type: RoleType
    character_name: Optional[str] = None
    billing_order: Optional[int] = None
    person: PersonRead

    model_config = ConfigDict(from_attributes=True)
