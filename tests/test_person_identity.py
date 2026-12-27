"""Identity navigation must not silently broaden a saved-credit filter."""

import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from api.db import Base
from api.main import app  # noqa: F401
from api.models.movie import Movie
from api.models.person import Person, Role, RoleType
from core.movie_filters import MovieFilterParams, apply_filters
from core.person_identity import person_identity_ids


class CreditIdentityTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)

    def film(self, title, person, *, role=RoleType.ACTOR, imdb=None, owned=False):
        movie = Movie(
            title=title,
            imdb_id=imdb,
            owned_4k=owned,
            roles=[Role(person=person, role_type=role)],
        )
        self.db.add(movie)
        self.db.flush()
        return movie

    def test_exact_roles_and_same_name_exclusion(self):
        actual = Person(name="Alex Smith", tmdb_id=100)
        namesake = Person(name="Alex Smith", tmdb_id=200)
        film = self.film("Actor film", actual, owned=True)
        other = self.film("Directed film", actual, role=RoleType.DIRECTOR)
        self.film("Namesake film", namesake, owned=True)
        query = self.db.query(Movie)
        self.assertEqual(apply_filters(query, MovieFilterParams(actor_id=actual.id)).all(), [film])
        self.assertEqual(
            apply_filters(query, MovieFilterParams(director_id=actual.id)).all(),
            [other],
        )
        self.assertEqual(
            apply_filters(query, MovieFilterParams(actor_id=actual.id, owned_4k=True)).all(),
            [film],
        )
        self.assertEqual(apply_filters(query, MovieFilterParams(actor_id=9999999)).all(), [])

    def test_verified_provider_identity_and_conflicting_ids(self):
        first = Person(name="Alex One", tmdb_id=100, imdb_id="nm123")
        alias = Person(name="Alex Two", tmdb_id=100, imdb_id="nm123")
        conflict = Person(name="Alex Three", tmdb_id=100, imdb_id="nm456")
        self.db.add_all([first, alias, conflict])
        self.db.flush()
        self.assertEqual(person_identity_ids(self.db, first.id), {first.id, alias.id})

    def test_curated_legacy_bond_match_is_bidirectional_and_not_name_matching(self):
        canonical = Person(name="Sean Connery", tmdb_id=738)
        legacy = Person(name="Sean Connery")
        impostor = Person(name="Sean Connery")
        self.film("Bond", canonical)
        self.film("Red October", legacy, imdb="tt0099810")
        self.film("Unreviewed credit", impostor, imdb="tt9999999")
        self.assertEqual(person_identity_ids(self.db, canonical.id), {canonical.id, legacy.id})
        self.assertEqual(person_identity_ids(self.db, legacy.id), {canonical.id, legacy.id})
        self.assertEqual(person_identity_ids(self.db, impostor.id), {impostor.id})
        self.film("Unexpected", legacy, imdb="tt9999998")
        self.assertEqual(person_identity_ids(self.db, canonical.id), {canonical.id})
